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


_DCO_RE = re.compile(r"\b(developer certificate of origin|signed-off-by|dco)\b", re.IGNORECASE)
_CLA_RE = re.compile(r"\b(contributor license agreement|cla-assistant|cla)\b", re.IGNORECASE)
_CLA_NEGATED_RE = re.compile(
    r"\b("
    r"sin\s+(un\s+|ning[uú]n\s+)?(cla|contributor license agreement)"
    r"|no\s+(se\s+)?(exige|requiere|pide|necesita|usa|aplica|hay)\s+(un\s+|ning[uú]n\s+)?(cla|contributor license agreement)"
    r"|no\s+(cla|contributor license agreement)"
    r"|ni\s+(cla|contributor license agreement)"
    r"|en\s+lugar\s+de\s+(un\s+)?(cla|contributor license agreement)"
    r"|without\s+(a\s+)?(cla|contributor license agreement)"
    r"|do(?:es)?\s+not\s+require\s+(a\s+)?(cla|contributor license agreement)"
    r"|don't\s+require\s+(a\s+)?(cla|contributor license agreement)"
    r"|not\s+(a\s+)?(cla|contributor license agreement)"
    r"|instead\s+of\s+(a\s+)?(cla|contributor license agreement)"
    r")\b",
    re.IGNORECASE,
)


