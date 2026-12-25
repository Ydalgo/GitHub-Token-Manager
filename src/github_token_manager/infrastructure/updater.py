# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Autoactualizador y diagnóstico de versión de GitHub Token Manager."""

from __future__ import annotations

import json
import os
import platform as _platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from github_token_manager.dependencias import default_tools_dir, detect_ecosystem_pillars
from github_token_manager.infrastructure.agent_integrator import (
    SUPPORTED_AGENTS,
    detect_agent_targets,
    install_agent_integration,
    read_version_from_disk,
    uninstall_agent_integration,
)
from github_token_manager.infrastructure.gt_bridge import submit_job_to_gt
from github_token_manager.infrastructure.platform import (
    PlatformSystemInfoProvider,
    load_user_config,
    save_user_config,
    user_config_path,
)

SUBPROCESS_RESYNC_ENV = "GTM_UPDATE_RESYNC_CHILD"
DEFAULT_AUTO_UPDATE_TTL_S = 86400


def save_repo_root_pointer(project_root: Path, config_dir: Path | None = None) -> Path | None:
    """Guarda la ruta del repositorio origen en ``config.json["project_root"]``."""
    if not (project_root / "pyproject.toml").is_file():
        return None
    try:
        return save_user_config({"project_root": str(project_root.resolve())}, config_dir=config_dir)
    except OSError:
        return None


def _reinstall_global_package(project_root: Path, runner=None) -> dict:
    """Reinstala github-token-manager no-editable en site-packages (sin -e)."""
    run_fn = runner if runner is not None else subprocess.run
    if not (project_root / "pyproject.toml").is_file():
        return {"skipped": True, "reason": "sin_pyproject"}
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "install",
        str(project_root),
        "--no-build-isolation",
        "--no-deps",
    ]
    try:
        proc = run_fn(cmd, capture_output=True, text=True, timeout=180)
        return {
            "reinstalled": proc.returncode == 0,
            "command": cmd,
            "error": (proc.stderr or proc.stdout or "").strip()[:300] if proc.returncode != 0 else None,
        }
    except (OSError, subprocess.SubprocessError) as exc:
        return {"reinstalled": False, "command": cmd, "error": str(exc)}


def get_installation_info(project_root: Path, config_dir: Path | None = None) -> dict:
    """Describe el modo de instalación (global_no_editable vs editable_o_fuente)."""
    import github_token_manager

    pkg_file = Path(github_token_manager.__file__).resolve()
    pkg_str = str(pkg_file).lower().replace("\\", "/")
    is_site_packages = "site-packages" in pkg_str or "dist-packages" in pkg_str
    return {
        "modo": "global_no_editable" if is_site_packages else "editable_o_fuente",
        "paquete_ruta": str(pkg_file),
        "project_root": str(project_root),
        "project_root_valido": (project_root / "pyproject.toml").is_file(),
        "config_usuario": str(user_config_path(config_dir)),
    }


