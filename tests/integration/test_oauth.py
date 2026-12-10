# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas de integración del cliente OAuth device flow contra servidor local.

Simula el comportamiento real de GitHub: los endpoints de login devuelven
JSON solo cuando la cabecera ``Accept`` incluye ``application/json``; en caso
contrario responden con ``application/x-www-form-urlencoded``.
"""

from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from github_token_manager.errors import InternalError
from github_token_manager.infrastructure.oauth import GitHubOAuthDeviceFlow


class _OAuthHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802 (nombre exigido por BaseHTTPRequestHandler)
        length = int(self.headers.get("Content-Length", "0"))
        _ = self.rfile.read(length)
        accept = self.headers.get("Accept", "")

        if "application/json" not in accept:
            body = b"device_code=dc-1&user_code=ABCD-1234"
            self.send_response(200)
            self.send_header("Content-Type", "application/x-www-form-urlencoded")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/login/device/code":
            self._send_json(200, {
                "device_code": "dc-1",
                "user_code": "ABCD-1234",
                "verification_uri": "https://github.com/login/device",
                "expires_in": 900,
                "interval": 5,
            })
        elif self.path == "/login/oauth/access_token":
            self._send_json(200, {
                "access_token": "tok-123",
                "token_type": "bearer",
                "scope": "",
            })
        elif self.path == "/login/bad-json":
            body = b"no-es-json"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self._send_json(404, {"error": "not_found"})

    def _send_json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:
        pass


class GitHubOAuthDeviceFlowIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _OAuthHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def _client(self) -> GitHubOAuthDeviceFlow:
        return GitHubOAuthDeviceFlow(base_url=f"http://127.0.0.1:{self.port}", timeout_seconds=5)

    def test_request_device_code_envia_accept_json(self) -> None:
        data = self._client().request_device_code("client-123")
        self.assertEqual(data["device_code"], "dc-1")
        self.assertEqual(data["user_code"], "ABCD-1234")

    def test_poll_access_token_envia_accept_json(self) -> None:
        data = self._client().poll_access_token("client-123", "dc-1")
        self.assertEqual(data["access_token"], "tok-123")

    def test_respuesta_no_json_lanza_internal_error(self) -> None:
        with self.assertRaises(InternalError):
            self._client()._post_form("/login/bad-json", b"x=1")


if __name__ == "__main__":
    unittest.main()