def _run_git(
    args: list[str],
    cwd: str | None = None,
    git_bin: str = "git",
    timeout: int = 10,
) -> subprocess.CompletedProcess[str]:
    """Ejecuta Git en entorno no interactivo e independiente del idioma del sistema."""
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.setdefault("LC_ALL", "C")
    return subprocess.run(
        [git_bin, *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _read_git_config_map(cwd: str | None = None, git_bin: str = "git") -> dict[str, str]:
    """Lee `git config --list` en un solo subproceso."""
    try:
        proc = _run_git(["config", "--list"], cwd=cwd, git_bin=git_bin, timeout=5)
        if proc.returncode != 0:
            return {}
        cfg: dict[str, str] = {}
        for line in proc.stdout.splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                cfg[key.strip().lower()] = value.strip()
        return cfg
    except (OSError, subprocess.SubprocessError):
        return {}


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
    signoff_enabled = False
    if info["available"]:
        git_bin = info["path"] or "git"
        cfg = _read_git_config_map(git_bin=git_bin)
        user_name = cfg.get("user.name", "")
        user_email = cfg.get("user.email", "")
        signoff_enabled = cfg.get("format.signoff", "").lower() == "true"
    return {
        "installed": info["available"],
        "path": info["path"],
        "version": info["version"],
        "configured": bool(user_name and user_email),
        "user_name": user_name or None,
        "user_email": user_email or None,
        "signoff_enabled": signoff_enabled,
    }


def configure_git_identity(
    name: str,
    email: str,
    scope: str = "local",
    repo_dir: str | None = None,
    signoff: bool | None = None,
    git_bin: str = "git",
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
    try:
        p1 = _run_git(["config", flag, "user.name", clean_name], cwd=cwd, git_bin=git_bin, timeout=10)
        p2 = _run_git(["config", flag, "user.email", clean_email], cwd=cwd, git_bin=git_bin, timeout=10)
    except (OSError, subprocess.SubprocessError) as exc:
        raise UsageError("CONFIG_ERROR", f"No se pudo ejecutar Git ({type(exc).__name__})")
    if p1.returncode != 0 or p2.returncode != 0:
        raise UsageError("CONFIG_ERROR", "No se pudo guardar la configuración de Git en el ámbito indicado")
    if signoff is True:
        _run_git(["config", flag, "format.signoff", "true"], cwd=cwd, git_bin=git_bin, timeout=10)
    elif signoff is False:
        _run_git(["config", flag, "--unset", "format.signoff"], cwd=cwd, git_bin=git_bin, timeout=10)
    return {
        "configured": True,
        "scope": scope,
        "user_name": clean_name,
        "user_email": clean_email,
        "signoff": signoff,
    }


def check_contribution_policy(repo_dir: str | None = None, git_bin: str = "git") -> dict:
    """Detecta requisitos de DCO (`Signed-off-by`) o CLA en un repositorio."""
    root = Path(repo_dir or os.getcwd()).resolve()
    dco_detected = (root / ".github" / "dco.yml").is_file()
    dco_source: str | None = ".github/dco.yml" if dco_detected else None
    cla_detected = (root / ".github" / "cla.yml").is_file() or (root / ".cla").is_file()
    cla_source: str | None = (
        ".github/cla.yml"
        if (root / ".github" / "cla.yml").is_file()
        else (".cla" if (root / ".cla").is_file() else None)
    )

    for rel in ("CONTRIBUTING.md", ".github/CONTRIBUTING.md", ".github/PULL_REQUEST_TEMPLATE.md"):
        candidate = root / rel
        if candidate.is_file():
            try:
                text = candidate.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for lineno, line in enumerate(text.splitlines(), start=1):
                if not dco_detected and _DCO_RE.search(line):
                    dco_detected = True
                    dco_source = f"{rel}:{lineno}"
                if not cla_detected and _CLA_RE.search(line) and not _CLA_NEGATED_RE.search(line):
                    cla_detected = True
                    cla_source = f"{rel}:{lineno}"

    signoff_enabled = False
    identity_configured = False
    try:
        log_proc = _run_git(["log", "-n", "5", "--format=%B"], cwd=str(root), git_bin=git_bin, timeout=5)
        if log_proc.returncode == 0 and "signed-off-by:" in log_proc.stdout.lower():
            dco_detected = True
            dco_source = dco_source or "git-log"
        cfg = _read_git_config_map(cwd=str(root), git_bin=git_bin)
        signoff_enabled = cfg.get("format.signoff", "").lower() == "true"
        identity_configured = bool(cfg.get("user.name") and cfg.get("user.email"))
    except (OSError, subprocess.SubprocessError):
        pass

    actions: list[str] = []
    if dco_detected:
        actions.append("Usar 'git commit -s' (Signed-off-by) en los commits")
    if cla_detected:
        loc = f" ({cla_source})" if cla_source else ""
        actions.append(f"El usuario humano debe revisar y firmar el CLA personalmente{loc}")
    if not actions:
        actions.append("Sin requisitos de DCO/CLA detectados")

    return {
        "path": str(root),
        "dco_detected": dco_detected,
        "dco_source": dco_source,
        "cla_detected": cla_detected,
        "cla_source": cla_source,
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
                with exe_path.open("wb") as fh:
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        fh.write(chunk)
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


def get_git_summary(repo_dir: str | None = None, remote: str = "origin", git_bin: str = "git") -> dict:
    """Devuelve un resumen compacto en una sola llamada para ahorrar tokens en agentes."""
    from github_token_manager.domain.github_command import find_forbidden_git_status_files

    cwd = str(Path(repo_dir).resolve()) if repo_dir else os.getcwd()
    branch = get_git_current_branch(repo_dir=cwd, git_bin=git_bin)
    remote_url = get_git_remote_url(repo_dir=cwd, remote=remote, git_bin=git_bin)
    dirty = 0
    staged = 0
    ahead = 0
    behind = 0
    staged_files: list[str] = []
    modified_files: list[str] = []
    untracked_files: list[str] = []
    porcelain = ""
    try:
        st_proc = _run_git(["status", "--porcelain=v1"], cwd=cwd, git_bin=git_bin, timeout=10)
        if st_proc.returncode == 0:
            porcelain = st_proc.stdout
            for line in porcelain.splitlines():
                if len(line) < 4:
                    continue
                code = line[:2]
                path_part = line[3:].strip()
                if " -> " in path_part:
                    path_part = path_part.split(" -> ", 1)[1].strip()
                path_part = path_part.strip('"').replace("\\", "/")
                if code == "??":
                    dirty += 1
                    untracked_files.append(path_part)
                    continue
                if code[0] != " ":
                    staged += 1
                    staged_files.append(path_part)
                if code[1] != " ":
                    dirty += 1
                    modified_files.append(path_part)
        ab_proc = _run_git(["rev-list", "--left-right", "--count", "HEAD...@{u}"], cwd=cwd, git_bin=git_bin, timeout=5)
        if ab_proc.returncode == 0:
            parts = ab_proc.stdout.strip().split()
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                ahead = int(parts[0])
                behind = int(parts[1])
    except (OSError, subprocess.SubprocessError):
        pass
    forbidden_files = find_forbidden_git_status_files(porcelain, staged_only=False) if porcelain else []
    max_items = 50
    files_truncated = (
        len(staged_files) > max_items
        or len(modified_files) > max_items
        or len(untracked_files) > max_items
        or len(forbidden_files) > max_items
    )
    contrib = check_contribution_policy(repo_dir=cwd, git_bin=git_bin)
    return {
        "branch": branch,
        "remote": remote_url,
        "dirty_count": dirty,
        "staged_count": staged,
        "ahead": ahead,
        "behind": behind,
        "dco": contrib["dco_detected"],
        "cla": contrib["cla_detected"],
        "staged": staged_files[:max_items],
        "modified": modified_files[:max_items],
        "untracked": untracked_files[:max_items],
        "forbidden": forbidden_files[:max_items],
        "files_truncated": files_truncated,
    }
