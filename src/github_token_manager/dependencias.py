# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Registro canonico de dependencias, constantes y overrides de GitHub Token Manager.

Fuente unica de verdad para:
- Version del paquete y cabecera User-Agent.
- URLs oficiales de GitHub y de descarga de herramientas.
- Parametros HTTP y de entorno con overrides mediante variables `GTM_*`.
- Artefactos oficiales de runtime portable y metadatos de herramientas externas.

Este modulo solo usa la biblioteca estandar de Python y puede consultarse
tambien desde scripts de Windows/Ubuntu:
    python -m github_token_manager.dependencias --json
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Identidad y version del proyecto (fuente unica)
# ---------------------------------------------------------------------------
APP_NAME: str = "GitHub Token Manager"
APP_DIR_NAME: str = "github-token-manager"
APP_VERSION: str = "0.3.3"
USER_AGENT: str = f"{APP_DIR_NAME}/{APP_VERSION}"

# ---------------------------------------------------------------------------
# Registro canonico del ecosistema (ECOSISTEMA_V1)
# ---------------------------------------------------------------------------
REPOS_ECOSISTEMA: dict[str, dict[str, str]] = {
    "gt": {
        "bin": "gt",
        "dir_nombre": "Guarda-Tokens",
        "repo_url": os.environ.get("GT_REPO_GT", "https://github.com/Ydalgo/Guarda-Tokens.git"),
        "env_override": "GT_REPO_GT",
        "descripcion": "Ahorro de tokens, auditoria SQLite, cache ETag y jobs no bloqueantes",
    },
    "gtm": {
        "bin": "gtm",
        "dir_nombre": "GitHub-Token-Manager",
        "repo_url": os.environ.get("GT_REPO_GTM", "https://github.com/Ydalgo/GitHub-Token-Manager.git"),
        "env_override": "GT_REPO_GTM",
        "descripcion": "Autenticacion GitHub, tokens temporales, Git/GitHub seguro y broker",
    },
    "norma": {
        "bin": "norma",
        "dir_nombre": "Norma",
        "repo_url": os.environ.get("GT_REPO_NORMA", "https://github.com/Ydalgo/Norma.git"),
        "env_override": "GT_REPO_NORMA",
        "descripcion": "Gobernanza documental, estado, verificacion, auditoria y roadmap",
    },
}


