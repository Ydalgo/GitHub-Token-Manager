# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Servidor web local autohospedado para la guia inicial de GitHub Token Manager.

Las plantillas HTML, estilos CSS y logica cliente JavaScript residen en
`recursos/web/` como fuente unica reutilizable.
"""

from __future__ import annotations

import html
import http.server
import json
import secrets
import threading
from pathlib import Path
from typing import Any

from github_token_manager.dependencias import DEFAULT_APP_MANIFEST_NAME, WEB_STATIC_DIR_REL
from github_token_manager.errors import AppError

_STATIC_CONTENT_TYPES: dict[str, str] = {
    "/static/gtm.css": "text/css; charset=utf-8",
    "/static/gtm.js": "application/javascript; charset=utf-8",
}


def resolve_web_static_dir(project_root: Path | None = None) -> Path:
    """Devuelve el directorio `recursos/web/` de la instalacion de GTM."""
    if project_root is not None:
        candidate = Path(project_root).joinpath(*WEB_STATIC_DIR_REL)
        if candidate.is_dir():
            return candidate
    return Path(__file__).resolve().parents[3].joinpath(*WEB_STATIC_DIR_REL)


def _render_template(template_name: str, replacements: dict[str, str], project_root: Path | None = None) -> str:
    tpl_path = resolve_web_static_dir(project_root) / template_name
    content = tpl_path.read_text(encoding="utf-8")
    for key, value in replacements.items():
        content = content.replace(key, value)
    return content


def collect_environment_status(deps: dict[str, Any]) -> dict[str, Any]:
    """Recopila el estado seguro del entorno sin exponer secretos ni claves."""
    platform_data: dict[str, Any] = {}
    if "platform_use_case" in deps:
        try:
            platform_data = dict(deps["platform_use_case"].execute().get("data", {}))
        except Exception:
            platform_data = {}

    if deps.get("config_dir") is not None:
        platform_data["config_dir"] = str(deps["config_dir"])

    tools_data: dict[str, Any] = {}
    runtime_present = False
    binarios_present = False
    if "tools_status_use_case" in deps:
        try:
            raw_tools = deps["tools_status_use_case"].execute().get("data", {}) or {}
            tools_data = dict(raw_tools.get("tools", {}) or {})
            runtime_present = bool(raw_tools.get("runtime_present"))
            binarios_present = bool(raw_tools.get("binarios_present"))
        except Exception:
            tools_data = {}

    doctor_ok = False
    doctor_checks: list[dict[str, Any]] = []
    next_step = "Crea tu GitHub App en el Paso 2 usando el boton de 1 clic."
    if "doctor_use_case" in deps:
        try:
            doc_res = deps["doctor_use_case"].execute(check_network=False)
            doctor_ok = bool(doc_res.get("ok"))
            doc_data = doc_res.get("data", {})
            doctor_checks = list(doc_data.get("checks", []))
            if not doctor_ok:
                cfg_ok = any(c.get("name") == "configuracion" and c.get("status") == "ok" for c in doctor_checks)
                key_ok = any(c.get("name") == "clave_privada" and c.get("status") == "ok" for c in doctor_checks)
                if cfg_ok and key_ok:
                    doctor_ok = True
            if doc_data.get("next_step"):
                next_step = str(doc_data["next_step"])
        except AppError as exc:
            doctor_checks = [{"name": "configuracion", "status": "fail", "detail": str(exc)}]
        except Exception as exc:
            doctor_checks = [{"name": "configuracion", "status": "fail", "detail": str(exc)}]

    session_active = False
    store = deps.get("session_store")
    if store is not None:
        try:
            session_active = bool(store.load())
        except Exception:
            session_active = False

    agents: list[dict[str, Any]] = []
    if "agent_integration_use_case" in deps:
        try:
            agents = list(deps["agent_integration_use_case"].status().get("data", {}).get("agents", []))
        except Exception:
            agents = []

    project_root = deps.get("project_root")
    portable_cfg_dir = str((Path(project_root) / "datos" / "config")) if project_root else ""

    return {
        "platform": platform_data,
        "portable_config_dir": portable_cfg_dir,
        "tools": tools_data,
        "runtime_present": runtime_present,
        "binarios_present": binarios_present,
        "configured": doctor_ok,
        "checks": doctor_checks,
        "next_step": next_step,
        "session_active": session_active,
        "agents": agents,
    }


def _render_html(csrf_token: str, status: dict[str, Any], project_root: Path | None = None) -> str:
    platform = status.get("platform", {})
    tools = status.get("tools", {})
    git_info = tools.get("git", {}) if isinstance(tools, dict) else {}
    git_ok = bool(git_info.get("available"))
    configured = bool(status.get("configured"))
    session_active = bool(status.get("session_active"))

    configured_note = (
        "<div class='note'><strong>Ya configurada:</strong> Ya hay una GitHub App guardada en esta carpeta. "
        "Solo necesitas repetir este paso si quieres cambiarla o importar otra.</div>"
        if configured
        else ""
    )
    client_config = {
        "csrf": csrf_token,
        "portableCfg": str(status.get("portable_config_dir", "")),
    }

    return _render_template(
        "inicio.html",
        {
            "{{OS_NAME}}": html.escape(str(platform.get("os", "Windows"))),
            "{{PY_VER}}": html.escape(str(platform.get("python_version", "3.12"))),
            "{{CFG_DIR}}": html.escape(str(platform.get("config_dir", ""))),
            "{{GIT_VER}}": html.escape(str(git_info.get("version") or "No detectado")),
            "{{PY_BADGE}}": '<span class="badge ok">Listo</span>',
            "{{GIT_BADGE}}": (
                '<span class="badge ok">Instalado</span>'
                if git_ok
                else '<span class="badge warn">Falta instalar</span>'
            ),
            "{{CFG_VAL}}": "Lista" if configured else "Sin configurar",
            "{{CFG_BADGE}}": (
                '<span class="badge ok">Configurado</span>'
                if configured
                else '<span class="badge warn">Pendiente</span>'
            ),
            "{{SES_VAL}}": "Conectada" if session_active else "Inactiva",
            "{{SES_BADGE}}": (
                '<span class="badge ok">Activa</span>'
                if session_active
                else '<span class="badge info">Sin sesion</span>'
            ),
            "{{GIT_INSTALL_DISPLAY}}": "none" if git_ok else "inline-block",
            "{{CONFIGURED_NOTE}}": configured_note,
            "{{DEFAULT_APP_NAME}}": html.escape(DEFAULT_APP_MANIFEST_NAME),
            "{{GTM_CONFIG_JSON}}": json.dumps(client_config),
        },
        project_root=project_root,
    )


class WebGuideServer:
    """Servidor HTTP local en 127.0.0.1 que sirve la guia interactiva de inicio."""

    def __init__(self, deps: dict[str, Any], port: int = 0) -> None:
        self._deps = deps
        self._port = port
        self._csrf_token = secrets.token_urlsafe(24)
        self.shutdown_event = threading.Event()
        self._httpd: http.server.ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._manifest_session: dict[str, Any] | None = None
        self.url: str = ""

    def _close_manifest_session(self) -> None:
        if self._manifest_session is None:
            return
        srv = self._manifest_session.get("server")
        if srv is not None:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass
        self._manifest_session = None

    def start(self) -> str:
        """Inicia el servidor en segundo plano y devuelve la URL local."""
        parent = self

        class _ReusableHTTPServer(http.server.ThreadingHTTPServer):
            allow_reuse_address = True

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def _send_bytes(self, code: int, body: bytes, content_type: str) -> None:
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                    pass

            def _send_json(self, code: int, payload: dict[str, Any]) -> None:
                raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
                self._send_bytes(code, raw, "application/json; charset=utf-8")

            def _check_csrf(self) -> bool:
                token = self.headers.get("X-GTM-Token", "")
                if not secrets.compare_digest(token, parent._csrf_token):
                    self._send_json(
                        403,
                        {"ok": False, "error": {"code": "FORBIDDEN", "message": "Token CSRF invalido o ausente"}},
                    )
                    return False
                return True

            def _read_json_body(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length", "0") or "0")
                if length <= 0:
                    return {}
                raw = self.rfile.read(min(length, 65536)).decode("utf-8", errors="replace")
                try:
                    data = json.loads(raw)
                    return data if isinstance(data, dict) else {}
                except json.JSONDecodeError:
                    return {}

            def do_GET(self) -> None:
                try:
                    path = self.path.split("?", 1)[0]
                    project_root = parent._deps.get("project_root")
                    if path == "/":
                        status = collect_environment_status(parent._deps)
                        body = _render_html(parent._csrf_token, status, project_root=project_root).encode("utf-8")
                        self._send_bytes(200, body, "text/html; charset=utf-8")
                        return
                    if path in _STATIC_CONTENT_TYPES:
                        asset_name = path.rsplit("/", 1)[-1]
                        asset_path = resolve_web_static_dir(project_root) / asset_name
                        if not asset_path.is_file():
                            self._send_json(404, {"ok": False, "error": {"message": "Recurso no encontrado"}})
                            return
                        self._send_bytes(200, asset_path.read_bytes(), _STATIC_CONTENT_TYPES[path])
                        return
                    if path == "/api/status":
                        self._send_json(200, collect_environment_status(parent._deps))
                        return
                    if path == "/api/setup/status":
                        sess = parent._manifest_session
                        if sess is None:
                            self._send_json(200, {"done": False, "active": False})
                            return
                        done = bool(sess["done_event"].is_set())
                        if not done:
                            self._send_json(200, {"done": False, "active": True})
                            return
                        err = sess["error_box"][0] if sess["error_box"] else None
                        res = dict(sess["result_box"]) if sess["result_box"] else {}
                        parent._close_manifest_session()
                        if err is not None:
                            self._send_json(200, {"done": True, "ok": False, "error": {"message": str(err)}})
                        else:
                            self._send_json(200, {"done": True, "ok": True, "data": res})
                        return
                    self._send_json(404, {"ok": False, "error": {"message": "Ruta no encontrada"}})
                except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                    pass
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": {"code": "INTERNAL_ERROR", "message": str(exc)}})

            def do_POST(self) -> None:
                try:
                    # Drenar el cuerpo antes de responder evita TCP RST (WinError 10053) en Windows
                    body = self._read_json_body()
                    if not self._check_csrf():
                        return
                    path = self.path.split("?", 1)[0]

                    if path == "/api/config-dir":
                        raw_dir = str(body.get("config_dir") or "").strip()
                        if not raw_dir:
                            self._send_json(
                                400,
                                {"ok": False, "error": {"code": "INVALID_ARGUMENT", "message": "La ruta no puede estar vacia"}},
                            )
                            return
                        new_dir = Path(raw_dir).expanduser().resolve()
                        new_dir.mkdir(parents=True, exist_ok=True)
                        parent._deps["config_dir"] = new_dir
                        if "setup_use_case" in parent._deps:
                            parent._deps["setup_use_case"]._config_dir = new_dir
                        if parent._deps.get("project_root"):
                            cfg_file = Path(parent._deps["project_root"]) / "datos" / "config_dir.txt"
                            cfg_file.parent.mkdir(parents=True, exist_ok=True)
                            cfg_file.write_text(str(new_dir) + "\n", encoding="utf-8")
                        self._send_json(
                            200,
                            {
                                "ok": True,
                                "config_dir": str(new_dir),
                                "message": "Carpeta de configuracion actualizada y guardada.",
                            },
                        )
                        return

                    if path == "/api/git/install":
                        installer = parent._deps.get("auto_install_git_fn")
                        if not callable(installer):
                            self._send_json(
                                400,
                                {"ok": False, "error": {"message": "Instalador automatico de Git no disponible"}},
                            )
                            return
                        res = installer()
                        self._send_json(200, {"ok": True, "data": res})
                        return

                    if path == "/api/doctor":
                        res = parent._deps["doctor_use_case"].execute(check_network=True)
                        self._send_json(200, res)
                        return

                    if path == "/api/setup/start":
                        app_name = str(body.get("app_name") or DEFAULT_APP_MANIFEST_NAME).strip() or DEFAULT_APP_MANIFEST_NAME
                        factory = parent._deps.get("manifest_session_factory")
                        if callable(factory):
                            parent._close_manifest_session()
                            cfg_dir = parent._deps.get("config_dir", ".")
                            profile = str(parent._deps.get("profile") or "default")
                            sess = factory(app_name, cfg_dir, profile)
                            parent._manifest_session = sess
                            self._send_json(200, {"ok": True, "start_url": sess["start_url"]})
                            return
                        res = parent._deps["setup_use_case"].execute(manifest=True, app_name=app_name)
                        self._send_json(200, res)
                        return

                    if path == "/api/setup":
                        app_name = str(body.get("app_name") or DEFAULT_APP_MANIFEST_NAME).strip() or DEFAULT_APP_MANIFEST_NAME
                        res = parent._deps["setup_use_case"].execute(manifest=True, app_name=app_name)
                        self._send_json(200, res)
                        return

                    if path == "/api/setup/existing":
                        app_id = str(body.get("app_id") or "").strip()
                        key_path = str(body.get("key_path") or "").strip()
                        if not app_id or not key_path:
                            self._send_json(
                                400,
                                {"ok": False, "error": {"code": "INVALID_ARGUMENT", "message": "Faltan app_id o key_path"}},
                            )
                            return
                        res = parent._deps["setup_use_case"].execute(app_id=app_id, key_path=key_path)
                        self._send_json(200, res)
                        return

                    if path == "/api/setup/import":
                        import_key_path = str(body.get("import_key_path") or "").strip()
                        passphrase = str(body.get("passphrase") or "")
                        if not import_key_path or not passphrase:
                            self._send_json(
                                400,
                                {
                                    "ok": False,
                                    "error": {"code": "INVALID_ARGUMENT", "message": "Faltan import_key_path o passphrase"},
                                },
                            )
                            return
                        res = parent._deps["setup_use_case"].execute(
                            import_key_path=import_key_path,
                            passphrase=passphrase,
                        )
                        self._send_json(200, res)
                        return

                    if path == "/api/integrate":
                        res = parent._deps["agent_integration_use_case"].install("all")
                        self._send_json(200, res)
                        return

                    if path == "/api/shutdown":
                        parent.shutdown_event.set()
                        self._send_json(200, {"ok": True, "closed": True})
                        return

                    self._send_json(404, {"ok": False, "error": {"message": "Ruta no encontrada"}})
                except AppError as exc:
                    self._send_json(400, {"ok": False, "error": {"code": exc.code, "message": str(exc)}})
                except Exception as exc:
                    self._send_json(
                        500,
                        {"ok": False, "error": {"code": "INTERNAL_ERROR", "message": f"{type(exc).__name__}: {exc}"}},
                    )

        self._httpd = _ReusableHTTPServer(("127.0.0.1", self._port), Handler)
        actual_port = int(self._httpd.server_address[1])
        self.url = f"http://127.0.0.1:{actual_port}/"
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self.url

    def stop(self) -> None:
        """Detiene el servidor web local."""
        self.shutdown_event.set()
        self._close_manifest_session()
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
