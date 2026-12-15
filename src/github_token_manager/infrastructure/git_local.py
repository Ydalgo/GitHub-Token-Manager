# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Compatibilidad con Git local: comprobación, instalación y configuración opcional."""

from __future__ import annotations

import os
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
    signoff: bool | None = None,
) -> dict:
    """Configura opcionalmente `user.name`, `user.email` y `format.signoff` en Git."""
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
    if signoff is True:
        subprocess.run(["git", "config", flag, "format.signoff", "true"], cwd=cwd, capture_output=True, text=True)
    elif signoff is False:
        subprocess.run(["git", "config", flag, "--unset", "format.signoff"], cwd=cwd, capture_output=True, text=True)
    return {
        "configured": True,
        "scope": scope,
        "user_name": clean_name,
        "user_email": clean_email,
        "signoff": signoff,
    }


def check_contribution_policy(repo_dir: str | None = None) -> dict:
    """Detecta requisitos de DCO (`Signed-off-by`) o CLA en un repositorio."""
    root = Path(repo_dir or os.getcwd()).resolve()
    dco_detected = (root / ".github" / "dco.yml").is_file()
    cla_detected = (root / ".github" / "cla.yml").is_file() or (root / ".cla").is_file()

    for rel in ("CONTRIBUTING.md", ".github/CONTRIBUTING.md", ".github/PULL_REQUEST_TEMPLATE.md"):
        candidate = root / rel
        if candidate.is_file():
            try:
                text = candidate.read_text(encoding="utf-8", errors="ignore").lower()
            except OSError:
                continue
            if "developer certificate of origin" in text or "signed-off-by" in text or " dco" in text:
                dco_detected = True
            if "contributor license agreement" in text or "cla-assistant" in text or "cla " in text:
                cla_detected = True

    signoff_enabled = False
    identity_configured = False
    try:
        log_proc = subprocess.run(
            ["git", "log", "-n", "5", "--format=%B"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=5,
        )
        if log_proc.returncode == 0 and "signed-off-by:" in log_proc.stdout.lower():
            dco_detected = True
        so_proc = subprocess.run(
            ["git", "config", "format.signoff"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=5,
        )
        signoff_enabled = so_proc.stdout.strip().lower() == "true"
        un = subprocess.run(["git", "config", "user.name"], cwd=str(root), capture_output=True, text=True, timeout=5)
        ue = subprocess.run(["git", "config", "user.email"], cwd=str(root), capture_output=True, text=True, timeout=5)
        identity_configured = bool(un.stdout.strip() and ue.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        pass

    actions: list[str] = []
    if dco_detected:
        actions.append("Usar 'git commit -s' (Signed-off-by) en los commits")
    if cla_detected:
        actions.append("El usuario humano debe revisar y firmar el CLA personalmente")
    if not actions:
        actions.append("Sin requisitos de DCO/CLA detectados")

    return {
        "path": str(root),
        "dco_detected": dco_detected,
        "cla_detected": cla_detected,
        "signoff_enabled": signoff_enabled,
        "identity_configured": identity_configured,
        "requires_human_cla_signature": cla_detected,
        "recommendation": "; ".join(actions),
    }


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


def get_git_remote_url(repo_dir: str | None = None, remote: str = "origin", git_bin: str = "git") -> str | None:
    """Obtiene la URL del remoto indicado (`origin` por defecto) sin exponer errores si no es repo Git."""
    cwd = str(Path(repo_dir).resolve()) if repo_dir else os.getcwd()
    try:
        proc = subprocess.run(
            [git_bin, "remote", "get-url", remote],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    url = proc.stdout.strip()
    return url or None


def get_git_status_porcelain(repo_dir: str | None = None, git_bin: str = "git") -> str:
    """Ejecuta `git status --porcelain` en el repositorio indicado."""
    cwd = str(Path(repo_dir).resolve()) if repo_dir else os.getcwd()
    try:
        proc = subprocess.run(
            [git_bin, "status", "--porcelain"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise UsageError("CONFIG_ERROR", f"No se pudo consultar git status ({type(exc).__name__})")
    if proc.returncode != 0:
        raise UsageError("CONFIG_ERROR", "El directorio actual no es un repositorio Git válido")
    return proc.stdout


def get_git_current_branch(repo_dir: str | None = None, git_bin: str = "git") -> str | None:
    """Devuelve el nombre de la rama actual o None si está en HEAD desacoplado."""
    cwd = str(Path(repo_dir).resolve()) if repo_dir else os.getcwd()
    try:
        proc = subprocess.run(
            [git_bin, "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    branch = proc.stdout.strip()
    return None if not branch or branch == "HEAD" else branch
