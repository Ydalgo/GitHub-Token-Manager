# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas de los comandos de diagnóstico: doctor, whoami e init."""

from __future__ import annotations

import io
import json
import shutil
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path

from github_token_manager.application.use_cases import DoctorUseCase, WhoAmIUseCase
from github_token_manager.errors import AuthError, UsageError
from github_token_manager.infrastructure.storage import FileKeyProvider, JsonFileConfigStore
from github_token_manager.presentation.cli import run

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "test_rsa_key.pem"
_TMP_ROOT = Path(__file__).resolve().parents[2] / "tmp_tests"
NOW = datetime(2026, 12, 3, 12, 0, 0, tzinfo=timezone.utc)


class _WorkspaceTempDir:
    def __init__(self) -> None:
        _TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.path = _TMP_ROOT / f"diag-{uuid.uuid4().hex[:12]}"
        self.path.mkdir()

    def cleanup(self) -> None:
        shutil.rmtree(self.path, ignore_errors=True)


class _Clock:
    def now(self) -> datetime:
        return NOW


class _FakeSigner:
    def sign_app_jwt(self, app_id, private_key_pem, now) -> str:
        return "jwt-de-prueba"


class _FakeGitHub:
    def __init__(self, app: dict | None = None) -> None:
        self._app = app or {"slug": "demo", "name": "Demo"}

    def get_app(self, jwt):
        return self._app

    def get_installations(self, jwt):
        return []

    def get_user(self, token):
        return {"login": "ydalgo", "type": "User"}


class _FailingGitHub:
    def get_app(self, jwt):
        raise AuthError("Credenciales de aplicación rechazadas por GitHub (401)")

    def get_installations(self, jwt):
        raise AuthError("Credenciales de aplicación rechazadas por GitHub (401)")

    def get_user(self, token):
        raise AuthError("Credenciales de aplicación rechazadas por GitHub (401)")


class DoctorUseCaseTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = _WorkspaceTempDir()
        self.dir = self._tmp.path

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _store(self, config: dict | None = None) -> JsonFileConfigStore:
        if config is not None:
            (self.dir / "config.json").write_text(json.dumps(config), encoding="utf-8")
        return JsonFileConfigStore(str(self.dir))

    def _doctor(self, store, github=None, signer=None) -> DoctorUseCase:
        return DoctorUseCase(
            config_store=store,
            key_provider=FileKeyProvider(),
            token_signer=_FakeSigner() if signer is None else signer,
            clock=_Clock(),
            github_api=github or _FakeGitHub(),
        )

    def test_sin_configuracion_falla_con_paso_siguiente(self) -> None:
        payload = self._doctor(self._store()).execute()
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["data"]["checks"][0]["status"], "fail")
        self.assertIn("config.json", payload["data"]["next_step"])

    def test_configuracion_sin_clave_falla(self) -> None:
        store = self._store({"app_id": "1", "private_key_path": str(self.dir / "no.pem")})
        payload = self._doctor(store).execute()
        self.assertFalse(payload["ok"])
        self.assertEqual([c["name"] for c in payload["data"]["checks"]], ["configuracion", "clave_privada"])

    def test_configuracion_valida_sin_red_avisa(self) -> None:
        store = self._store({"app_id": "1", "private_key_path": str(FIXTURE)})
        payload = self._doctor(store).execute(check_network=False)
        self.assertTrue(payload["ok"])
        statuses = {c["name"]: c["status"] for c in payload["data"]["checks"]}
        self.assertEqual(statuses["github"], "warn")

    def test_con_red_y_github_ok(self) -> None:
        store = self._store({"app_id": "1", "private_key_path": str(FIXTURE)})
        payload = self._doctor(store).execute(check_network=True)
        self.assertTrue(payload["ok"])
        statuses = {c["name"]: c["status"] for c in payload["data"]["checks"]}
        self.assertEqual(statuses["github"], "ok")

    def test_con_red_y_github_rechaza(self) -> None:
        store = self._store({"app_id": "1", "private_key_path": str(FIXTURE)})
        payload = self._doctor(store, github=_FailingGitHub()).execute(check_network=True)
        self.assertFalse(payload["ok"])
        self.assertIn("GitHub App", payload["data"]["next_step"])

    def test_sin_firmador_falla(self) -> None:
        store = self._store({"app_id": "1", "private_key_path": str(FIXTURE)})
        payload = self._doctor(store, signer=None).execute(check_network=False)
        statuses = {c["name"]: c["status"] for c in payload["data"]["checks"]}
        self.assertIn("firma_jwt", statuses)


class WhoAmIUseCaseTest(unittest.TestCase):
    def test_devuelve_login(self) -> None:
        payload = WhoAmIUseCase(_FakeGitHub()).execute("github_pat_DE_EJEMPLO_NO_VALIDO")
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["login"], "ydalgo")

    def test_no_devuelve_el_token(self) -> None:
        payload = WhoAmIUseCase(_FakeGitHub()).execute("github_pat_DE_EJEMPLO_NO_VALIDO")
        self.assertNotIn("github_pat_DE_EJEMPLO_NO_VALIDO", json.dumps(payload))

    def test_error_de_autenticacion(self) -> None:
        with self.assertRaises(AuthError):
            WhoAmIUseCase(_FailingGitHub()).execute("github_pat_DE_EJEMPLO_NO_VALIDO")


class DoctorCliTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = _WorkspaceTempDir()
        self.dir = self._tmp.path

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _streams(self) -> tuple[io.StringIO, io.StringIO]:
        return io.StringIO(), io.StringIO()

    def _deps(self, out: io.StringIO | None = None, err: io.StringIO | None = None) -> dict:
        store = JsonFileConfigStore(str(self.dir))
        deps: dict = {
            "config_store": store,
            "doctor_use_case": DoctorUseCase(
                store, FileKeyProvider(), _FakeSigner(), _Clock(), _FakeGitHub()
            ),
            "whoami_use_case": WhoAmIUseCase(_FakeGitHub()),
            "config_dir": str(self.dir),
        }
        if out is not None:
            deps["stdout"] = out
        if err is not None:
            deps["stderr"] = err
        return deps

    def test_doctor_sin_config_sale_con_codigo_1(self) -> None:
        out, _ = self._streams()
        code = run(["doctor"], deps=self._deps(out=out))
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(out.getvalue())["ok"])

    def test_whoami_con_token(self) -> None:
        out, _ = self._streams()
        code = run(["whoami", "--token", "github_pat_DE_EJEMPLO_NO_VALIDO"], deps=self._deps(out=out))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["data"]["login"], "ydalgo")

    def test_whoami_sin_token_codigo_1(self) -> None:
        _, err = self._streams()
        code = run(["whoami"], deps=self._deps(err=err))
        self.assertEqual(code, 1)
        payload = json.loads(err.getvalue())
        self.assertEqual(payload["error"]["code"], "CONFIG_ERROR")

    def test_whoami_con_github_app_sin_token_personal_y_con_instalaciones(self) -> None:
        class _FakeAppTokenUc:
            def is_app_configured(self) -> bool:
                return True

        class _FakeInstallationsUc:
            def execute(self) -> dict:
                return {
                    "schema": "gtm/v1",
                    "ok": True,
                    "data": {
                        "installations": [
                            {"id": 42, "account": "Ydalgo", "repository_selection": "all"},
                        ]
                    },
                }

        out, _ = self._streams()
        deps = self._deps(out=out)
        (self.dir / "config.json").write_text(
            json.dumps({"app_id": "12345", "private_key_path": "clave.pem"}),
            encoding="utf-8",
        )
        deps["app_token_use_case"] = _FakeAppTokenUc()
        deps["app_installations_use_case"] = _FakeInstallationsUc()
        code = run(["whoami"], deps=deps)
        self.assertEqual(code, 0)
        data = json.loads(out.getvalue())["data"]
        self.assertEqual(data["auth_mode"], "github_app")
        self.assertEqual(data["type"], "GitHubApp")
        self.assertEqual(data["login"], "Ydalgo")
        self.assertEqual(data["app_id"], "12345")
        self.assertEqual(len(data["installations"]), 1)

    def test_whoami_con_github_app_sin_consulta_instalaciones(self) -> None:
        class _FakeAppTokenUc:
            def is_app_configured(self) -> bool:
                return True

        out, _ = self._streams()
        deps = self._deps(out=out)
        (self.dir / "config.json").write_text(
            json.dumps({"app_id": "999", "private_key_path": "clave.pem"}),
            encoding="utf-8",
        )
        deps["app_token_use_case"] = _FakeAppTokenUc()
        code = run(["whoami"], deps=deps)
        self.assertEqual(code, 0)
        data = json.loads(out.getvalue())["data"]
        self.assertEqual(data["auth_mode"], "github_app")
        self.assertTrue(data["configured"])
        self.assertEqual(data["app_id"], "999")
        self.assertIn("gtm doctor --network", data["hint"])

    def test_init_crea_plantilla(self) -> None:
        out, _ = self._streams()
        code = run(["init", "--app-id", "12345"], deps=self._deps(out=out))
        self.assertEqual(code, 0)
        self.assertTrue((self.dir / "config.json").is_file())

    def test_init_no_sobrescribe_sin_force(self) -> None:
        from github_token_manager.errors import EXIT_USAGE_OR_CONFIG

        run(["init"], deps=self._deps(out=io.StringIO(), err=io.StringIO()))
        out, err = self._streams()
        code = run(["init"], deps=self._deps(err=err, out=out))
        self.assertEqual(code, EXIT_USAGE_OR_CONFIG)
        self.assertIn("Usa --force", err.getvalue())

    def test_init_con_force_sobrescribe(self) -> None:
        run(["init", "--app-id", "1"], deps=self._deps(out=io.StringIO()))
        out, _ = self._streams()
        code = run(["init", "--app-id", "2", "--force"], deps=self._deps(out=out))
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()