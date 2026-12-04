"""Compatibilidad con Git local: comprobación, instalación y configuración opcional."""

from __future__ import annotations

import subprocess
from pathlib import Path

from github_token_manager.errors import UsageError
from github_token_manager.infrastructure.tools import detect_tool, download_and_install


def check_git_installation(project_root: Path) -> dict:
    """Comprueba si Git está disponible e inspecciona su configuración básica."""
    bin_dir = project_root / "binarios"
    info = detect_tool(
        "git",
        [
            bin_dir / "cmd" / "git.exe",
            bin_dir / "git" / "cmd" / "git.exe",
            bin_dir / "bin" / "git",
            bin_dir / "git" / "bin" / "git",
        ],
    )
    user_name = ""
    user_email = ""
    if info["available"]:
        git_bin = info["path"] or "git"
        try:
            user_name = subprocess.run([git_bin, "config", "user.name"], capture_output=True, text=True, timeout=5).stdout.strip()
            user_email = subprocess.run([git_bin, "config", "user.email"], capture_output=True, text=True, timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return {
        "installed": info["available"],
        "path": info["path"],
        "version": info["version"],
        "configured": bool(user_name and user_email),
        "user_name": user_name or None,
        "user_email": user_email or None,
    }


def configure_git_identity(
    name: str,
    email: str,
    scope: str = "local",
    repo_dir: str | None = None,
) -> dict:
    """Configura opcionalmente `user.name` y `user.email` en Git local o global."""
    if scope not in ("local", "global"):
        raise UsageError("INVALID_ARGUMENT", "El ámbito debe ser 'local' o 'global'")
    clean_name = name.strip()
    clean_email = email.strip()
    if not clean_name or not clean_email:
        raise UsageError("INVALID_ARGUMENT", "Debes indicar nombre y correo para configurar Git")
    flag = "--local" if scope == "local" else "--global"
    cwd = str(Path(repo_dir).resolve()) if (repo_dir and scope == "local") else None
    p1 = subprocess.run(["git", "config", flag, "user.name", clean_name], cwd=cwd, capture_output=True, text=True)
    p2 = subprocess.run(["git", "config", flag, "user.email", clean_email], cwd=cwd, capture_output=True, text=True)
    if p1.returncode != 0 or p2.returncode != 0:
        raise UsageError("CONFIG_ERROR", "No se pudo guardar la configuración de Git en el ámbito indicado")
    return {"configured": True, "scope": scope, "user_name": clean_name, "user_email": clean_email}


def install_git_optional(
    url: str,
    expected_sha256: str,
    project_root: Path,
    filename: str | None = None,
) -> dict:
    """Descarga e instala opcionalmente Git portable en `binarios/` tras validar SHA-256."""
    return download_and_install(
        url=url,
        expected_sha256=expected_sha256,
        project_root=project_root,
        target="binarios",
        filename=filename,
    )
