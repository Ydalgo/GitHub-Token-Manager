# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas de los casos de uso de la aplicación con puertos falsos."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone

from github_token_manager.application.use_cases import (
    AppVerifyUseCase,
    ListInstallationsUseCase,
)
from github_token_manager.errors import AuthError


CONFIG = {"app_id": "12345", "private_key_path": "/ruta/clave.pem"}
NOW = datetime(2026, 12, 3, 12, 0, 0, tzinfo=timezone.utc)


class _FakeConfigStore:
    def load(self, path=None):
        return dict(CONFIG)


class _FakeKeyProvider:
    def __init__(self) -> None:
        self.loaded_from: list[str] = []

    def load(self, path: str) -> bytes:
        self.loaded_from.append(path)
        return b"-----BEGIN PRIVATE KEY-----\nCONTENIDO-DE-PRUEBA\n-----END PRIVATE KEY-----\n"


class _FakeSigner:
    def __init__(self) -> None:
        self.calls: list[tuple[str, bytes, datetime]] = []

    def sign_app_jwt(self, app_id: str, private_key_pem: bytes, now) -> str:
        self.calls.append((app_id, private_key_pem, now))
        return "jwt-de-prueba"


class _FixedClock:
    def now(self) -> datetime:
        return NOW


class _FakeGitHub:
    def __init__(self) -> None:
        self.jwt_received: str | None = None

    def get_app(self, jwt: str) -> dict:
        self.jwt_received = jwt
        return {"id": 1, "slug": "demo", "name": "Demo App"}

    def get_installations(self, jwt: str) -> dict:
        self.jwt_received = jwt
        return [{"id": 10, "account": {"login": "acme"}, "app_slug": "demo"}]


class _FailingGitHub:
    def get_app(self, jwt: str) -> dict:
        raise AuthError("Credenciales de aplicación rechazadas por GitHub (401)")

    def get_installations(self, jwt: str) -> dict:
        raise AuthError("Credenciales de aplicación rechazadas por GitHub (401)")


class AppVerifyUseCaseTest(unittest.TestCase):
    def _use_case(self, github):
        return AppVerifyUseCase(_FakeConfigStore(), _FakeKeyProvider(), _FakeSigner(), _FixedClock(), github)

    def test_payload_y_llamadas(self) -> None:
        signer, github = _FakeSigner(), _FakeGitHub()
        use_case = AppVerifyUseCase(_FakeConfigStore(), _FakeKeyProvider(), signer, _FixedClock(), github)
        payload = use_case.execute(dict(CONFIG))
        self.assertEqual(payload["schema"], "gtm/v1")
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["app"]["slug"], "demo")
        self.assertEqual(signer.calls[0][0], "12345")
        self.assertEqual(signer.calls[0][2], NOW)
        self.assertEqual(github.jwt_received, "jwt-de-prueba")

    def test_payload_no_contiene_jwt_ni_clave(self) -> None:
        payload = self._use_case(_FakeGitHub()).execute(dict(CONFIG))
        text = json.dumps(payload)
        self.assertNotIn("jwt-de-prueba", text)
        self.assertNotIn("CONTENIDO-DE-PRUEBA", text)

    def test_error_de_autenticacion_se_propaga(self) -> None:
        with self.assertRaises(AuthError):
            self._use_case(_FailingGitHub()).execute(dict(CONFIG))


class ListInstallationsUseCaseTest(unittest.TestCase):
    def test_payload_de_instalaciones(self) -> None:
        use_case = ListInstallationsUseCase(
            _FakeConfigStore(), _FakeKeyProvider(), _FakeSigner(), _FixedClock(), _FakeGitHub()
        )
        payload = use_case.execute(dict(CONFIG))
        self.assertEqual(payload["data"]["total"], 1)
        self.assertEqual(payload["data"]["installations"][0]["account"], "acme")

    def test_payload_no_contiene_jwt(self) -> None:
        use_case = ListInstallationsUseCase(
            _FakeConfigStore(), _FakeKeyProvider(), _FakeSigner(), _FixedClock(), _FakeGitHub()
        )
        self.assertNotIn("jwt-de-prueba", json.dumps(use_case.execute(dict(CONFIG))))


if __name__ == "__main__":
    unittest.main()