# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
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


class BackupManager(abc.ABC):
    """Gestiona las copias locales append-only y la recuperación (ADR-0007)."""

    @abc.abstractmethod
    def get_config(self) -> dict:
        """Devuelve la configuración actual de copias y retención."""

    @abc.abstractmethod
    def configure(
        self,
        short_enabled: bool | None = None,
        long_enabled: bool | None = None,
        short_ttl_days: int | None = None,
        long_ttl_days: int | None = None,
        max_size_mb: int | None = None,
    ) -> dict:
        """Actualiza la configuración de copias y devuelve el estado con avisos."""

    @abc.abstractmethod
    def ensure_backup_before_destructive(
        self,
        repo_dir: str,
        reason: str,
        env: dict[str, str] | None = None,
        require_remote: bool = False,
    ) -> dict:
        """Sincroniza e inmutabiliza una instantánea antes de una operación destructiva."""

    @abc.abstractmethod
    def status(self, repo_dir: str | None = None) -> dict:
        """Devuelve estado y avisos activos del sistema de respaldo."""

    @abc.abstractmethod
    def stats(self, repo_dir: str | None = None) -> dict:
        """Devuelve métricas detalladas de instantáneas y espacio para la IA."""

    @abc.abstractmethod
    def list_snapshots(self, repo_dir: str | None = None, tier: str | None = None) -> dict:
        """Lista las instantáneas disponibles en copia corta y larga."""

    @abc.abstractmethod
    def inspect_snapshot(self, snapshot_id: str, repo_dir: str | None = None) -> dict:
        """Inspecciona ramas, tags y metadatos de una instantánea concreta."""

    @abc.abstractmethod
    def diff_snapshot(self, snapshot_id: str, path: str | None = None, repo_dir: str | None = None) -> dict:
        """Compara una instantánea frente al estado actual del repositorio."""

    @abc.abstractmethod
    def restore_snapshot(
        self,
        snapshot_id: str,
        target_dir: str | None = None,
        path: str | None = None,
        branch: str | None = None,
        push_to: str | None = None,
        repo_dir: str | None = None,
        env: dict[str, str] | None = None,
    ) -> dict:
        """Restaura parcial o totalmente desde una instantánea sin borrarla."""

    @abc.abstractmethod
    def install_hooks(self, repo_dir: str | None = None, force: bool = False) -> dict:
        """Instala hooks locales ligeros (.git/hooks/pre-push) en el repositorio."""

    @abc.abstractmethod
    def uninstall_hooks(self, repo_dir: str | None = None) -> dict:
        """Elimina los hooks locales gestionados por GTM."""


class CloudBackupProvider(abc.ABC):
    """Puerto futuro para replicación cifrada en almacenamiento en la nube (ADR-0008 / IDEA-002)."""

    @abc.abstractmethod
    def provider_name(self) -> str:
        """Identificador del proveedor (ej. s3, gdrive, onedrive)."""

    @abc.abstractmethod
    def upload_encrypted_bundle(self, encrypted_path: str, remote_key: str) -> dict:
        """Sube un paquete ya cifrado en cliente sin exponer claves ni contenido en claro."""

    @abc.abstractmethod
    def list_remote_bundles(self, prefix: str) -> list[dict]:
        """Lista paquetes cifrados disponibles en el destino remoto."""

    @abc.abstractmethod
    def download_encrypted_bundle(self, remote_key: str, dest_path: str) -> dict:
        """Descarga un paquete cifrado para su descifrado y verificación local."""
