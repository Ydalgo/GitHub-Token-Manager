# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Cliente de la API oficial de GitHub.

Implementa el puerto `GitHubApiClient` con `urllib`. Los errores se
mapean a los códigos del ADR-0003 sin incluir nunca el valor del JWT
ni las cabeceras de autorización en los mensajes.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from github_token_manager.application.ports import GitHubApiClient
from github_token_manager.dependencias import (
    GITHUB_API_BASE,
    GITHUB_API_VERSION,
    HTTP_TIMEOUT_SECONDS,
    USER_AGENT,
)
from github_token_manager.errors import (
    AuthError,
    ForbiddenError,
    InternalError,
    NetworkError,
)


class UrllibGitHubApiClient(GitHubApiClient):
    """Cliente REST mínimo para las operaciones de GitHub Apps."""

    def __init__(self, base_url: str = GITHUB_API_BASE, timeout_seconds: int = HTTP_TIMEOUT_SECONDS) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds

    def get_app(self, jwt: str) -> dict:
        """Devuelve los datos de la aplicación autenticada (`GET /app`)."""
        return self._request_json("/app", jwt)

    def get_installations(self, jwt: str) -> dict:
        """Devuelve las instalaciones accesibles (`GET /app/installations`)."""
        return self._request_json("/app/installations?per_page=100", jwt)

    def get_user(self, token: str) -> dict:
        """Devuelve la cuenta del token personal (`GET /user`).

        Se usa solo para diagnosticar conectividad y autenticación. El
        token nunca se registra ni se devuelve.
        """
        if token.startswith("github_pat_") or token.startswith("gh"):
            # Los tokens personales se envían como Bearer, igual que el JWT.
            return self._request_json("/user", token)
        raise AuthError("El valor proporcionado no tiene forma de token personal de GitHub")

    def create_installation_token(
        self,
        jwt: str,
        installation_id: int,
        repositories: list[str] | None = None,
        permissions: dict[str, str] | None = None,
    ) -> dict:
        """Solicita un token temporal de instalación acotado a repos/permisos."""
        body: dict = {}
        if repositories:
            body["repositories"] = list(repositories)
        if permissions:
            body["permissions"] = dict(permissions)
        return self._request_json(
            f"/app/installations/{int(installation_id)}/access_tokens",
            jwt,
            method="POST",
            payload=body if body else None,
        )

    def revoke_installation_token(self, token: str) -> None:
        """Revoca un token temporal de instalación (`DELETE /installation/token`)."""
        self._request_json("/installation/token", token, method="DELETE")

    def _request_json(
        self,
        path: str,
        jwt: str,
        method: str = "GET",
        payload: dict | None = None,
    ) -> dict:
        headers = {
            "Authorization": f"Bearer {jwt}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": GITHUB_API_VERSION,
            "User-Agent": USER_AGENT,
        }
        data: bytes | None = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            self._base_url + path,
            data=data,
            method=method,
            headers=headers,
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                raw_body = response.read().decode("utf-8")
                return json.loads(raw_body) if raw_body.strip() else {}
        except urllib.error.HTTPError as exc:
            # Los mensajes solo describen la situación; nunca incluyen el
            # token ni el cuerpo de la respuesta.
            if exc.code == 401:
                raise AuthError("Credenciales de aplicación rechazadas por GitHub (401)")
            if exc.code == 403:
                raise ForbiddenError("Permiso insuficiente o límite de peticiones alcanzado (403)")
            if 500 <= exc.code <= 599:
                raise NetworkError(f"Error del servidor de GitHub (HTTP {exc.code})")
            raise InternalError(f"Respuesta inesperada de la API de GitHub (HTTP {exc.code})")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise NetworkError(f"No se pudo contactar con la API de GitHub ({type(exc).__name__})")