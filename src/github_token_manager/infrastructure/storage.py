# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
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
from github_token_manager.infrastructure.pem_store import unseal_pem_bytes, unseal_pem_level2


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
        if isinstance(data.get("auto_revoke_after_exec"), bool):
            result["auto_revoke_after_exec"] = data["auto_revoke_after_exec"]
        if isinstance(data.get("app_slug"), str) and data["app_slug"].strip():
            result["app_slug"] = data["app_slug"].strip()
        if isinstance(data.get("pem_security_level"), int):
            result["pem_security_level"] = data["pem_security_level"]
        return result


class FileKeyProvider(KeyProvider):
    """Carga la clave privada desde un archivo PEM clásico, sellado (.pem.dat) o Nivel 2 (.pem.l2)."""

    def __init__(self, unlock_store=None) -> None:
        self._unlock_store = unlock_store

    def load(self, path: str) -> bytes:
        """Lee y descifra en memoria el PEM si está sellado."""
        if path == "BROKER_MANAGED":
            return b"BROKER_MANAGED"
        key_path = Path(os.path.expanduser(path))
        if not key_path.is_file():
            raise UsageError("CONFIG_ERROR", f"No se encuentra la clave privada en: {key_path}")
        if key_path.name.endswith(".pem.l2"):
            passphrase = self._unlock_store.load_passphrase() if self._unlock_store is not None else None
            if not passphrase:
                raise UsageError(
                    "CONFIG_ERROR",
                    "Clave Nivel 2 bloqueada o jornada caducada. Desbloquea con: gtm app unlock --passphrase ...",
                )
            return unseal_pem_level2(key_path, passphrase)
        try:
            data = key_path.read_bytes()
        except OSError as exc:
            raise UsageError("CONFIG_ERROR", f"No se pudo leer la clave privada ({type(exc).__name__})")
        return unseal_pem_bytes(data)