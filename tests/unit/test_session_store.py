# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas unitarias de almacenamiento seguro de sesión y su uso desde CLI."""

from __future__ import annotations

import io
import json
import os
import shutil
import unittest
from pathlib import Path
from unittest import mock
from uuid import uuid4

from github_token_manager.application.use_cases import (
    ExecWithSessionUseCase,
    GitCredentialUseCase,
    LoginUseCase,
    StartSessionUseCase,
    WhoAmIUseCase,
)
from github_token_manager.errors import AuthError, UsageError
from github_token_manager.infrastructure.audit_log import HashChainedAuditLog
from github_token_manager.infrastructure.session_store import (
    FileSessionStore,
    retry_on_permission_error,
)
from github_token_manager.presentation.cli import run
from github_token_manager.presentation.menu import run_menu

_TMP_ROOT = Path(__file__).resolve().parents[2] / "tmp_tests"


class _FakeGitHub:
    def get_user(self, token: str) -> dict:
        return {"login": "ydalgo", "id": 1, "token_echo": token}


class _MemorySessionStore:
    def __init__(self, initial: str | None = None) -> None:
        self.token = initial

    def save(self, token: str) -> None:
        self.token = token

    def load(self) -> str | None:
        return self.token

    def clear(self) -> None:
        self.token = None


class FileSessionStoreTest(unittest.TestCase):
    def setUp(self) -> None:
        _TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.dir = _TMP_ROOT / f"sess_{uuid4().hex}"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.store = FileSessionStore(str(self.dir))

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_load_sin_sesion_devuelve_none(self) -> None:
        self.assertIsNone(self.store.load())

    def test_save_y_load_y_clear(self) -> None:
        secret = "gho_tokenDePrueba123456"
        self.store.save(secret)
        session_file = self.dir / FileSessionStore.DEFAULT_FILENAME
        self.assertTrue(session_file.is_file())
        if os.name == "nt":
            # En Windows DPAPI el archivo no contiene el token en texto plano.
            self.assertNotIn(secret.encode("utf-8"), session_file.read_bytes())
        self.assertEqual(self.store.load(), secret)
        self.store.clear()
        self.assertFalse(session_file.exists())
        self.assertIsNone(self.store.load())

    def test_save_vacio_falla(self) -> None:
        with self.assertRaises(UsageError):
            self.store.save("")

    def test_sesion_caduca_tras_ttl_y_se_limpia(self) -> None:
        expired_store = FileSessionStore(str(self.dir), ttl_seconds=-1)
        expired_store.save("tok-caducado")
        session_file = self.dir / FileSessionStore.DEFAULT_FILENAME
        self.assertTrue(session_file.is_file())
        self.assertIsNone(expired_store.load())
        self.assertFalse(session_file.exists())

    def test_sesion_corrupta_falla_sin_filtrar_contenido(self) -> None:
        if os.name != "nt":
            self.skipTest("Validación específica de blob DPAPI en Windows")
        session_file = self.dir / FileSessionStore.DEFAULT_FILENAME
        session_file.write_bytes(b"NO_ES_BASE64_NI_DPAPI!!!")
        with self.assertRaises(UsageError) as ctx:
            self.store.load()
        self.assertNotIn("NO_ES_BASE64", str(ctx.exception))

    def test_retry_on_permission_error_recupera_y_propaga_si_persiste(self) -> None:
        calls = {"n": 0}

        def _flaky() -> str:
            calls["n"] += 1
            if calls["n"] < 3:
                raise PermissionError("bloqueo transitorio")
            return "ok"

        with mock.patch("github_token_manager.infrastructure.session_store.time.sleep"):
            self.assertEqual(retry_on_permission_error(_flaky, attempts=3), "ok")
        self.assertEqual(calls["n"], 3)

        def _always_fail() -> None:
            raise PermissionError("bloqueo persistente")

        with mock.patch("github_token_manager.infrastructure.session_store.time.sleep"):
            with self.assertRaises(PermissionError):
                retry_on_permission_error(_always_fail, attempts=2)

    def test_save_reintenta_ante_permission_error_en_replace(self) -> None:
        real_replace = os.replace
        calls = {"n": 0}

        def _flaky_replace(src, dst) -> None:
            calls["n"] += 1
            if calls["n"] < 2:
                raise PermissionError("archivo en uso")
            real_replace(src, dst)

        with mock.patch("github_token_manager.infrastructure.session_store.os.replace", side_effect=_flaky_replace):
            with mock.patch("github_token_manager.infrastructure.session_store.time.sleep"):
                self.store.save("tok-reintento")
        self.assertEqual(calls["n"], 2)
        self.assertEqual(self.store.load(), "tok-reintento")

    def test_audit_log_reintenta_ante_permission_error_y_conserva_cadena(self) -> None:
        audit = HashChainedAuditLog(self.dir)
        audit.record("git", "status", "rc_0")

        real_open = Path.open
        calls = {"n": 0}

        def _flaky_open(path_obj: Path, *args, **kwargs):
            mode = args[0] if args else kwargs.get("mode", "r")
            if path_obj.name == "audit.jsonl" and "a" in str(mode):
                calls["n"] += 1
                if calls["n"] < 2:
                    raise PermissionError("audit.jsonl bloqueado")
            return real_open(path_obj, *args, **kwargs)

        with mock.patch.object(Path, "open", _flaky_open):
            with mock.patch("github_token_manager.infrastructure.session_store.time.sleep"):
                audit.record("git", "add", "rc_0")

        self.assertEqual(calls["n"], 2)
        result = audit.verify_chain()
        self.assertTrue(result["valid"])
        self.assertEqual(result["entries"], 2)


