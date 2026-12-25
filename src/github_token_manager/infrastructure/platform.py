# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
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
from github_token_manager.dependencias import APP_DIR_NAME
from github_token_manager.domain.models import SystemInfo

# Nombre del directorio de aplicación para las rutas locales (fuente única).
_APP_DIR = APP_DIR_NAME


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

    def __init__(self, config_dir: str | None = None, data_dir: str | None = None) -> None:
        self._override_config = config_dir
        self._override_data = data_dir

    def get(self) -> SystemInfo:
        default_cfg, default_data = _default_dirnames()
        cfg = self._override_config or os.environ.get("GTM_CONFIG_DIR") or default_cfg
        data = self._override_data or os.environ.get("GTM_DATA_DIR") or default_data
        return SystemInfo(
            os_name=platform.system(),
            arch=platform.machine(),
            machine=platform.node(),
            python_version=platform.python_version(),
            config_dir=str(Path(os.path.expanduser(cfg)).resolve()),
            data_dir=str(Path(os.path.expanduser(data)).resolve()),
        )