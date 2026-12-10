# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas del device flow de login (ADR-0005)."""

from __future__ import annotations

import unittest

from github_token_manager.application.use_cases import LoginUseCase
from github_token_manager.errors import AuthError


class _Flow:
    """Simula los endpoints del device flow de GitHub."""

    def __init__(self, polls_before_token=1) -> None:
        self.polls_before_token = polls_before_token
        self.polls = 0
        self.device_code = None

    def request_device_code(self, client_id: str, scope: str = "") -> dict:
        return {
            "device_code": "dc-1",
            "user_code": "ABCD-1234",
            "verification_uri": "https://github.com/login/device",
            "expires_in": 900,
            "interval": 1,
        }

    def poll_access_token(self, client_id: str, device_code: str) -> dict:
        self.polls += 1
        if self.device_code is not None:
            self.device_code = device_code
        if self.polls <= self.polls_before_token:
            raise AuthError("authorization_pending")
        return {"access_token": "token-de-prueba", "token_type": "bearer", "scope": "repo"}


class _SlowLoop:
    """Reemplaza el bucle real por iteraciones fijas."""

    def __init__(self, flow) -> None:
        self.flow = flow

    def sleep(self, _seconds):  # noqa: ANN001 (time.sleep stub)
        pass


def _use_case(flow=None, loop=None):
    flow = flow or _Flow()
    loop = loop or _SlowLoop(flow)
    login = LoginUseCase(flow, notify=lambda m: None, sleep=loop.sleep)
    return login, flow


class LoginUseCaseTest(unittest.TestCase):
    def test_obtiene_token_tras_espera(self) -> None:
        login, flow = _use_case(_Flow(polls_before_token=1))
        token = login.execute("client-x", scope="repo")
        self.assertEqual(token, "token-de-prueba")
        self.assertEqual(flow.polls, 2)

    def test_obtiene_token_sin_espera(self) -> None:
        login, flow = _use_case(_Flow(polls_before_token=0))
        token = login.execute("client-x")
        self.assertEqual(token, "token-de-prueba")
        self.assertEqual(flow.polls, 1)

    def test_error_definitivo_se_propaga(self) -> None:
        class _Denied(FlowBase):
            def poll_access_token(self, client_id, device_code) -> dict:  # type: ignore[override]
                return {"error": "access_denied", "error_description": "El usuario rechazo"}

        from github_token_manager.application.use_cases import LoginUseCase as _U

        login = _U(_Denied(), notify=lambda m: None, sleep=lambda s: None)
        with self.assertRaises(AuthError):
            login.execute("client-x")

    def test_no_devuelve_el_token_en_notificaciones(self) -> None:
        messages: list[str] = []

        class _OkNow(_Flow):
            def poll_access_token(self, client_id, device_code) -> dict:  # type: ignore[override]
                return {"access_token": "secret-token"}

        login = LoginUseCase(_OkNow(), notify=messages.append, sleep=lambda s: None)
        login.execute("client-x")
        text = " ".join(messages)
        self.assertNotIn("secret-token", text)

    def test_abre_el_navegador_con_verification_uri(self) -> None:
        opened: list[str] = []

        class _OkNow(_Flow):
            def poll_access_token(self, client_id, device_code) -> dict:  # type: ignore[override]
                return {"access_token": "tok"}

        login = LoginUseCase(_OkNow(), notify=lambda m: None, sleep=lambda s: None, open_browser=opened.append)
        token = login.execute("client-x")
        self.assertEqual(token, "tok")
        self.assertEqual(opened, ["https://github.com/login/device"])

    def test_fallo_al_abrir_navegador_no_interrumpe_el_flujo(self) -> None:
        class _OkNow(_Flow):
            def poll_access_token(self, client_id, device_code) -> dict:  # type: ignore[override]
                return {"access_token": "tok"}

        def _fail(_url: str) -> None:
            raise OSError("sin navegador")

        login = LoginUseCase(_OkNow(), notify=lambda m: None, sleep=lambda s: None, open_browser=_fail)
        self.assertEqual(login.execute("client-x"), "tok")

    def test_guarda_token_en_session_store(self) -> None:
        saved: list[str] = []

        class _Store:
            def save(self, token: str) -> None:
                saved.append(token)

            def load(self) -> str | None:
                return None

            def clear(self) -> None:
                pass

        class _OkNow(_Flow):
            def poll_access_token(self, client_id, device_code) -> dict:  # type: ignore[override]
                return {"access_token": "tok-guardado"}

        login = LoginUseCase(_OkNow(), notify=lambda m: None, sleep=lambda s: None, session_store=_Store())
        self.assertEqual(login.execute("client-x"), "tok-guardado")
        self.assertEqual(saved, ["tok-guardado"])


# Helper para el test de error sin duplicar la clase.
class FlowBase:
    def request_device_code(self, client_id: str, scope: str = "") -> dict:
        return {
            "device_code": "dc-1",
            "user_code": "ABCD-1234",
            "verification_uri": "https://github.com/login/device",
            "expires_in": 900,
            "interval": 1,
        }


if __name__ == "__main__":
    unittest.main()