# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Empaquetador portable de GitHub Token Manager para GitHub Releases.

Genera un archivo `.zip` limpio en `compilaciones/` junto con su resumen
SHA-256 (`.sha256`), excluyendo `datos/`, `.git/`, caches y secretos.
"""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

_INCLUDE_DIRS = ("src", "herramientas", "recursos", "runtime", "binarios")
_INCLUDE_FILES = (
    "lanzador.cmd",
    "README.md",
    "NOTICE",
    "DCO",
    "LICENSING.md",
    "LICENSE-EUPL-1.2.txt",
    "LICENSE-AGPL-3.0.txt",
    "LICENSE",
    "pyproject.toml",
    "AGENTS.md",
)
_EXCLUDE_PARTS = {"__pycache__", ".git", ".venv", "venv", "datos", "compilaciones", "tmp_tests", "tmp_pip"}


def build_release_zip(project_root: Path, version: str = "0.1.0") -> tuple[Path, str]:
    """Crea el paquete portable y devuelve (ruta_zip, sha256_hex)."""
    out_dir = project_root / "compilaciones"
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"github-token-manager-v{version}.zip"

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_file in _INCLUDE_FILES:
            src_file = project_root / rel_file
            if src_file.is_file():
                zf.write(src_file, arcname=rel_file)

        for rel_dir in _INCLUDE_DIRS:
            base_dir = project_root / rel_dir
            if not base_dir.is_dir():
                continue
            for item in base_dir.rglob("*"):
                if not item.is_file():
                    continue
                if any(part in _EXCLUDE_PARTS for part in item.relative_to(project_root).parts):
                    continue
                if item.suffix in (".pyc", ".pyo", ".log", ".db", ".sqlite3"):
                    continue
                zf.write(item, arcname=item.relative_to(project_root).as_posix())

    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest().lower()
    (out_dir / f"{zip_path.name}.sha256").write_text(f"{digest}  {zip_path.name}\n", encoding="utf-8")
    return zip_path, digest


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    archive, sha = build_release_zip(root)
    print(f"Paquete generado: {archive}")
    print(f"SHA-256: {sha}")
