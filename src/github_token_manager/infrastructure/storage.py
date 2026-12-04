"""Configuración ordinaria y carga de la clave privada.

La configuración se guarda en JSON y no contiene secretos (ADR-0003,
sección 4.6). La clave privada se lee desde la ruta indicada en la
configuración; su contenido nunca se registra ni se incluye en los
mensajes de error.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from github_token_manager.application.ports import ConfigStore, KeyProvider
from github_token_manager.errors import UsageError


class JsonFileConfigStore(ConfigStore):
    """Lee y valida `config.json` (o `config_<perfil>.json`) desde el directorio de configuración."""

    DEFAULT_FILENAME = "config.json"

    def __init__(self, config_dir: str, profile: str = "default") -> None:
        self._config_dir = Path(config_dir)
        self._filename = self.DEFAULT_FILENAME if not profile or profile == "default" else f"config_{profile}.json"

    def load(self, path: str | None = None) -> dict:
        """Carga la configuración y valida los campos obligatorios."""
        file_path = Path(os.path.expanduser(path)) if path else self._config_dir / self._filename
        if not file_path.is_file():
            raise UsageError("CONFIG_ERROR", f"No existe el archivo de configuración: {file_path}")
        try:
            data = json.loads(file_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise UsageError("CONFIG_ERROR", f"Configuración ilegible en {file_path} ({type(exc).__name__})")
        if not isinstance(data, dict):
            raise UsageError("CONFIG_ERROR", "La configuración debe ser un objeto JSON")

        app_id = data.get("app_id")
        key_path = data.get("private_key_path")
        if not isinstance(app_id, str) or not app_id.strip().isdigit():
            raise UsageError(
                "CONFIG_ERROR",
                "El campo 'app_id' debe ser el identificador numérico de la GitHub App",
            )
        if not isinstance(key_path, str) or not key_path.strip():
            raise UsageError(
                "CONFIG_ERROR",
                "El campo 'private_key_path' debe indicar la ruta de la clave privada PEM",
            )
        result = {"app_id": app_id.strip(), "private_key_path": key_path.strip()}
        oauth_client_id = data.get("oauth_client_id")
        if isinstance(oauth_client_id, str) and oauth_client_id.strip():
            result["oauth_client_id"] = oauth_client_id.strip()
        return result


class FileKeyProvider(KeyProvider):
    """Carga la clave privada desde un archivo PEM."""

    def load(self, path: str) -> bytes:
        """Lee el PEM y valida que parezca una clave privada."""
        key_path = Path(os.path.expanduser(path))
        if not key_path.is_file():
            raise UsageError("CONFIG_ERROR", f"No se encuentra la clave privada en: {key_path}")
        try:
            data = key_path.read_bytes()
        except OSError as exc:
            raise UsageError("CONFIG_ERROR", f"No se pudo leer la clave privada ({type(exc).__name__})")
        if b"-----BEGIN" not in data or b"PRIVATE KEY" not in data:
            raise UsageError("CONFIG_ERROR", "El archivo indicado no contiene una clave privada en formato PEM")
        return data