"""Detección de herramientas externas y verificación criptográfica SHA-256."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path

from github_token_manager.errors import UsageError


def detect_tool(name: str, extra_paths: list[Path] | None = None) -> dict:
    """Comprueba si un ejecutable está disponible y obtiene su versión."""
    found = shutil.which(name)
    if not found and extra_paths:
        for candidate in extra_paths:
            if candidate.is_file():
                found = str(candidate)
                break
    if not found:
        return {"name": name, "available": False, "path": None, "version": None}
    version = None
    try:
        proc = subprocess.run([found, "--version"], capture_output=True, text=True, timeout=5)
        if proc.returncode == 0:
            first_line = (proc.stdout or proc.stderr or "").strip().splitlines()
            if first_line:
                version = first_line[0].strip()
    except (OSError, subprocess.SubprocessError):
        version = None
    return {"name": name, "available": True, "path": found, "version": version}


def compute_sha256(file_path: Path) -> str:
    """Calcula el resumen SHA-256 hexadecimal en minúsculas de un archivo."""
    if not file_path.is_file():
        raise UsageError("CONFIG_ERROR", f"No existe el archivo a verificar: {file_path}")
    digest = hashlib.sha256()
    with file_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest().lower()


def verify_sha256(file_path: str | Path, expected_sha256: str) -> dict:
    """Verifica que el SHA-256 del archivo coincide con el esperado."""
    expected = expected_sha256.strip().lower()
    if len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
        raise UsageError("INVALID_ARGUMENT", "El resumen SHA-256 esperado debe tener 64 caracteres hexadecimales")
    path = Path(file_path)
    actual = compute_sha256(path)
    if actual != expected:
        raise UsageError(
            "CONFIG_ERROR",
            f"Integridad fallida para {path.name}: SHA-256 no coincide",
        )
    return {"file": str(path), "sha256": actual, "verified": True}