def default_tools_dir() -> Path:
    """Devuelve la carpeta base para instalar pilares faltantes (GT_TOOLS_DIR)."""
    raw = os.environ.get("GT_TOOLS_DIR", "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path.home() / ".local" / "share" / "ydalgo-tools"


def detect_ecosystem_pillars(exclude: str = "gtm") -> dict[str, dict[str, Any]]:
    """Comprueba disponibilidad en PATH de los pilares hermanos del ecosistema."""
    result: dict[str, dict[str, Any]] = {}
    for slug, meta in REPOS_ECOSISTEMA.items():
        if slug == exclude:
            continue
        bin_path: str | None = None
        try:
            bin_path = shutil.which(meta["bin"])
        except OSError:
            bin_path = None
        result[slug] = {
            "bin": meta["bin"],
            "instalada": bool(bin_path),
            "ruta_bin": bin_path,
            "dir_nombre": meta["dir_nombre"],
            "repo_url": os.environ.get(meta["env_override"], meta["repo_url"]),
            "estado": "instalada" if bin_path else "no_instalada",
        }
    return result

# ---------------------------------------------------------------------------
# URLs oficiales (con soporte de overrides por variable de entorno)
# ---------------------------------------------------------------------------
GITHUB_REPO_URL: str = "https://github.com/Ydalgo/GitHub-Token-Manager"
GITHUB_WEB_BASE: str = os.environ.get("GTM_GITHUB_WEB_BASE", "https://github.com").rstrip("/")
GITHUB_API_BASE: str = os.environ.get("GTM_GITHUB_API_BASE", "https://api.github.com").rstrip("/")
GITHUB_API_VERSION: str = "2022-11-28"
GITHUB_APP_NEW_URL: str = f"{GITHUB_WEB_BASE}/settings/apps/new"
GIT_FOR_WINDOWS_RELEASES_API: str = os.environ.get(
    "GTM_GIT_RELEASES_API",
    f"{GITHUB_API_BASE}/repos/git-for-windows/git/releases/latest",
)

# Prefijos permitidos para descargas y consultas HTTP salientes.
ALLOWED_DOWNLOAD_PREFIXES: tuple[str, ...] = (
    "https://",
    "http://127.0.0.1",
    "http://localhost",
)

# ---------------------------------------------------------------------------
# Timeouts y limites operativos por defecto (overrides por entorno)
# ---------------------------------------------------------------------------
def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if raw.isdigit() and int(raw) > 0:
        return int(raw)
    return default


HTTP_TIMEOUT_SECONDS: int = _env_int("GTM_HTTP_TIMEOUT", 15)
OAUTH_TIMEOUT_SECONDS: int = _env_int("GTM_OAUTH_TIMEOUT", 20)
DOWNLOAD_TIMEOUT_SECONDS: int = _env_int("GTM_DOWNLOAD_TIMEOUT", 30)
INSTALLER_TIMEOUT_SECONDS: int = _env_int("GTM_INSTALLER_TIMEOUT", 120)

DEFAULT_APP_MANIFEST_NAME: str = "mi-gtm-personal"
WEB_STATIC_DIR_REL: tuple[str, ...] = ("recursos", "web")


# ---------------------------------------------------------------------------
# Registro canonico de dependencias de runtime, paquetes Python y herramientas
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class RuntimeArtifact:
    """Especificacion verificable por SHA-256 de un runtime portable oficial."""

    id: str
    os_name: str
    arch: str
    version: str
    filename: str
    url: str
    sha256: str
    target_subdir: str


@dataclass(frozen=True)
class PythonPackageDep:
    """Dependencia Python opcional o requerida para funciones especificas."""

    name: str
    required_for: str
    optional: bool = True


@dataclass(frozen=True)
class ExternalToolDep:
    """Herramienta externa soportada y su ubicacion portable recomendada."""

    name: str
    required_for: str
    optional: bool
    portable_candidates: tuple[str, ...]


PYTHON_MIN_VERSION: tuple[int, int] = (3, 10)

PYTHON_PORTABLE_ARTIFACTS: dict[str, RuntimeArtifact] = {
    "windows-amd64": RuntimeArtifact(
        id="python-embed-windows-amd64",
        os_name="windows",
        arch="amd64",
        version="3.12.10",
        filename="python-3.12.10-embed-amd64.zip",
        url="https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip",
        sha256="4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3",
        target_subdir="runtime/python",
    ),
}

PYTHON_PACKAGES: tuple[PythonPackageDep, ...] = (
    PythonPackageDep(
        name="PyJWT[crypto]",
        required_for="Firma RS256 de JWT para autenticacion de GitHub Apps (ADR-0004)",
        optional=True,
    ),
)

EXTERNAL_TOOLS: tuple[ExternalToolDep, ...] = (
    ExternalToolDep(
        name="git",
        required_for="Operaciones de repositorio, exec, ship y respaldos locales",
        optional=False,
        portable_candidates=(
            "binarios/cmd/git.exe",
            "binarios/git/cmd/git.exe",
            "binarios/bin/git",
            "binarios/git/bin/git",
        ),
    ),
    ExternalToolDep(
        name="gh",
        required_for="Operaciones opcionales de GitHub CLI autenticadas con GTM",
        optional=True,
        portable_candidates=("binarios/gh.exe", "binarios/gh"),
    ),
    ExternalToolDep(
        name="rclone",
        required_for="Respaldo remoto en nube mediante rclone",
        optional=True,
        portable_candidates=("binarios/rclone.exe", "binarios/rclone"),
    ),
)


def is_allowed_url(url: str) -> bool:
    """Devuelve True si la URL usa HTTPS o loopback local permitido para pruebas."""
    return url.startswith(ALLOWED_DOWNLOAD_PREFIXES)


def get_runtime_artifact(key: str = "windows-amd64") -> RuntimeArtifact:
    """Obtiene la especificacion canonica de un runtime portable por clave."""
    if key not in PYTHON_PORTABLE_ARTIFACTS:
        raise KeyError(f"Runtime portable no registrado: {key}")
    return PYTHON_PORTABLE_ARTIFACTS[key]


def as_dict() -> dict[str, Any]:
    """Exporta el registro canonico en una estructura serializable a JSON."""
    return {
        "app_name": APP_NAME,
        "app_dir_name": APP_DIR_NAME,
        "app_version": APP_VERSION,
        "user_agent": USER_AGENT,
        "python_min_version": ".".join(str(x) for x in PYTHON_MIN_VERSION),
        "urls": {
            "repo": GITHUB_REPO_URL,
            "github_web_base": GITHUB_WEB_BASE,
            "github_api_base": GITHUB_API_BASE,
            "github_app_new": GITHUB_APP_NEW_URL,
            "git_for_windows_releases_api": GIT_FOR_WINDOWS_RELEASES_API,
        },
        "runtime_artifacts": {k: asdict(v) for k, v in PYTHON_PORTABLE_ARTIFACTS.items()},
        "python_packages": [asdict(p) for p in PYTHON_PACKAGES],
        "external_tools": [asdict(t) for t in EXTERNAL_TOOLS],
        "ecosistema": {
            "tools_dir_default": str(default_tools_dir()),
            "repos": REPOS_ECOSISTEMA,
            "pilares_hermanos": detect_ecosystem_pillars(),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Consulta el registro canonico de dependencias de GTM")
    parser.add_argument("--json", action="store_true", help="Imprime el registro completo en JSON")
    parser.add_argument("--runtime", help="Clave de runtime portable (ej: windows-amd64)")
    args = parser.parse_args(argv)

    if args.runtime:
        print(json.dumps(asdict(get_runtime_artifact(args.runtime)), ensure_ascii=False, indent=2))
        return 0
    print(json.dumps(as_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
