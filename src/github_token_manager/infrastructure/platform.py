# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Adaptador de información de plataforma.

Implementa el puerto SystemInfoProvider con la biblioteca estándar.
Detecta el sistema operativo, la arquitectura y define los directorios
locales de configuración y datos para Windows y Ubuntu (ADR-0002).
"""

from __future__ import annotations

import json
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
        cfg_base = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
        data_base = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
        return (str(cfg_base / _APP_DIR), str(data_base / _APP_DIR))
    if sys.platform.startswith("linux"):
        config = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
        data = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share")))
        return (str(config / _APP_DIR), str(data / _APP_DIR))
    # Otros sistemas: directorio del usuario.
    home = Path.home()
    return (str(home / f".{_APP_DIR}"), str(home / f".{_APP_DIR}"))


def user_config_path(config_dir: str | Path | None = None) -> Path:
    """Devuelve la ruta de ``config.json`` en el directorio de configuración de usuario."""
    if config_dir is not None:
        return Path(os.path.expanduser(str(config_dir))).resolve() / "config.json"
    info = PlatformSystemInfoProvider().get()
    return Path(info.config_dir) / "config.json"


def load_user_config(config_dir: str | Path | None = None) -> dict:
    """Lee ``config.json`` de usuario; devuelve ``{}`` si no existe o no es legible."""
    try:
        path = user_config_path(config_dir)
        if not path.is_file():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_user_config(updates: dict, config_dir: str | Path | None = None) -> Path:
    """Fusiona ``updates`` en ``config.json`` preservando claves existentes (ej. app_id)."""
    path = user_config_path(config_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    current = load_user_config(config_dir)
    current.update(updates)
    path.write_text(json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def resolve_project_root(config_dir: str | Path | None = None, fallback_file: str | Path | None = None) -> Path:
    """Resuelve la carpeta del repositorio origen de GTM.

    Prioridad:
    1. ``GTM_PROJECT_ROOT`` si apunta a un directorio existente.
    2. ``config.json["project_root"]`` en ``GTM_CONFIG_DIR`` / directorio de usuario.
    3. Puntero heredado ``repo_root.txt`` (migración transparente).
    4. Fallback relativo (``parents[2]``) si contiene ``pyproject.toml``.
    """
    env_root = os.environ.get("GTM_PROJECT_ROOT", "").strip()
    if env_root:
        cand = Path(os.path.expanduser(env_root))
        if cand.is_dir():
            return cand.resolve()

    cfg = load_user_config(config_dir)
    saved_json = str(cfg.get("project_root") or "").strip()
    if saved_json:
        cand = Path(os.path.expanduser(saved_json))
        if cand.is_dir() and (cand / "pyproject.toml").is_file():
            return cand.resolve()

    try:
        base_cfg = user_config_path(config_dir).parent
        legacy_ptr = base_cfg / "repo_root.txt"
        if legacy_ptr.is_file():
            saved = legacy_ptr.read_text(encoding="utf-8").strip()
            if saved:
                cand = Path(os.path.expanduser(saved))
                if cand.is_dir() and (cand / "pyproject.toml").is_file():
                    return cand.resolve()
    except OSError:
        pass

    anchor = Path(fallback_file).resolve() if fallback_file else Path(__file__).resolve()
    for parent in anchor.parents:
        if (parent / "pyproject.toml").is_file() and (parent / "src" / "github_token_manager").is_dir():
            return parent
    return Path(__file__).resolve().parents[3]


class PlatformSystemInfoProvider(SystemInfoProvider):
    """Detecta la información del sistema y del intérprete."""

    def __init__(self, config_dir: str | None = None, data_dir: str | None = None) -> None:
        self._override_config = config_dir
        self._override_data = data_dir

    def get(self) -> SystemInfo:
        default_cfg, default_data = _default_dirnames()
        cfg = self._override_config or os.environ.get("GTM_CONFIG_DIR") or default_cfg
        data = (
            self._override_data
            or os.environ.get("GTM_USER_DATA_DIR")
            or os.environ.get("GTM_DATA_DIR")
            or default_data
        )
        return SystemInfo(
            os_name=platform.system(),
            arch=platform.machine(),
            machine=platform.node(),
            python_version=platform.python_version(),
            config_dir=str(Path(os.path.expanduser(cfg)).resolve()),
            data_dir=str(Path(os.path.expanduser(data)).resolve()),
        )