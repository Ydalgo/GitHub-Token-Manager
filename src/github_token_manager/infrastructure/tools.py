# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Detección de herramientas externas y verificación criptográfica SHA-256."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import tarfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from github_token_manager.dependencias import DOWNLOAD_TIMEOUT_SECONDS, USER_AGENT, is_allowed_url
from github_token_manager.errors import NetworkError, UsageError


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


def _safe_extract_zip(archive_path: Path, dest_dir: Path) -> None:
    dest_resolved = dest_dir.resolve()
    with zipfile.ZipFile(archive_path, "r") as zf:
        for member in zf.infolist():
            target = (dest_resolved / member.filename).resolve()
            if not str(target).startswith(str(dest_resolved)):
                raise UsageError("CONFIG_ERROR", "Archivo comprimido rechazado por ruta insegura (ZipSlip)")
        zf.extractall(dest_resolved)


def _safe_extract_tar(archive_path: Path, dest_dir: Path) -> None:
    dest_resolved = dest_dir.resolve()
    with tarfile.open(archive_path, "r:*") as tf:
        for member in tf.getmembers():
            target = (dest_resolved / member.name).resolve()
            if not str(target).startswith(str(dest_resolved)):
                raise UsageError("CONFIG_ERROR", "Archivo comprimido rechazado por ruta insegura (TarSlip)")
        tf.extractall(dest_resolved)


def download_and_install(
    url: str,
    expected_sha256: str,
    project_root: Path,
    target: str = "binarios",
    filename: str | None = None,
) -> dict:
    """Descarga un artefacto, verifica su SHA-256 y lo instala en `binarios/` o `runtime/`."""
    if target not in ("binarios", "runtime"):
        raise UsageError("INVALID_ARGUMENT", "El destino debe ser 'binarios' o 'runtime'")
    if not is_allowed_url(url):
        raise UsageError("INVALID_ARGUMENT", "Solo se permiten descargas HTTPS (o localhost en pruebas)")

    downloads_dir = project_root / "datos" / "descargas"
    downloads_dir.mkdir(parents=True, exist_ok=True)
    name = filename or Path(url.split("?", 1)[0]).name or "artefacto.bin"
    staged = downloads_dir / name

    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT_SECONDS) as response:
            staged.write_bytes(response.read())
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        staged.unlink(missing_ok=True)
        raise NetworkError(f"No se pudo descargar el artefacto ({type(exc).__name__})")

    try:
        verified = verify_sha256(staged, expected_sha256)
    except Exception:
        staged.unlink(missing_ok=True)
        raise

    dest_dir = project_root / "binarios" if target == "binarios" else project_root / "runtime" / "python"
    dest_dir.mkdir(parents=True, exist_ok=True)

    lower = name.lower()
    if lower.endswith(".zip"):
        _safe_extract_zip(staged, dest_dir)
    elif lower.endswith((".tar.gz", ".tgz")):
        _safe_extract_tar(staged, dest_dir)
    else:
        shutil.copy2(staged, dest_dir / name)

    return {
        "installed_to": str(dest_dir),
        "artifact": name,
        "sha256": verified["sha256"],
        "verified": True,
    }
