# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Asistente de primera configuración mediante GitHub App Manifest (IDEA-001)."""

from __future__ import annotations

import html
import http.server
import json
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

from github_token_manager.errors import AuthError, NetworkError, UsageError
from github_token_manager.infrastructure.pem_store import seal_pem


def build_app_manifest(
    app_name: str,
    redirect_url: str,
    base_url: str = "https://github.com/Ydalgo/GitHub-Token-Manager",
) -> dict:
    """Construye el manifiesto oficial de GitHub App con permisos mínimos por proyecto."""
    clean_name = app_name.strip() or "gtm-proyecto"
    return {
        "name": clean_name,
        "url": base_url,
        "redirect_url": redirect_url,
        "public": False,
        "default_permissions": {
            "contents": "write",
            "metadata": "read",
            "pull_requests": "write",
            "issues": "write",
        },
        "default_events": [],
    }


def exchange_manifest_code(code: str, api_base: str = "https://api.github.com", timeout: int = 15) -> dict:
    """Intercambia el código temporal del App Manifest por App ID y clave PEM."""
    clean = code.strip()
    if not clean:
        raise UsageError("INVALID_ARGUMENT", "Falta el código de conversión del manifiesto")
    url = f"{api_base.rstrip('/')}/app-manifests/{urllib.parse.quote(clean, safe='')}/conversions"
    req = urllib.request.Request(
        url,
        data=b"",
        method="POST",
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "GitHub-Token-Manager",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw)
    except urllib.error.HTTPError as exc:
        raise AuthError(f"GitHub rechazó la conversión del manifiesto (HTTP {exc.code})") from exc
    except urllib.error.URLError as exc:
        raise NetworkError(f"No se pudo conectar con GitHub para convertir el manifiesto ({exc.reason})") from exc
    except json.JSONDecodeError as exc:
        raise AuthError("GitHub devolvió una respuesta no JSON al convertir el manifiesto") from exc

    if "id" not in data or "pem" not in data:
        raise AuthError("La respuesta de GitHub no incluye 'id' ni clave 'pem'")
    return data


def save_manifest_credentials(
    manifest_data: dict,
    config_dir: str | Path,
    profile: str = "default",
) -> dict:
    """Guarda de forma segura el archivo .pem.dat sellado y config_<perfil>.json sin exponer secretos."""
    cfg_dir = Path(config_dir)
    cfg_dir.mkdir(parents=True, exist_ok=True)
    pem_path = seal_pem(str(manifest_data["pem"]).encode("utf-8"), cfg_dir, profile=profile)

    cfg_name = f"config_{profile}.json" if profile != "default" else "config.json"
    cfg_path = cfg_dir / cfg_name
    existing: dict = {}
    if cfg_path.is_file():
        try:
            existing = json.loads(cfg_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            existing = {}

    existing["app_id"] = str(manifest_data["id"])
    existing["private_key_path"] = str(pem_path)
    if manifest_data.get("slug"):
        existing["app_slug"] = str(manifest_data["slug"])
    if manifest_data.get("client_id"):
        existing["oauth_client_id"] = str(manifest_data["client_id"])
    cfg_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "configured": True,
        "app_id": str(manifest_data["id"]),
        "app_slug": manifest_data.get("slug"),
        "config_path": str(cfg_path),
        "private_key_path": str(pem_path),
        "next_step": "Instala la App en el repositorio que elijas y ejecuta: gtm app installations",
    }


def run_manifest_wizard(
    app_name: str,
    config_dir: str | Path,
    profile: str = "default",
    open_browser=webbrowser.open,
    notify=None,
    timeout_seconds: int = 180,
) -> dict:
    """Levanta un servidor local efímero para crear la GitHub App con 1 clic."""
    notify_fn = notify or (lambda _msg: None)
    result_box: dict = {}
    error_box: list[Exception] = []
    done_event = threading.Event()

    class _Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            return

        def do_GET(self):  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/":
                port = self.server.server_port
                manifest = build_app_manifest(app_name, f"http://127.0.0.1:{port}/callback")
                escaped = html.escape(json.dumps(manifest), quote=True)
                page = (
                    "<!doctype html><html><meta charset='utf-8'><body>"
                    "<h3>Redirigiendo a GitHub para crear tu GitHub App...</h3>"
                    "<form id='f' action='https://github.com/settings/apps/new' method='post'>"
                    f"<input type='hidden' name='manifest' value='{escaped}'>"
                    "<button type='submit'>Continuar en GitHub</button>"
                    "</form><script>document.getElementById('f').submit();</script>"
                    "</body></html>"
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)
                return

            if parsed.path == "/callback":
                qs = urllib.parse.parse_qs(parsed.query)
                code = (qs.get("code") or [""])[0]
                try:
                    converted = exchange_manifest_code(code)
                    saved = save_manifest_credentials(converted, config_dir, profile=profile)
                    result_box.update(saved)
                    body = (
                        "<!doctype html><html><meta charset='utf-8'><body>"
                        "<h2>GitHub App configurada correctamente</h2>"
                        "<p>Ya puedes cerrar esta pestaña y volver a GitHub Token Manager.</p>"
                        "</body></html>"
                    ).encode("utf-8")
                    self.send_response(200)
                except Exception as exc:
                    error_box.append(exc)
                    body = (
                        "<!doctype html><html><meta charset='utf-8'><body>"
                        "<h2>No se pudo completar la configuracion</h2>"
                        "<p>Revisa el mensaje de error en la terminal.</p>"
                        "</body></html>"
                    ).encode("utf-8")
                    self.send_response(400)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                done_event.set()
                return

            self.send_response(404)
            self.end_headers()

    server = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        start_url = f"http://127.0.0.1:{port}/"
        notify_fn(f"Abre en tu navegador para crear la GitHub App (1 clic): {start_url}")
        if open_browser is not None:
            try:
                open_browser(start_url)
            except Exception:
                pass
        if not done_event.wait(timeout=timeout_seconds):
            raise UsageError("CONFIG_ERROR", "Tiempo agotado esperando la creación de la GitHub App en el navegador")
        if error_box:
            raise error_box[0]
        return result_box
    finally:
        server.shutdown()
        server.server_close()
