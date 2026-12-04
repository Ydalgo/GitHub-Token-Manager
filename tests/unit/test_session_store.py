"""Pruebas unitarias de almacenamiento seguro de sesión y su uso desde CLI."""

from __future__ import annotations

import io
import json
import os
import shutil
import unittest
from pathlib import Path
from uuid import uuid4

from github_token_manager.application.use_cases import (
    ExecWithSessionUseCase,
    GitCredentialUseCase,
    WhoAmIUseCase,
)
from github_token_manager.errors import UsageError
from github_token_manager.infrastructure.session_store import FileSessionStore
from github_token_manager.presentation.cli import run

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

    def test_sesion_corrupta_falla_sin_filtrar_contenido(self) -> None:
        if os.name != "nt":
            self.skipTest("Validación específica de blob DPAPI en Windows")
        session_file = self.dir / FileSessionStore.DEFAULT_FILENAME
        session_file.write_bytes(b"NO_ES_BASE64_NI_DPAPI!!!")
        with self.assertRaises(UsageError) as ctx:
            self.store.load()
        self.assertNotIn("NO_ES_BASE64", str(ctx.exception))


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


if __name__ == "__main__":
    unittest.main()
