# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Autoactualizador y diagnóstico de versión de GitHub Token Manager."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from github_token_manager import __version__
from github_token_manager.infrastructure.agent_integrator import (
    detect_agent_targets,
    install_agent_integration,
)


def _git_output(args: list[str], cwd: Path, git_bin: str = "git") -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            [git_bin, *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=30,
        )
        return int(proc.returncode), proc.stdout.strip(), proc.stderr.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)


def get_version_info(project_root: Path, git_bin: str = "git") -> dict:
    """Devuelve la versión del paquete, commit local y versión formateada."""
    commit: str | None = None
    if (project_root / ".git").exists():
        rc, out, _ = _git_output(["rev-parse", "--short", "HEAD"], project_root, git_bin=git_bin)
        if rc == 0 and out:
            commit = out
    display = f"{__version__}+{commit}" if commit else __version__
    return {
        "version": __version__,
        "git_commit": commit,
        "display_version": display,
        "project_root": str(project_root),
    }


def ensure_windows_path_shim(project_root: Path) -> dict:
    """Crea/actualiza `%USERPROFILE%\\.local\\bin\\gtm.cmd` y lo registra en PATH de usuario."""
    if os.name != "nt":
        return {"supported": False, "updated": False}
    launcher = project_root / "lanzador.cmd"
    if not launcher.is_file():
        return {"supported": True, "updated": False, "reason": "Falta lanzador.cmd"}
    home = Path.home()
    bin_dir = home / ".local" / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    shim_path = bin_dir / "gtm.cmd"
    shim_content = f'@echo off\r\ncall "{launcher}" %*\r\nexit /b %ERRORLEVEL%\r\n'
    changed = True
    if shim_path.is_file():
        try:
            changed = shim_path.read_text(encoding="ascii", errors="ignore") != shim_content
        except OSError:
            changed = True
    if changed:
        shim_path.write_text(shim_content, encoding="ascii")

    path_registered = False
    try:
        import winreg  # type: ignore

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
            try:
                cur_path, reg_type = winreg.QueryValueEx(key, "Path")
            except FileNotFoundError:
                cur_path, reg_type = "", winreg.REG_EXPAND_SZ
            segments = [s for s in str(cur_path).split(";") if s.strip()]
            if str(bin_dir) not in segments:
                segments.append(str(bin_dir))
                winreg.SetValueEx(key, "Path", 0, reg_type, ";".join(segments))
                path_registered = True
    except OSError:
        pass

    return {
        "supported": True,
        "updated": changed or path_registered,
        "shim_path": str(shim_path),
        "path_registered": path_registered,
    }


def run_self_update(
    project_root: Path,
    check_only: bool = False,
    pull: bool = True,
    update_path: bool = True,
    update_integrations: bool = True,
    home: Path | None = None,
    git_bin: str = "git",
) -> dict:
    """Comprueba o ejecuta la actualización de código, PATH y extensiones de agentes."""
    before = get_version_info(project_root, git_bin=git_bin)
    git_info: dict = {"skipped": not pull}

    if pull and (project_root / ".git").exists():
        if check_only:
            rc_fetch, _, err_fetch = _git_output(["fetch", "--quiet"], project_root, git_bin=git_bin)
            rc_cnt, out_cnt, _ = _git_output(["rev-list", "--count", "HEAD..@{u}"], project_root, git_bin=git_bin)
            behind = int(out_cnt) if (rc_cnt == 0 and out_cnt.isdigit()) else None
            git_info = {
                "checked": True,
                "fetch_ok": rc_fetch == 0,
                "behind_commits": behind,
                "update_available": bool(behind and behind > 0),
                "error": err_fetch or None,
            }
        else:
            rc_pull, out_pull, err_pull = _git_output(["pull", "--ff-only"], project_root, git_bin=git_bin)
            git_info = {
                "pulled": rc_pull == 0,
                "output": out_pull or err_pull,
                "error": err_pull if rc_pull != 0 else None,
            }
    elif pull:
        git_info = {"skipped": True, "reason": "No es un repositorio Git"}

    after = get_version_info(project_root, git_bin=git_bin)
    path_info = {"skipped": True}
    if not check_only and update_path and os.name == "nt":
        path_info = ensure_windows_path_shim(project_root)

    targets = detect_agent_targets(home=home)
    installed_targets = [t for t in targets if t.get("installed")]
    integrations_out: list[dict] = []

    if check_only:
        integrations_out = installed_targets
    elif update_integrations:
        for item in installed_targets:
            res = install_agent_integration(item["agent"], project_root, home=home)
            integrations_out.append(res)

    outdated = [t["agent"] for t in installed_targets if not t.get("up_to_date")]
    return {
        "check_only": check_only,
        "previous_version": before["display_version"],
        "current_version": after["display_version"],
        "version": after["version"],
        "git_commit": after["git_commit"],
        "commit_changed": before["git_commit"] != after["git_commit"],
        "git_pull": git_info,
        "path_shim": path_info,
        "integrations": integrations_out,
        "outdated_integrations_before": outdated,
    }