class CliSessionIntegrationTest(unittest.TestCase):
    def test_whoami_usa_sesion_guardada_y_logout_la_limpia(self) -> None:
        store = _MemorySessionStore("tok-guardado")
        out = io.StringIO()
        err = io.StringIO()
        deps = {
            "whoami_use_case": WhoAmIUseCase(_FakeGitHub()),
            "session_store": store,
            "stdout": out,
            "stderr": err,
        }

        code = run(["whoami"], deps=deps)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["data"]["login"], "ydalgo")

        out_logout = io.StringIO()
        deps["stdout"] = out_logout
        code_logout = run(["logout"], deps=deps)
        self.assertEqual(code_logout, 0)
        self.assertTrue(json.loads(out_logout.getvalue())["data"]["logged_out"])
        self.assertIsNone(store.load())

    def test_git_credential_get_devuelve_token_y_store_ignora(self) -> None:
        store = _MemorySessionStore("tok-git-123")
        out = io.StringIO()
        deps = {
            "git_credential_use_case": GitCredentialUseCase(store),
            "stdin": io.StringIO("protocol=https\nhost=github.com\n\n"),
            "stdout": out,
            "stderr": io.StringIO(),
        }
        code = run(["git-credential", "get"], deps=deps)
        self.assertEqual(code, 0)
        self.assertIn("username=x-access-token\n", out.getvalue())
        self.assertIn("password=tok-git-123\n", out.getvalue())

        out_other = io.StringIO()
        deps["stdin"] = io.StringIO("protocol=https\nhost=gitlab.com\n\n")
        deps["stdout"] = out_other
        self.assertEqual(run(["git-credential", "get"], deps=deps), 0)
        self.assertEqual(out_other.getvalue(), "")

        out_store = io.StringIO()
        deps["stdin"] = io.StringIO("protocol=https\nhost=github.com\n\n")
        deps["stdout"] = out_store
        self.assertEqual(run(["git-credential", "store"], deps=deps), 0)
        self.assertEqual(out_store.getvalue(), "")

    def test_exec_inyecta_token_y_config_git_en_entorno(self) -> None:
        store = _MemorySessionStore("tok-exec-xyz")
        captured: dict = {}

        class _Completed:
            returncode = 0

        def _fake_runner(cmd, env=None):
            captured["cmd"] = cmd
            captured["env"] = env
            return _Completed()

        use_case = ExecWithSessionUseCase(store)
        rc = use_case.execute(["git", "push", "origin", "main"], runner=_fake_runner, base_env={})
        self.assertEqual(rc, 0)
        self.assertEqual(captured["cmd"], ["git", "push", "origin", "main"])
        env = captured["env"]
        self.assertEqual(env["GITHUB_TOKEN"], "tok-exec-xyz")
        self.assertEqual(env["GH_TOKEN"], "tok-exec-xyz")
        self.assertEqual(env["GIT_CONFIG_COUNT"], "2")
        self.assertEqual(env["GIT_CONFIG_KEY_0"], "credential.helper")
        self.assertEqual(env["GIT_CONFIG_VALUE_0"], "")
        self.assertEqual(env["GIT_CONFIG_KEY_1"], "http.https://github.com/.extraheader")
        self.assertTrue(env["GIT_CONFIG_VALUE_1"].startswith("AUTHORIZATION: basic "))

    def test_exec_sin_sesion_devuelve_codigo_1(self) -> None:
        store = _MemorySessionStore(None)
        err = io.StringIO()
        deps = {
            "exec_use_case": ExecWithSessionUseCase(store),
            "stdout": io.StringIO(),
            "stderr": err,
        }
        code = run(["exec", "--", "git", "status"], deps=deps)
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(err.getvalue())["error"]["code"], "CONFIG_ERROR")

    def test_start_reutiliza_sesion_activa_o_inicia_login_si_falta(self) -> None:
        class _Flow:
            def __init__(self) -> None:
                self.scopes: list[str] = []

            def request_device_code(self, client_id: str, scope: str = "") -> dict:
                self.scopes.append(scope)
                return {
                    "device_code": "dc-1",
                    "user_code": "ABCD-1234",
                    "verification_uri": "https://github.com/login/device",
                    "expires_in": 900,
                    "interval": 1,
                }

            def poll_access_token(self, client_id: str, device_code: str) -> dict:
                return {"access_token": "tok-nuevo"}

        # 1. Sin sesión -> ejecuta login con scope 'repo' y devuelve session='nueva'.
        store = _MemorySessionStore(None)
        flow = _Flow()
        login_uc = LoginUseCase(flow, notify=lambda m: None, sleep=lambda s: None, session_store=store)
        start_uc = StartSessionUseCase(store, login_uc, WhoAmIUseCase(_FakeGitHub()))
        out = io.StringIO()
        code = run(["start"], deps={"start_use_case": start_uc, "stdout": out, "stderr": io.StringIO()})
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["data"]["session"], "nueva")
        self.assertEqual(payload["data"]["login"], "ydalgo")
        self.assertEqual(flow.scopes, ["repo workflow"])

        # 2. Con sesión activa -> reutiliza sin volver a pedir device code.
        out2 = io.StringIO()
        code2 = run(["start"], deps={"start_use_case": start_uc, "stdout": out2, "stderr": io.StringIO()})
        self.assertEqual(code2, 0)
        self.assertEqual(json.loads(out2.getvalue())["data"]["session"], "activa")
        self.assertEqual(len(flow.scopes), 1)

    def test_menu_interactivo_ejecuta_opciones_y_sale(self) -> None:
        class _FakePlatform:
            def execute(self) -> dict:
                return {"schema": "gtm/v1", "ok": True, "data": {"os": "Windows"}}

        store = _MemorySessionStore("tok-menu")
        outputs: list[str] = []
        choices = iter(["2", "8", "4", "0"])
        deps = {
            "session_store": store,
            "whoami_use_case": WhoAmIUseCase(_FakeGitHub()),
            "platform_use_case": _FakePlatform(),
        }
        rc = run_menu(deps, input_fn=lambda _prompt: next(choices), output_fn=outputs.append)
        self.assertEqual(rc, 0)
        joined = "\n".join(outputs)
        self.assertIn("ydalgo", joined)
        self.assertIn("Windows", joined)
        self.assertIn("logged_out", joined)
        self.assertIsNone(store.load())


if __name__ == "__main__":
    unittest.main()
