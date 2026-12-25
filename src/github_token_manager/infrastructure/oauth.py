# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Cliente OAuth device flow de GitHub (ADR-0005).

Implementa los dos pasos del device flow de GitHub usando `urllib`:
solicitar el código de dispositivo y consultar el token de acceso.
Ningún valor secreto se registra ni se devuelve salvo el token cuando se
obtiene.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from github_token_manager.application.ports import OAuthDeviceFlow
from github_token_manager.dependencias import GITHUB_WEB_BASE, OAUTH_TIMEOUT_SECONDS, USER_AGENT
from github_token_manager.errors import AuthError, InternalError, NetworkError


class GitHubOAuthDeviceFlow(OAuthDeviceFlow):
    """Cliente de device flow contra los endpoints de login de GitHub."""

    def __init__(self, base_url: str = GITHUB_WEB_BASE, timeout_seconds: int = OAUTH_TIMEOUT_SECONDS) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds

    def request_device_code(self, client_id: str, scope: str = "") -> dict:
        data = urllib.parse.urlencode({"client_id": client_id, "scope": scope}).encode("utf-8")
        return self._post_form("/login/device/code", data)

    def poll_access_token(self, client_id: str, device_code: str) -> dict:
        data = urllib.parse.urlencode({
            "client_id": client_id,
            "device_code": device_code,
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
        }).encode("utf-8")
        return self._post_form("/login/oauth/access_token", data)

    def _post_form(self, path: str, data: bytes) -> dict:
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        request = urllib.request.Request(self._base_url + path, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                raise AuthError("Autenticación de dispositivo no autorizada (401)")
            raise InternalError(f"Error del login de GitHub (HTTP {exc.code})")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise NetworkError(f"No se pudo contactar con el login de GitHub ({type(exc).__name__})")
        try:
            return json.loads(body)
        except ValueError as exc:
            raise InternalError(f"Respuesta inesperada del login de GitHub ({type(exc).__name__})")