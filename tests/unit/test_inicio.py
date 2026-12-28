# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas unitarias para la consola de inicio, guia web local, Git auto y lanzadores."""

from __future__ import annotations

import hashlib
import http.server
import io
import json
import re
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

from github_token_manager.errors import UsageError
from github_token_manager.infrastructure.git_local import auto_install_git_windows
from github_token_manager.infrastructure.web_guide import WebGuideServer, collect_environment_status
from github_token_manager.presentation.inicio import run_inicio

ROOT = Path(__file__).resolve().parents[2]


def _fake_deps(project_root: Path | None = None) -> dict:
    platform_uc = MagicMock()
    platform_uc.execute.return_value = {
        "schema": "gtm/v1",
        "ok": True,
        "data": {"os": "Windows", "python_version": "3.12.10", "config_dir": "C:/cfg"},
    }
    tools_uc = MagicMock()
    tools_uc.execute.return_value = {
        "schema": "gtm/v1",
        "ok": True,
        "data": {
            "tools": {"git": {"available": True, "version": "git version 2.40.0"}},
            "runtime_present": True,
            "binarios_present": False,
        },
    }
    doctor_uc = MagicMock()
    doctor_uc.execute.return_value = {
        "schema": "gtm/v1",
        "ok": False,
        "data": {"checks": [{"name": "configuracion", "status": "fail", "detail": "Falta config"}]},
    }
    setup_uc = MagicMock()
    setup_uc.execute.return_value = {
        "schema": "gtm/v1",
        "ok": True,
        "data": {"configured": True, "app_id": "12345"},
    }
    agent_uc = MagicMock()
    agent_uc.status.return_value = {"schema": "gtm/v1", "ok": True, "data": {"agents": []}}
    agent_uc.install.return_value = {"schema": "gtm/v1", "ok": True, "data": {"installed": [], "total": 0}}
    session_store = MagicMock()
    session_store.load.return_value = None

    return {
        "platform_use_case": platform_uc,
        "tools_status_use_case": tools_uc,
        "doctor_use_case": doctor_uc,
        "setup_use_case": setup_uc,
        "agent_integration_use_case": agent_uc,
        "session_store": session_store,
        "project_root": project_root,
        "config_dir": Path("C:/cfg"),
        "profile": "default",
    }


def _post_json(url: str, body: dict, csrf: str) -> tuple[int, dict]:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "X-GTM-Token": csrf},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        payload = json.loads(exc.read().decode("utf-8"))
        code = exc.code
        exc.close()
        return code, payload


