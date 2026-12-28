# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Servidor web local autohospedado para la guia inicial de GitHub Token Manager.

Las plantillas HTML, estilos CSS y logica cliente JavaScript residen en
`recursos/web/` como fuente unica reutilizable.
"""

from __future__ import annotations

import html
import http.server
import importlib.util
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from github_token_manager.dependencias import DEFAULT_APP_MANIFEST_NAME, WEB_STATIC_DIR_REL
from github_token_manager.errors import AppError

_STATIC_CONTENT_TYPES: dict[str, str] = {
    "/static/gtm.css": "text/css; charset=utf-8",
    "/static/gtm.js": "application/javascript; charset=utf-8",
}


_FILE_FILTERS: dict[str, str] = {
    "pem": "Claves PEM (*.pem)|*.pem|Todos los archivos (*.*)|*.*",
    "gtmpem": "Claves cifradas (*.gtmpem)|*.gtmpem|Todos los archivos (*.*)|*.*",
    "": "Todos los archivos (*.*)|*.*",
}


def _open_native_picker(mode: str, file_filter: str = "") -> str | None:
    """Abre un selector nativo de carpeta o archivo y devuelve la ruta elegida."""
    safe_mode = "folder" if mode == "folder" else "file"
    safe_filter = _FILE_FILTERS.get(file_filter, _FILE_FILTERS[""])
    if os.name == "nt":
        if safe_mode == "folder":
            ps_script = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$d = New-Object System.Windows.Forms.FolderBrowserDialog; "
                "$d.Description = 'Selecciona la carpeta de configuracion'; "
                "if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { "
                "[Console]::Out.Write($d.SelectedPath) }"
            )
        else:
            ps_script = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$d = New-Object System.Windows.Forms.OpenFileDialog; "
                f"$d.Filter = '{safe_filter}'; "
                "if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { "
                "[Console]::Out.Write($d.FileName) }"
            )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-Command", ps_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
        selected = (proc.stdout or "").strip()
        return selected or None

    cmd = ["zenity", "--file-selection"]
    if safe_mode == "folder":
        cmd.append("--directory")
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except OSError:
        return None
    selected = (proc.stdout or "").strip() if proc.returncode == 0 else ""
    return selected or None


def _install_pyjwt_in_system_python() -> tuple[bool, str, str]:
    """Busca un Python del sistema con pip e instala PyJWT y cryptography."""
    candidates: list[str] = []
    if os.name == "nt":
        try:
            where_proc = subprocess.run(
                ["where", "python"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if where_proc.returncode == 0:
                candidates.extend(ln.strip() for ln in where_proc.stdout.splitlines() if ln.strip())
        except (OSError, subprocess.SubprocessError):
            pass
    for name in ("python3", "python"):
        found = shutil.which(name)
        if found and found not in candidates:
            candidates.append(found)

    current_exe = os.path.normcase(os.path.abspath(sys.executable))
    runtime_dir = Path(sys.executable).resolve().parent
    site_packages = runtime_dir / "Lib" / "site-packages"
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}"

    for py_bin in candidates:
        norm = os.path.normcase(os.path.abspath(py_bin))
        if norm == current_exe or "windowsapps" in norm:
            continue
        try:
            pip_chk = subprocess.run(
                [py_bin, "-m", "pip", "--version"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if pip_chk.returncode != 0:
                continue
            site_packages.mkdir(parents=True, exist_ok=True)
            inst = subprocess.run(
                [
                    py_bin,
                    "-m",
                    "pip",
                    "install",
                    "--python-version",
                    py_ver,
                    "--only-binary=:all:",
                    "--upgrade",
                    "--target",
                    str(site_packages),
                    "PyJWT",
                    "cryptography",
                ],
                capture_output=True,
                text=True,
                timeout=180,
            )
            if inst.returncode == 0:
                for pth_file in runtime_dir.glob("python*._pth"):
                    lines = [ln.rstrip("\r\n") for ln in pth_file.read_text(encoding="utf-8-sig").splitlines()]
                    if "Lib\\site-packages" not in lines and "Lib/site-packages" not in lines:
                        lines.insert(1 if len(lines) > 0 else 0, "Lib\\site-packages")
                        pth_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
                sp_str = str(site_packages)
                if sp_str not in sys.path:
                    sys.path.insert(0, sp_str)
                return True, py_bin, ""
            return False, py_bin, (inst.stderr or inst.stdout or "").strip()[:300]
        except (OSError, subprocess.SubprocessError) as exc:
            return False, py_bin, type(exc).__name__
    return False, "", "No se encontro un Python del sistema con pip disponible."


def _refresh_token_signers(deps: dict[str, Any]) -> None:
    """Actualiza _token_signer en casos de uso si PyJWT acaba de instalarse."""
    if not (importlib.util.find_spec("jwt") and importlib.util.find_spec("cryptography")):
        return
    try:
        from github_token_manager.infrastructure.jwt_signer import PyJwtSigner

        signer = PyJwtSigner()
    except ImportError:
        return
    for val in deps.values():
        if hasattr(val, "_token_signer") and getattr(val, "_token_signer", None) is None:
            setattr(val, "_token_signer", signer)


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
        "pyjwt_available": bool(importlib.util.find_spec("jwt") and importlib.util.find_spec("cryptography")),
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
    pyjwt_ok = bool(status.get("pyjwt_available"))
    client_config = {
        "csrf": csrf_token,
        "portableCfg": str(status.get("portable_config_dir", "")),
        "pyjwtAvailable": pyjwt_ok,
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
        self._login_session: dict[str, Any] | None = None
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
                    if path == "/api/login/status":
                        lsess = parent._login_session
                        if lsess is None:
                            self._send_json(200, {"done": False, "active": False})
                            return
                        if not lsess["done_event"].is_set():
                            self._send_json(200, {"done": False, "active": True})
                            return
                        err = lsess["error_box"][0] if lsess["error_box"] else None
                        res = dict(lsess["result_box"]) if lsess["result_box"] else {}
                        parent._login_session = None
                        if err is not None:
                            self._send_json(200, {"done": True, "ok": False, "error": {"message": str(err)}})
                        else:
                            self._send_json(
                                200,
                                {
                                    "done": True,
                                    "ok": True,
                                    "message": res.get("message") or "Sesion iniciada correctamente en GitHub.",
                                    "data": res,
                                },
                            )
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
                        _refresh_token_signers(parent._deps)
                        res = parent._deps["doctor_use_case"].execute(check_network=True)
                        self._send_json(200, res)
                        return

                    if path == "/api/login/start":
                        from github_token_manager.application.use_cases import StartSessionUseCase
                        from github_token_manager.infrastructure.oauth import GitHubOAuthDeviceFlow

                        client_id = str(body.get("client_id") or StartSessionUseCase.DEFAULT_CLIENT_ID).strip()
                        scope = str(body.get("scope") or "repo workflow").strip()
                        oauth = parent._deps.get("oauth_client") or GitHubOAuthDeviceFlow()
                        code_info = oauth.request_device_code(client_id, scope)
                        device_code = str(code_info.get("device_code") or "")
                        user_code = str(code_info.get("user_code") or "")
                        verification_uri = str(code_info.get("verification_uri") or "https://github.com/login/device")
                        interval = max(1, int(code_info.get("interval") or 5))
                        expires_in = max(30, int(code_info.get("expires_in") or 900))
                        if not device_code or not user_code:
                            self._send_json(
                                502,
                                {"ok": False, "error": {"message": "GitHub no devolvio un codigo de dispositivo valido."}},
                            )
                            return

                        done_ev = threading.Event()
                        result_box: dict[str, Any] = {}
                        error_box: list[str] = []
                        parent._login_session = {
                            "done_event": done_ev,
                            "result_box": result_box,
                            "error_box": error_box,
                        }

                        def _poll_device_login() -> None:
                            deadline = time.monotonic() + expires_in
                            wait_sec = interval
                            try:
                                while time.monotonic() < deadline and not parent.shutdown_event.is_set():
                                    time.sleep(wait_sec)
                                    if parent.shutdown_event.is_set():
                                        return
                                    tok = oauth.poll_access_token(client_id, device_code)
                                    access_token = tok.get("access_token")
                                    if access_token:
                                        store = parent._deps.get("session_store")
                                        if store is not None:
                                            store.save(str(access_token))
                                        login_name = ""
                                        whoami_uc = parent._deps.get("whoami_use_case")
                                        if whoami_uc is not None:
                                            try:
                                                who = whoami_uc.execute(str(access_token))
                                                login_name = str((who.get("data") or {}).get("login") or "")
                                            except Exception:
                                                login_name = ""
                                        result_box["login"] = login_name
                                        result_box["message"] = (
                                            f"Sesion iniciada como {login_name}."
                                            if login_name
                                            else "Sesion iniciada correctamente en GitHub."
                                        )
                                        done_ev.set()
                                        return
                                    err_code = str(tok.get("error") or "")
                                    if err_code == "slow_down":
                                        wait_sec += 5
                                    elif err_code in ("expired_token", "access_denied"):
                                        error_box.append("La autorizacion fue cancelada o expiro en GitHub.")
                                        done_ev.set()
                                        return
                                error_box.append("Tiempo de espera agotado esperando autorizacion en GitHub.")
                            except Exception as exc:
                                error_box.append(str(exc))
                            finally:
                                done_ev.set()

                        threading.Thread(target=_poll_device_login, daemon=True).start()
                        self._send_json(
                            200,
                            {
                                "ok": True,
                                "user_code": user_code,
                                "verification_uri": verification_uri,
                                "interval": interval,
                            },
                        )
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

                    if path == "/api/browse":
                        mode = str(body.get("mode") or "file").strip()
                        file_filter = str(body.get("filter") or "").strip()
                        picker = parent._deps.get("path_picker_fn") or _open_native_picker
                        selected = picker(mode, file_filter)
                        self._send_json(
                            200,
                            {
                                "ok": True,
                                "path": selected or "",
                                "cancelled": not bool(selected),
                            },
                        )
                        return

                    if path == "/api/bootstrap":
                        uc = parent._deps.get("bootstrap_use_case")
                        if uc is None:
                            self._send_json(
                                400,
                                {
                                    "ok": False,
                                    "error": {"code": "UNAVAILABLE", "message": "Instalador automatico no disponible"},
                                },
                            )
                            return
                        res = uc.execute(check_only=False)
                        if not res.get("ok") and not res.get("error"):
                            data_obj = res.get("data") or {}
                            deps_map = data_obj.get("dependencies") or data_obj.get("actions") or {}
                            pyjwt_act = deps_map.get("pyjwt_crypto", {})
                            detail = str(pyjwt_act.get("detail") or "")
                            if "No module named pip" in detail:
                                fallback_fn = parent._deps.get("system_pyjwt_installer") or _install_pyjwt_in_system_python
                                ok_sys, py_path, err_sys = fallback_fn()
                                if ok_sys:
                                    _refresh_token_signers(parent._deps)
                                    self._send_json(
                                        200,
                                        {
                                            "ok": True,
                                            "message": "PyJWT y cryptography instalados y listos para usar.",
                                            "data": {"python": py_path, "restart_required": False},
                                        },
                                    )
                                    return
                                res["error"] = {
                                    "code": "MISSING_PIP",
                                    "message": "El Python embebido en runtime/python no incluye pip.",
                                    "sugerencia": (
                                        err_sys
                                        or "Ejecuta 'python -m pip install PyJWT cryptography' en tu terminal "
                                        "y reinicia lanzador.cmd."
                                    ),
                                }
                            else:
                                res["error"] = {
                                    "code": "BOOTSTRAP_FAILED",
                                    "message": detail or "No se pudieron instalar las dependencias automaticamente.",
                                }
                        self._send_json(200, res)
                        return

                    if path == "/api/shutdown":
                        parent.shutdown_event.set()
                        self._send_json(200, {"ok": True, "closed": True})
                        return

                    if path == "/api/login/status":
                        lsess = parent._login_session
                        if lsess is None:
                            self._send_json(200, {"done": False, "active": False})
                            return
                        if not lsess["done_event"].is_set():
                            self._send_json(200, {"done": False, "active": True})
                            return
                        err = lsess["error_box"][0] if lsess["error_box"] else None
                        res = dict(lsess["result_box"]) if lsess["result_box"] else {}
                        parent._login_session = None
                        if err is not None:
                            self._send_json(200, {"done": True, "ok": False, "error": {"message": str(err)}})
                        else:
                            self._send_json(
                                200,
                                {
                                    "done": True,
                                    "ok": True,
                                    "message": res.get("message") or "Sesion iniciada correctamente en GitHub.",
                                    "data": res,
                                },
                            )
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
