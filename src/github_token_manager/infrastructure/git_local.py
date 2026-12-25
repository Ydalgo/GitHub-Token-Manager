# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Compatibilidad con Git local: comprobación, instalación y configuración opcional."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

from github_token_manager.dependencias import (
    GIT_FOR_WINDOWS_RELEASES_API,
    HTTP_TIMEOUT_SECONDS,
    INSTALLER_TIMEOUT_SECONDS,
    USER_AGENT,
    is_allowed_url,
)
from github_token_manager.errors import NetworkError, UsageError
from github_token_manager.infrastructure.tools import detect_tool, download_and_install, verify_sha256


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


def _extract_sha256_from_release_body(body: str, asset_name: str) -> str | None:
    """Extrae el SHA-256 de 64 hex del cuerpo oficial de la release de git-for-windows."""
    escaped = re.escape(asset_name)
    patterns = (
        rf"{escaped}\s*\|\s*([0-9a-fA-F]{{64}})",
        rf"([0-9a-fA-F]{{64}})\s+\*?\s*{escaped}",
        rf"{escaped}.*?([0-9a-fA-F]{{64}})",
    )
    for pattern in patterns:
        match = re.search(pattern, body)
        if match:
            return match.group(1).lower()
    return None


def fetch_latest_git_windows_release(
    api_url: str = GIT_FOR_WINDOWS_RELEASES_API,
    timeout: int = HTTP_TIMEOUT_SECONDS,
) -> dict:
    """Consulta de forma segura la ultima release oficial de Git for Windows y sus SHA-256."""
    if not is_allowed_url(api_url):
        raise UsageError("INVALID_ARGUMENT", "Solo se permiten consultas HTTPS oficiales")
    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise NetworkError(f"No se pudo consultar la ultima version de Git ({type(exc).__name__})") from exc

    body = str(data.get("body") or "")
    assets = data.get("assets") or []
    installer: dict | None = None
    portable: dict | None = None

    for asset in assets:
        name = str(asset.get("name") or "")
        url = str(asset.get("browser_download_url") or "")
        if not is_allowed_url(url):
            continue
        if re.fullmatch(r"Git-[^/]+-64-bit\.exe", name):
            sha = _extract_sha256_from_release_body(body, name)
            if sha:
                installer = {"name": name, "url": url, "sha256": sha}
        elif re.fullmatch(r"MinGit-[^/]+-64-bit\.zip", name):
            sha = _extract_sha256_from_release_body(body, name)
            if sha:
                portable = {"name": name, "url": url, "sha256": sha}

    if not installer and not portable:
        raise UsageError(
            "CONFIG_ERROR",
            "La release oficial de Git no incluye instalador verificable por SHA-256",
        )
    return {
        "version": str(data.get("tag_name") or "latest"),
        "installer": installer,
        "portable": portable,
    }


def auto_install_git_windows(
    project_root: Path,
    api_url: str = GIT_FOR_WINDOWS_RELEASES_API,
    runner=subprocess.run,
) -> dict:
    """Descarga, verifica SHA-256 e instala silenciosamente la ultima version oficial de Git."""
    release = fetch_latest_git_windows_release(api_url=api_url)
    installer = release.get("installer")
    portable = release.get("portable")

    if installer:
        downloads_dir = project_root / "datos" / "descargas"
        temp_dir = downloads_dir / "tmp"
        downloads_dir.mkdir(parents=True, exist_ok=True)
        temp_dir.mkdir(parents=True, exist_ok=True)
        exe_path = downloads_dir / installer["name"]
        try:
            req = urllib.request.Request(
                installer["url"],
                headers={"User-Agent": USER_AGENT},
            )
            with urllib.request.urlopen(req, timeout=INSTALLER_TIMEOUT_SECONDS) as resp:
                exe_path.write_bytes(resp.read())
            verify_sha256(exe_path, installer["sha256"])
            run_env = os.environ.copy()
            run_env["TEMP"] = str(temp_dir)
            run_env["TMP"] = str(temp_dir)
            proc = runner(
                [
                    str(exe_path),
                    "/VERYSILENT",
                    "/SUPPRESSMSGBOXES",
                    "/NORESTART",
                    "/NOCANCEL",
                    "/SP-",
                    "/CURRENTUSER",
                ],
                capture_output=True,
                text=True,
                timeout=180,
                env=run_env,
            )
            if proc.returncode == 0:
                return {
                    "installed": True,
                    "mode": "system-silent",
                    "version": release["version"],
                    "artifact": installer["name"],
                    "sha256": installer["sha256"],
                    "verified": True,
                }
        except (OSError, subprocess.SubprocessError, urllib.error.URLError, TimeoutError):
            pass
        finally:
            exe_path.unlink(missing_ok=True)
            shutil.rmtree(temp_dir, ignore_errors=True)

    if portable:
        res = download_and_install(
            url=portable["url"],
            expected_sha256=portable["sha256"],
            project_root=project_root,
            target="binarios",
            filename=portable["name"],
        )
        return {
            "installed": True,
            "mode": "portable-binarios",
            "version": release["version"],
            **res,
        }

    raise UsageError("CONFIG_ERROR", "No se pudo completar la instalacion silenciosa de Git")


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