class WebGuideAndInicioTest(unittest.TestCase):
    def test_servidor_web_cambia_config_dir_protege_csrf_y_no_rompe_fetch_en_excepciones(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            deps = _fake_deps(project_root=proj)
            deps["agent_integration_use_case"].install.side_effect = PermissionError("Acceso denegado simulado")
            deps["auto_install_git_fn"] = lambda: {"installed": True, "mode": "portable-binarios"}
            deps["manifest_session_factory"] = lambda name, cdir, prof: {
                "start_url": "http://127.0.0.1:9999/",
                "done_event": threading.Event(),
                "result_box": {},
                "error_box": [],
                "server": None,
            }

            server = WebGuideServer(deps)
            url = server.start()
            try:
                with urllib.request.urlopen(url, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    page = resp.read().decode("utf-8")
                self.assertIn("Cambiar carpeta", page)
                self.assertIn("Cerrar programa completo", page)
                # El estado de Git debe reflejarse en la guia web (regresion de
                # collect_environment_status anidando data["tools"]).
                self.assertIn("git version 2.40.0", page)

                csrf_match = re.search(r"window\.__GTM_CONFIG__\s*=\s*(\{.*?\});", page)
                self.assertIsNotNone(csrf_match)
                csrf = json.loads(csrf_match.group(1))["csrf"]

                # Assets estaticos separados (CSS y JS)
                with urllib.request.urlopen(url + "static/gtm.css", timeout=5) as css_resp:
                    self.assertEqual(css_resp.status, 200)
                    self.assertIn("--accent:", css_resp.read().decode("utf-8"))
                with urllib.request.urlopen(url + "static/gtm.js", timeout=5) as js_resp:
                    self.assertEqual(js_resp.status, 200)
                    js_text = js_resp.read().decode("utf-8")
                    self.assertIn("/api/setup/existing", js_text)
                    self.assertIn("/api/setup/import", js_text)

                # Sin CSRF -> 403 JSON
                req_no_csrf = urllib.request.Request(url + "api/doctor", data=b"{}", method="POST")
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req_no_csrf, timeout=5)
                self.assertEqual(ctx.exception.code, 403)
                ctx.exception.close()

                # Cambiar carpeta de configuracion
                new_cfg = proj / "mi_config"
                code, cfg_res = _post_json(url + "api/config-dir", {"config_dir": str(new_cfg)}, csrf)
                self.assertEqual(code, 200)
                self.assertTrue(cfg_res["ok"])
                self.assertTrue(new_cfg.is_dir())
                self.assertEqual((proj / "datos" / "config_dir.txt").read_text(encoding="utf-8").strip(), str(new_cfg.resolve()))

                # Excepcion AppError en doctor devuelve JSON 400 con str(exc)
                deps["doctor_use_case"].execute.side_effect = UsageError("CONFIG_ERROR", "Falta app_id")
                code, doc_res = _post_json(url + "api/doctor", {}, csrf)
                self.assertEqual(code, 400)
                self.assertFalse(doc_res["ok"])
                self.assertEqual(doc_res["error"]["message"], "Falta app_id")

                # Excepcion no-AppError en integrate devuelve JSON 500 limpio (nunca corta socket)
                code, int_res = _post_json(url + "api/integrate", {}, csrf)
                self.assertEqual(code, 500)
                self.assertFalse(int_res["ok"])
                self.assertIn("PermissionError", int_res["error"]["message"])

                # Instalar Git llama al instalador automatico
                code, git_res = _post_json(url + "api/git/install", {}, csrf)
                self.assertEqual(code, 200)
                self.assertTrue(git_res["data"]["installed"])

                # Setup devuelve start_url sin abrir proceso externo desde Python
                code, setup_res = _post_json(url + "api/setup/start", {"app_name": "mi-app"}, csrf)
                self.assertEqual(code, 200)
                self.assertEqual(setup_res["start_url"], "http://127.0.0.1:9999/")

                # Bootstrap llama a execute(check_only=False) sin TypeError
                bootstrap_uc = MagicMock()
                bootstrap_uc.execute.return_value = {"schema": "gtm/v1", "ok": True, "data": {"actions": {}}}
                deps["bootstrap_use_case"] = bootstrap_uc
                code, boot_res = _post_json(url + "api/bootstrap", {}, csrf)
                self.assertEqual(code, 200)
                self.assertTrue(boot_res["ok"])
                bootstrap_uc.execute.assert_called_once_with(check_only=False)

                # Si falta pip en el embebido, /api/bootstrap instala en el Python del sistema
                bootstrap_uc.execute.return_value = {
                    "schema": "gtm/v1",
                    "ok": False,
                    "data": {"dependencies": {"pyjwt_crypto": {"status": "error", "detail": "No module named pip"}}},
                }
                deps["system_pyjwt_installer"] = lambda: (True, "C:/Python314/python.exe", "")
                code, boot_fb = _post_json(url + "api/bootstrap", {}, csrf)
                self.assertEqual(code, 200)
                self.assertTrue(boot_fb["ok"])
                self.assertFalse(boot_fb["data"]["restart_required"])

                # Browse devuelve la ruta seleccionada sin abrir dialogo real en test
                deps["path_picker_fn"] = lambda mode, flt: "C:/tmp/mi-app.pem" if mode == "file" else "C:/tmp"
                code, browse_res = _post_json(url + "api/browse", {"mode": "file", "filter": "pem"}, csrf)
                self.assertEqual(code, 200)
                self.assertTrue(browse_res["ok"])
                self.assertEqual(browse_res["path"], "C:/tmp/mi-app.pem")
                self.assertFalse(browse_res["cancelled"])

                # Login rapido OAuth Device Flow devuelve user_code y guarda sesion al completar
                fake_oauth = MagicMock()
                fake_oauth.request_device_code.return_value = {
                    "device_code": "dev-123",
                    "user_code": "ABCD-1234",
                    "verification_uri": "https://github.com/login/device",
                    "interval": 1,
                    "expires_in": 30,
                }
                fake_oauth.poll_access_token.return_value = {"access_token": "tok-demo"}
                deps["oauth_client"] = fake_oauth
                code, login_start = _post_json(url + "api/login/start", {}, csrf)
                self.assertEqual(code, 200)
                self.assertTrue(login_start["ok"])
                self.assertEqual(login_start["user_code"], "ABCD-1234")
            finally:
                server.stop()

    def test_auto_install_git_windows_verifica_sha256_y_cae_a_portable(self) -> None:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("cmd/git.exe", b"fake-git")
        zip_bytes = buf.getvalue()
        zip_sha = hashlib.sha256(zip_bytes).hexdigest()

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)

            class _ReleaseHandler(http.server.BaseHTTPRequestHandler):
                def log_message(self, format, *args):
                    return

                def do_GET(self):
                    if self.path == "/latest":
                        port = self.server.server_port
                        payload = json.dumps(
                            {
                                "tag_name": "v2.47.1.windows.1",
                                "body": f"MinGit-2.47.1-64-bit.zip | {zip_sha}\n",
                                "assets": [
                                    {
                                        "name": "MinGit-2.47.1-64-bit.zip",
                                        "browser_download_url": f"http://127.0.0.1:{port}/MinGit-2.47.1-64-bit.zip",
                                    }
                                ],
                            }
                        ).encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(payload)))
                        self.end_headers()
                        self.wfile.write(payload)
                        return
                    if self.path == "/MinGit-2.47.1-64-bit.zip":
                        self.send_response(200)
                        self.send_header("Content-Length", str(len(zip_bytes)))
                        self.end_headers()
                        self.wfile.write(zip_bytes)
                        return
                    self.send_response(404)
                    self.end_headers()

            srv = http.server.HTTPServer(("127.0.0.1", 0), _ReleaseHandler)
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            try:
                res = auto_install_git_windows(proj, api_url=f"http://127.0.0.1:{srv.server_port}/latest")
                self.assertTrue(res["installed"])
                self.assertEqual(res["mode"], "portable-binarios")
                self.assertTrue((proj / "binarios" / "cmd" / "git.exe").is_file())
            finally:
                srv.shutdown()
                srv.server_close()

    def test_run_inicio_abre_navegador_muestra_guia_y_cierra_servidor(self) -> None:
        deps = _fake_deps()
        deps["environment_status_fn"] = lambda: collect_environment_status(deps)
        created: list[WebGuideServer] = []

        def factory() -> WebGuideServer:
            srv = WebGuideServer(deps)
            created.append(srv)
            return srv

        deps["web_guide_factory"] = factory

        opened: list[str] = []
        outputs: list[str] = []
        answers = iter(["3", "0"])

        rc = run_inicio(
            deps,
            input_fn=lambda _prompt: next(answers),
            output_fn=outputs.append,
            open_browser=lambda u: opened.append(u) or True,
            no_browser=False,
        )
        self.assertEqual(rc, 0)
        self.assertEqual(len(opened), 1)
        self.assertTrue(opened[0].startswith("http://127.0.0.1:"))
        joined = "\n".join(outputs)
        self.assertIn("Consola de inicio y guia paso a paso", joined)
        self.assertIn("Git               : Instalado (git version 2.40.0)", joined)
        self.assertTrue(created[0].shutdown_event.is_set())

    def test_render_html_muestra_opcion_app_existente_y_aviso_si_configurada(self) -> None:
        from github_token_manager.infrastructure.web_guide import _render_html

        html_new = _render_html("tok", {"platform": {}, "tools": {}, "configured": False, "session_active": False})
        self.assertIn("gtm.runSetupExisting()", html_new)
        self.assertIn("gtm.runSetupImport()", html_new)
        self.assertIn("/static/gtm.css", html_new)
        self.assertIn("/static/gtm.js", html_new)
        self.assertNotIn("<style>", html_new)
        self.assertNotIn("Ya configurada:", html_new)

        html_cfg = _render_html("tok", {"platform": {}, "tools": {}, "configured": True, "session_active": False})
        self.assertIn("Ya configurada:", html_cfg)

    def test_auto_install_git_windows_usa_temp_local_y_suppressmsgboxes(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import patch

        exe_bytes = b"fake-inno-installer"
        exe_sha = hashlib.sha256(exe_bytes).hexdigest()
        release_json = json.dumps(
            {
                "tag_name": "v2.56.1.windows.2",
                "body": f"Git-2.56.1.2-64-bit.exe | {exe_sha}\n",
                "assets": [
                    {
                        "name": "Git-2.56.1.2-64-bit.exe",
                        "browser_download_url": "https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/Git-2.56.1.2-64-bit.exe",
                    }
                ],
            }
        ).encode("utf-8")

        class _FakeResp:
            def __init__(self, payload: bytes) -> None:
                self._payload = payload
                self._pos = 0

            def read(self, size: int = -1) -> bytes:
                if self._pos >= len(self._payload):
                    return b""
                if size is None or size < 0:
                    data = self._payload[self._pos:]
                    self._pos = len(self._payload)
                    return data
                data = self._payload[self._pos:self._pos + size]
                self._pos += len(data)
                return data

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        calls: list[tuple[list[str], dict]] = []

        def _fake_runner(cmd, **kwargs):
            calls.append((cmd, kwargs))
            return SimpleNamespace(returncode=0)

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            with patch(
                "github_token_manager.infrastructure.git_local.urllib.request.urlopen",
                side_effect=[_FakeResp(release_json), _FakeResp(exe_bytes)],
            ):
                res = auto_install_git_windows(proj, runner=_fake_runner)

            self.assertTrue(res["installed"])
            self.assertEqual(res["mode"], "system-silent")
            self.assertEqual(len(calls), 1)
            cmd, kw = calls[0]
            self.assertIn("/SUPPRESSMSGBOXES", cmd)
            self.assertIn("/CURRENTUSER", cmd)
            expected_tmp = str(proj / "datos" / "descargas" / "tmp")
            self.assertEqual(kw["env"]["TEMP"], expected_tmp)
            self.assertEqual(kw["env"]["TMP"], expected_tmp)
            self.assertFalse((proj / "datos" / "descargas" / "tmp").exists())


if __name__ == "__main__":
    unittest.main()
