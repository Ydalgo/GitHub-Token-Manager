"""Adaptador de información de plataforma.

Implementa el puerto SystemInfoProvider con la biblioteca estándar.
Detecta el sistema operativo, la arquitectura y define los directorios
locales de configuración y datos para Windows y Ubuntu (ADR-0002).
"""

from __future__ import annotations

import os
import platform
import sys
from pathlib import Path

from github_token_manager.application.ports import SystemInfoProvider
from github_token_manager.domain.models import SystemInfo

# Nombre del directorio de aplicación para las rutas locales.
_APP_DIR = "github-token-manager"


def _default_dirnames() -> tuple[str, str]:
    """Devuelve (config_dir, data_dir) según el sistema operativo."""
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
        return (str(base / _APP_DIR), str(base / _APP_DIR))
    if sys.platform.startswith("linux"):
        config = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
        data = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share")))
        return (str(config / _APP_DIR), str(data / _APP_DIR))
    # Otros sistemas: directorio del usuario.
    home = Path.home()
    return (str(home / f".{_APP_DIR}"), str(home / f".{_APP_DIR}"))


class PlatformSystemInfoProvider(SystemInfoProvider):
    """Detecta la información del sistema y del intérprete."""

    def get(self) -> SystemInfo:
        config_dir, data_dir = _default_dirnames()
        return SystemInfo(
            os_name=platform.system(),
            arch=platform.machine(),
            machine=platform.node(),
            python_version=platform.python_version(),
            config_dir=config_dir,
            data_dir=data_dir,
        )