def auto_update_if_due(
    project_root: Path,
    config_dir: Path | None = None,
    git_bin: str = "git",
    ttl_s: int | None = None,
    home: Path | None = None,
    runner=subprocess.run,
) -> dict:
    """Comprueba actualizaciones remotas como máximo 1 vez cada TTL segundos (por defecto 24 h).

    Sella ``ultimo_auto_update`` antes de ir a la red y falla en silencio en entornos offline/sandbox.
    """
    if os.environ.get("GTM_NO_AUTO_UPDATE", "").strip().lower() in ("1", "true", "yes", "on"):
        return {"estado": "desactivado", "checked": False}
    if ttl_s is None:
        raw_ttl = os.environ.get("GTM_AUTO_UPDATE_TTL_S", "").strip()
        try:
            ttl_s = int(raw_ttl) if raw_ttl else DEFAULT_AUTO_UPDATE_TTL_S
        except ValueError:
            ttl_s = DEFAULT_AUTO_UPDATE_TTL_S

    cfg = load_user_config(config_dir)
    last_raw = cfg.get("ultimo_auto_update")
    now = datetime.now(timezone.utc)
    if isinstance(last_raw, str) and last_raw.strip():
        try:
            last_dt = datetime.fromisoformat(last_raw.replace("Z", "+00:00"))
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            elapsed = (now - last_dt).total_seconds()
            if elapsed < ttl_s:
                return {"estado": "omitido_ttl", "checked": False, "elapsed_s": int(elapsed)}
        except ValueError:
            pass

    # Sellar timestamp ANTES de ir a la red para evitar reintentos en offline/sandbox.
    try:
        save_user_config({"ultimo_auto_update": now.isoformat()}, config_dir=config_dir)
    except OSError:
        return {"estado": "entorno_restringido", "checked": False}

    if not (project_root / ".git").exists():
        return {"estado": "sin_git", "checked": False}

    try:
        fetch = runner([git_bin, "fetch", "--quiet"], cwd=str(project_root), capture_output=True, text=True, timeout=20)
        if fetch.returncode != 0:
            return {"estado": "error_red", "checked": True}
        rev = runner(
            [git_bin, "rev-list", "--count", "HEAD..@{u}"],
            cwd=str(project_root),
            capture_output=True,
            text=True,
            timeout=15,
        )
        behind = int(rev.stdout.strip()) if (rev.returncode == 0 and rev.stdout.strip().isdigit()) else 0
        if behind <= 0:
            return {"estado": "al_dia", "checked": True, "behind_commits": 0}
        pull = runner([git_bin, "pull", "--ff-only"], cwd=str(project_root), capture_output=True, text=True, timeout=30)
        if pull.returncode != 0:
            return {"estado": "error_pull", "checked": True, "behind_commits": behind}
        reinstall = _reinstall_global_package(project_root, runner=runner)
        targets = detect_agent_targets(home=home, project_root=project_root)
        for item in targets:
            if item.get("detected"):
                try:
                    install_agent_integration(item["agent"], project_root, home=home)
                except OSError:
                    pass
        return {
            "estado": "actualizado",
            "checked": True,
            "behind_commits": behind,
            "global_install": reinstall,
        }
    except (OSError, subprocess.SubprocessError, PermissionError):
        return {"estado": "error_silencioso", "checked": True}


def run_lifecycle_setup(
    project_root: Path,
    config_dir: Path | None = None,
    install_package: bool = True,
    update_integrations: bool = True,
    home: Path | None = None,
    runner=subprocess.run,
) -> dict:
    """Ejecuta el alta unificada de GTM: puntero, wheel global no-editable e integraciones."""
    resolved_root = project_root.resolve()
    pointer = save_repo_root_pointer(resolved_root, config_dir=config_dir)
    install_info: dict = {"skipped": not install_package}
    if install_package:
        install_info = _reinstall_global_package(resolved_root, runner=runner)

    integrations_out: list[dict] = []
    if update_integrations:
        targets = detect_agent_targets(home=home, project_root=resolved_root)
        for item in targets:
            if item.get("detected"):
                integrations_out.append(install_agent_integration(item["agent"], resolved_root, home=home))

    return {
        "project_root": str(resolved_root),
        "config_path": str(pointer) if pointer else None,
        "global_install": install_info,
        "integrations": integrations_out,
    }


