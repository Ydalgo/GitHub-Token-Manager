# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas de integración del cliente de GitHub contra un servidor local.

No se contacta con GitHub real: se levanta un servidor HTTP local que
simula las respuestas. El mapeo de errores se comprueba sin exponer el
JWT en los mensajes.
"""

from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from github_token_manager.errors import AuthError, ForbiddenError, NetworkError
from github_token_manager.infrastructure.github_api import UrllibGitHubApiClient

JWT_VALIDO = "aaa.bbb.ccc"


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 (nombre exigido por BaseHTTPRequestHandler)
        auth = self.headers.get("Authorization", "")
        token = auth.removeprefix("Bearer ").strip()
        if not auth.startswith("Bearer ") or token != JWT_VALIDO:
            self._send(401, {"message": "Bad credentials"})
            return
        if self.path.startswith("/app/installations"):
            self._send(200, [{"id": 7, "account": {"login": "acme"}, "app_slug": "demo"}])
        elif self.path.startswith("/app"):
            self._send(200, {"id": 1, "slug": "demo", "name": "Demo App"})
        elif self.path.startswith("/forbidden"):
            self._send(403, {"message": "Resource not accessible"})
        else:
            self._send(404, {"message": "Not Found"})

    def _send(self, code: int, payload: dict | list) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:  # silencia el registro del servidor
        pass


class UrllibGitHubApiClientTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def _client(self, base_url: str | None = None) -> UrllibGitHubApiClient:
        url = base_url or f"http://127.0.0.1:{self.port}"
        return UrllibGitHubApiClient(base_url=url, timeout_seconds=5)

    def test_get_app_con_jwt(self) -> None:
        app = self._client().get_app(JWT_VALIDO)
        self.assertEqual(app["id"], 1)
        self.assertEqual(app["slug"], "demo")

    def test_get_installations_con_jwt(self) -> None:
        data = self._client().get_installations(JWT_VALIDO)
        self.assertEqual(data[0]["account"]["login"], "acme")

    def test_401_se_mapea_a_auth_error_sin_filtrar_jwt(self) -> None:
        with self.assertRaises(AuthError) as ctx:
            self._client().get_app("token-invalido")
        self.assertNotIn("token-invalido", str(ctx.exception))

    def test_403_se_mapea_a_forbidden(self) -> None:
        client = self._client(f"http://127.0.0.1:{self.port}")
        with self.assertRaises(ForbiddenError):
            client._request_json("/forbidden", JWT_VALIDO)

    def test_servidor_inaccesible_se_mapea_a_network_error(self) -> None:
        with self.assertRaises(NetworkError):
            self._client("http://127.0.0.1:1").get_app(JWT_VALIDO)


if __name__ == "__main__":
    unittest.main()