"""Puertos de la capa de aplicación (ADR-0003, sección 4.3).

Cada puerto es una interfaz abstracta. La infraestructura los
implementa y `__main__` los inyecta en los casos de uso.
"""

from __future__ import annotations

import abc
from datetime import datetime

from github_token_manager.domain.models import SystemInfo


class SystemInfoProvider(abc.ABC):
    """Provee la información de base del sistema y del intérprete."""

    @abc.abstractmethod
    def get(self) -> SystemInfo:
        """Devuelve la información de base del sistema."""


class Clock(abc.ABC):
    """Provee la hora actual para firmar y calcular vigencias."""

    @abc.abstractmethod
    def now(self) -> datetime:
        """Devuelve la hora actual en UTC."""


class ConfigStore(abc.ABC):
    """Lee la configuración ordinaria, sin secretos."""

    @abc.abstractmethod
    def load(self, path: str | None = None) -> dict:
        """Devuelve la configuración validada."""


class KeyProvider(abc.ABC):
    """Carga la clave privada sin registrarla ni copiarla."""

    @abc.abstractmethod
    def load(self, path: str) -> bytes:
        """Devuelve el contenido PEM de la clave privada."""


class TokenSigner(abc.ABC):
    """Firma el JWT de la aplicación GitHub."""

    @abc.abstractmethod
    def sign_app_jwt(self, app_id: str, private_key_pem: bytes, now: datetime) -> str:
        """Devuelve el JWT firmado con RS256."""


class GitHubApiClient(abc.ABC):
    """Comunica con la API oficial de GitHub."""

    @abc.abstractmethod
    def get_app(self, jwt: str) -> dict:
        """Devuelve los datos de la aplicación autenticada."""

    @abc.abstractmethod
    def get_installations(self, jwt: str) -> dict:
        """Devuelve las instalaciones accesibles de la aplicación."""

    @abc.abstractmethod
    def get_user(self, token: str) -> dict:
        """Devuelve la cuenta asociada a un token personal (`GET /user`)."""

    @abc.abstractmethod
    def create_installation_token(
        self,
        jwt: str,
        installation_id: int,
        repositories: list[str] | None = None,
        permissions: dict[str, str] | None = None,
    ) -> dict:
        """Solicita un token temporal de instalación (`POST /app/installations/{id}/access_tokens`)."""

    @abc.abstractmethod
    def revoke_installation_token(self, token: str) -> None:
        """Revoca un token temporal de instalación (`DELETE /installation/token`)."""


class OAuthDeviceFlow(abc.ABC):
    """OAuth device flow de GitHub (ADR-0005)."""

    @abc.abstractmethod
    def request_device_code(self, client_id: str, scope: str = "") -> dict:
        """Solicita el código de dispositivo y devuelve sus datos."""

    @abc.abstractmethod
    def poll_access_token(self, client_id: str, device_code: str) -> dict:
        """Consulta el token de acceso; puede lanzar un error de pendiente."""


class SessionStore(abc.ABC):
    """Almacena y recupera el token de sesión del usuario de forma segura."""

    @abc.abstractmethod
    def save(self, token: str) -> None:
        """Guarda el token de sesión."""

    @abc.abstractmethod
    def load(self) -> str | None:
        """Devuelve el token guardado o None si no hay sesión."""

    @abc.abstractmethod
    def clear(self) -> None:
        """Elimina la sesión guardada."""


class InstallationTokenCache(abc.ABC):
    """Caché segura de tokens temporales de instalación (F2)."""

    @abc.abstractmethod
    def save_entry(self, entry: dict) -> None:
        """Guarda la entrada de token de instalación con su caducidad."""

    @abc.abstractmethod
    def load_entry(self) -> dict | None:
        """Devuelve la entrada guardada o None si no existe."""

    @abc.abstractmethod
    def clear(self) -> None:
        """Elimina la entrada en caché."""