def run_uninstall(
    config_dir: Path | None = None,
    data_dir: Path | None = None,
    dry_run: bool = False,
    purge: bool = False,
    keep_package: bool = False,
    home: Path | None = None,
    runner=subprocess.run,
) -> dict:
    """Desinstala integraciones, config.json y paquete pip global. Preserva datos salvo ``purge``."""
    info = PlatformSystemInfoProvider(
        config_dir=str(config_dir) if config_dir is not None else None,
        data_dir=str(data_dir) if data_dir is not None else None,
    ).get()
    cfg_dir_path = Path(info.config_dir)
    data_dir_path = Path(info.data_dir)

    removed_integrations: list[dict] = []
    targets = detect_agent_targets(home=home)
    for item in targets:
        if not item.get("installed"):
            continue
        if dry_run:
            removed_integrations.append({"agent": item["agent"], "removed": False, "would_remove": True})
        else:
            removed_integrations.append(uninstall_agent_integration(item["agent"], home=home))

    cfg_file = cfg_dir_path / "config.json"
    legacy_ptr = cfg_dir_path / "repo_root.txt"
    removed_config: list[str] = []
    for f in (cfg_file, legacy_ptr):
        if f.exists():
            if not dry_run:
                f.unlink(missing_ok=True)
            removed_config.append(str(f))

    pip_result: dict = {"skipped": keep_package or dry_run}
    if not keep_package and not dry_run:
        cmd = [sys.executable, "-m", "pip", "uninstall", "-y", "github-token-manager"]
        try:
            proc = runner(cmd, capture_output=True, text=True, timeout=120)
            pip_result = {
                "uninstalled": proc.returncode == 0,
                "command": cmd,
                "error": (proc.stderr or proc.stdout or "").strip()[:300] if proc.returncode != 0 else None,
            }
        except (OSError, subprocess.SubprocessError) as exc:
            pip_result = {"uninstalled": False, "command": cmd, "error": str(exc)}

    purged_data = False
    if purge and data_dir_path.exists():
        if not dry_run:
            shutil.rmtree(data_dir_path, ignore_errors=False)
            purged_data = True

    return {
        "dry_run": dry_run,
        "purge": purge,
        "keep_package": keep_package,
        "integrations": removed_integrations,
        "removed_config": removed_config,
        "pip_uninstall": pip_result,
        "data_dir": str(data_dir_path),
        "data_preserved": not (purge and not dry_run),
        "data_purged": purged_data,
    }


def _git_output(args: list[str], cwd: Path, git_bin: str = "git", runner=None) -> tuple[int, str, str]:
    run_fn = runner if runner is not None else subprocess.run
    try:
        proc = run_fn(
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
    """Devuelve la versión del paquete (leída en disco), commit local, entorno y pilares hermanos."""
    commit: str | None = None
    if (project_root / ".git").exists():
        rc, out, _ = _git_output(["rev-parse", "--short", "HEAD"], project_root, git_bin=git_bin)
        if rc == 0 and out:
            commit = out
    version = read_version_from_disk(project_root)
    display = f"{version}+{commit}" if commit else version
    return {
        "version": version,
        "git_commit": commit,
        "display_version": display,
        "project_root": str(project_root),
        "python_version": _platform.python_version(),
        "platform": _platform.system(),
        "ecosystem": detect_ecosystem_pillars(),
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


def _manage_ecosystem_pillar(
    slug: str,
    info: dict,
    tools_dir: Path,
    install_missing: bool = False,
    sync_ecosystem: bool = False,
    git_bin: str = "git",
    backup_fn=None,
) -> dict:
    """Instala o sincroniza un pilar hermano del ecosistema (gt, norma)."""
    entry = dict(info)
    target_dir = tools_dir / str(info["dir_nombre"])
    entry["target_dir"] = str(target_dir)

    if not info.get("instalada"):
        if not install_missing:
            entry["action"] = "none"
            return entry
        try:
            tools_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            entry["action"] = "error"
            entry["error"] = f"No se pudo crear tools_dir: {type(exc).__name__}"
            return entry
        if not (target_dir / ".git").exists():
            rc_clone, out_clone, err_clone = _git_output(
                ["clone", str(info["repo_url"]), str(target_dir)],
                tools_dir,
                git_bin=git_bin,
            )
            if rc_clone != 0:
                entry["action"] = "error"
                entry["error"] = err_clone or out_clone or "Fallo git clone"
                return entry
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pip", "install", "-e", str(target_dir)],
                capture_output=True,
                text=True,
                timeout=180,
            )
            if proc.returncode != 0:
                entry["action"] = "error"
                entry["error"] = (proc.stderr or proc.stdout or "Fallo pip install -e").strip()[:300]
                return entry
        except (OSError, subprocess.SubprocessError) as exc:
            entry["action"] = "error"
            entry["error"] = str(exc)
            return entry
        new_bin = shutil.which(str(info["bin"]))
        entry["action"] = "installed"
        entry["instalada"] = bool(new_bin)
        entry["ruta_bin"] = new_bin
        entry["estado"] = "instalada" if new_bin else "instalada_pendiente_path"
        return entry

    if sync_ecosystem and (target_dir / ".git").exists():
        if callable(backup_fn):
            try:
                entry["backup"] = backup_fn(str(target_dir), reason=f"gtm-sync-pillar-{slug}")
            except Exception as exc:
                entry["backup"] = {"backed_up": False, "error": f"{type(exc).__name__}"}
        rc_pull, out_pull, err_pull = _git_output(["pull", "--ff-only"], target_dir, git_bin=git_bin)
        entry["action"] = "synced" if rc_pull == 0 else "sync_error"
        entry["sync_output"] = out_pull or err_pull
        return entry

    entry["action"] = "none"
    return entry


def _resync_integrations_subprocess(project_root: Path) -> tuple[bool, list[dict], list[str]]:
    """Relanza la sincronización de integraciones en un subproceso nuevo tras git pull."""
    env = dict(os.environ)
    env[SUBPROCESS_RESYNC_ENV] = "1"
    src_dir = project_root / "src"
    if src_dir.is_dir():
        existing_py = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{src_dir}{os.pathsep}{existing_py}" if existing_py else str(src_dir)
    cmd = [
        sys.executable,
        "-m",
        "github_token_manager",
        "--compact",
        "update",
        "--no-pull",
        "--no-path",
    ]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(project_root),
            capture_output=True,
            text=True,
            timeout=60,
            env=env,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return False, [], []
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, dict):
            return False, [], []
        return (
            True,
            list(data.get("integrations") or []),
            list(data.get("integraciones_actualizadas") or []),
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        return False, [], []


def _check_pillar_readonly(info: dict, tools_dir: Path, git_bin: str = "git") -> dict:
    """Inspecciona el estado de un pilar hermano sin modificar archivos ni ejecutar fetch."""
    entry = dict(info)
    target_dir = tools_dir / str(info["dir_nombre"])
    entry["target_dir"] = str(target_dir)
    if entry.get("instalada") and (target_dir / ".git").exists():
        rc_cnt, out_cnt, _ = _git_output(["rev-list", "--count", "HEAD..@{u}"], target_dir, git_bin=git_bin)
        if rc_cnt == 0 and out_cnt.isdigit():
            behind = int(out_cnt)
            entry["behind_commits"] = behind
            if behind > 0:
                entry["estado"] = "actualizable"
    return entry


def run_self_update(
    project_root: Path,
    check_only: bool = False,
    pull: bool = True,
    update_path: bool = True,
    update_integrations: bool = True,
    install_missing: bool = False,
    sync_ecosystem: bool = False,
    tools_dir: str | Path | None = None,
    home: Path | None = None,
    git_bin: str = "git",
    backup_fn=None,
    run_async: bool = False,
    reinstall: bool = True,
    config_dir: Path | None = None,
    runner=None,
) -> dict:
    """Comprueba o ejecuta la actualización de código, backup local dual, PATH, extensiones y pilares."""
    if run_async and not check_only and not os.environ.get(SUBPROCESS_RESYNC_ENV):
        cmd = [sys.executable, "-m", "github_token_manager", "--compact", "update"]
        if not pull:
            cmd.append("--no-pull")
        if not update_path:
            cmd.append("--no-path")
        if not update_integrations:
            cmd.append("--no-integrations")
        if install_missing:
            cmd.append("--install-missing")
        if sync_ecosystem:
            cmd.append("--sync-ecosystem")
        if tools_dir:
            cmd.extend(["--tools-dir", str(tools_dir)])
        delegated = submit_job_to_gt(cmd, correlation="gtm-update", cwd=str(project_root))
        if delegated.get("accepted"):
            return delegated

    before = get_version_info(project_root, git_bin=git_bin)
    git_info: dict = {"skipped": not pull}
    backup_info: dict = {"skipped": True, "reason": "check_only" if check_only else "sin_cambios_repo"}
    pulled_new_changes = False

    if pull and (project_root / ".git").exists():
        if check_only:
            rc_fetch, _, err_fetch = _git_output(["fetch", "--quiet"], project_root, git_bin=git_bin, runner=runner)
            rc_cnt, out_cnt, _ = _git_output(["rev-list", "--count", "HEAD..@{u}"], project_root, git_bin=git_bin, runner=runner)
            behind = int(out_cnt) if (rc_cnt == 0 and out_cnt.isdigit()) else None
            git_info = {
                "checked": True,
                "fetch_ok": rc_fetch == 0,
                "behind_commits": behind,
                "update_available": bool(behind and behind > 0),
                "error": err_fetch or None,
            }
        else:
            # Copias locales automáticas (short y long con retenciones distintas) antes de actualizar
            if callable(backup_fn):
                try:
                    backup_info = backup_fn(str(project_root), reason="gtm-update-pre-pull")
                except Exception as exc:
                    backup_info = {"backed_up": False, "error": f"{type(exc).__name__}"}
            else:
                backup_info = {"skipped": True, "reason": "backup_fn_no_configurada"}
            rc_pull, out_pull, err_pull = _git_output(["pull", "--ff-only"], project_root, git_bin=git_bin, runner=runner)
            git_info = {
                "pulled": rc_pull == 0,
                "output": out_pull or err_pull,
                "error": err_pull if rc_pull != 0 else None,
            }
            if rc_pull == 0 and out_pull and "already up to date" not in out_pull.lower():
                pulled_new_changes = True
    elif pull:
        git_info = {"skipped": True, "reason": "No es un repositorio Git"}

    after = get_version_info(project_root, git_bin=git_bin)
    if not check_only:
        save_repo_root_pointer(project_root, config_dir=config_dir)
    global_install_info: dict = {"skipped": True}
    if not check_only and reinstall and pulled_new_changes and not os.environ.get(SUBPROCESS_RESYNC_ENV):
        global_install_info = _reinstall_global_package(project_root, runner=runner)
    path_info = {"skipped": True}
    if not check_only and update_path and os.name == "nt":
        path_info = ensure_windows_path_shim(project_root)

    targets = detect_agent_targets(home=home, project_root=project_root)
    detected_targets = [t for t in targets if t.get("detected")]
    installed_targets = [t for t in targets if t.get("installed")]
    integrations_out: list[dict] = []
    updated_agents: list[str] = []
    resynced_in_subprocess = False

    if check_only:
        integrations_out = detected_targets or installed_targets
    elif update_integrations:
        if pulled_new_changes and home is None and not os.environ.get(SUBPROCESS_RESYNC_ENV):
            ok_sub, sub_items, sub_updated = _resync_integrations_subprocess(project_root)
            if ok_sub:
                resynced_in_subprocess = True
                integrations_out = sub_items
                updated_agents = sub_updated
        if not resynced_in_subprocess:
            to_sync = detected_targets if detected_targets else installed_targets
            for item in to_sync:
                res = install_agent_integration(item["agent"], project_root, home=home)
                integrations_out.append(res)
                if not res.get("sin_cambios"):
                    updated_agents.append(item["agent"])

    resolved_tools_dir = Path(tools_dir).expanduser() if tools_dir else default_tools_dir()
    pillars_raw = detect_ecosystem_pillars()
    ecosystem_out: dict[str, dict] = {}
    for slug, pinfo in pillars_raw.items():
        if check_only:
            ecosystem_out[slug] = _check_pillar_readonly(pinfo, resolved_tools_dir, git_bin=git_bin)
        else:
            ecosystem_out[slug] = _manage_ecosystem_pillar(
                slug,
                pinfo,
                tools_dir=resolved_tools_dir,
                install_missing=install_missing,
                sync_ecosystem=sync_ecosystem,
                git_bin=git_bin,
                backup_fn=backup_fn,
            )

    outdated = [t["agent"] for t in installed_targets if not t.get("up_to_date")]
    return {
        "check_only": check_only,
        "previous_version": before["display_version"],
        "current_version": after["display_version"],
        "version": after["version"],
        "git_commit": after["git_commit"],
        "commit_changed": before["git_commit"] != after["git_commit"],
        "backup": backup_info,
        "git_pull": git_info,
        "global_install": global_install_info,
        "path_shim": path_info,
        "tools_dir": str(resolved_tools_dir),
        "ecosystem": ecosystem_out,
        "integrations": integrations_out,
        "integraciones_actualizadas": updated_agents,
        "resincronizado_en_subproceso": resynced_in_subprocess,
        "outdated_integrations_before": outdated,
    }
