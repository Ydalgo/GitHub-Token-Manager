# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Casos de uso de ecosistema, autoactualización, bootstrap y envío seguro (`ship`)."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from typing import Any

from github_token_manager.domain.github_command import find_forbidden_git_status_files
from github_token_manager.errors import UsageError


class SelfUpdateUseCase:
    """Consulta la versión en ejecución y ejecuta la autoactualización de gtm e integraciones."""

    def __init__(self, version_fn, update_fn, detect_integrations_fn, project_root: Path) -> None:
        self._version_fn = version_fn
        self._update_fn = update_fn
        self._detect_integrations_fn = detect_integrations_fn
        self._project_root = project_root

    def version_status(self) -> dict:
        """Devuelve la versión actual y el estado/desfase de las extensiones instaladas."""
        info = dict(self._version_fn(self._project_root))
        targets = list(self._detect_integrations_fn())
        installed = [t for t in targets if t.get("installed")]
        outdated = [t["agent"] for t in installed if not t.get("up_to_date")]
        info["integrations"] = installed
        info["outdated_integrations"] = outdated
        info["all_integrations_up_to_date"] = len(outdated) == 0
        return {"schema": "gtm/v1", "ok": True, "data": info}

    def update(
        self,
        check_only: bool = False,
        pull: bool = True,
        update_path: bool = True,
        update_integrations: bool = True,
        install_missing: bool = False,
        sync_ecosystem: bool = False,
        tools_dir: str | None = None,
        run_async: bool = False,
        reinstall: bool = True,
    ) -> dict:
        """Actualiza código, backup local dual, PATH, extensiones y pilares del ecosistema."""
        res = self._update_fn(
            self._project_root,
            check_only=check_only,
            pull=pull,
            update_path=update_path,
            update_integrations=update_integrations,
            install_missing=install_missing,
            sync_ecosystem=sync_ecosystem,
            tools_dir=tools_dir,
            run_async=run_async,
            reinstall=reinstall,
        )
        return {"schema": "gtm/v1", "ok": True, "data": res}


class BootstrapUseCase:
    """Comprueba e instala de forma autónoma las dependencias declaradas en dependencias.py."""

    def __init__(
        self,
        project_root: Path,
        check_git_fn,
        auto_install_git_fn=None,
        update_fn=None,
        runner=subprocess.run,
    ) -> None:
        self._project_root = project_root
        self._check_git_fn = check_git_fn
        self._auto_install_git_fn = auto_install_git_fn
        self._update_fn = update_fn
        self._runner = runner

    def execute(self, check_only: bool = False, ecosystem: bool = False) -> dict:
        actions: dict[str, Any] = {}
        pyjwt_ok = bool(importlib.util.find_spec("jwt") and importlib.util.find_spec("cryptography"))
        if pyjwt_ok:
            actions["pyjwt_crypto"] = {"status": "ok"}
        elif check_only:
            actions["pyjwt_crypto"] = {"status": "missing"}
        else:
            try:
                proc = self._runner(
                    [sys.executable, "-m", "pip", "install", "PyJWT[crypto]"],
                    capture_output=True,
                    text=True,
                    timeout=180,
                )
                actions["pyjwt_crypto"] = {
                    "status": "installed" if proc.returncode == 0 else "error",
                    "detail": (proc.stderr or proc.stdout or "").strip()[:240] if proc.returncode != 0 else "ok",
                }
            except (OSError, subprocess.SubprocessError) as exc:
                actions["pyjwt_crypto"] = {"status": "error", "detail": type(exc).__name__}

        git_info = self._check_git_fn(self._project_root)
        if git_info.get("installed"):
            actions["git"] = {"status": "ok", "path": git_info.get("path"), "version": git_info.get("version")}
        elif check_only or not callable(self._auto_install_git_fn):
            actions["git"] = {"status": "missing"}
        else:
            try:
                actions["git"] = {"status": "installed", **self._auto_install_git_fn()}
            except Exception as exc:
                actions["git"] = {"status": "error", "detail": type(exc).__name__}

        if ecosystem and callable(self._update_fn):
            eco = self._update_fn(
                self._project_root,
                check_only=check_only,
                pull=False,
                update_path=False,
                update_integrations=not check_only,
                install_missing=not check_only,
            )
            actions["ecosystem"] = eco.get("ecosystem", {})

        all_ok = all(
            v.get("status") in ("ok", "installed")
            for k, v in actions.items()
            if k != "ecosystem"
        )
        return {"schema": "gtm/v1", "ok": all_ok, "data": {"check_only": check_only, "dependencies": actions}}


class ShipUseCase:
    """Valida seguridad, replica backup local dual, opcionalmente hace commit (DCO) y push en 1 paso."""

    def __init__(
        self,
        exec_use_case: Any,
        status_fn,
        branch_fn=None,
        contrib_checker=None,
        backup_fn=None,
        git_bin: str = "git",
        git_runner=subprocess.run,
    ) -> None:
        self._exec_use_case = exec_use_case
        self._status_fn = status_fn
        self._branch_fn = branch_fn
        self._contrib_checker = contrib_checker
        self._backup_fn = backup_fn
        self._git_bin = git_bin
        self._git_runner = git_runner

    def execute(
        self,
        remote: str = "origin",
        branch: str | None = None,
        repo_dir: str | None = None,
        check_only: bool = False,
        extra_args: list[str] | None = None,
        commit_message: str | None = None,
        stage_all: bool = False,
    ) -> int | dict:
        porcelain = self._status_fn(repo_dir)
        check_staged_only = bool(commit_message) and not stage_all
        forbidden = find_forbidden_git_status_files(porcelain, staged_only=check_staged_only)
        if forbidden:
            if check_staged_only:
                raise UsageError(
                    "SECURITY_BLOCKED",
                    f"Archivos sensibles o locales en staging: {', '.join(forbidden)}",
                    suggestion=(
                        "Sácalos del staging con 'gtm exec -- git restore --staged <rutas>' "
                        "o añádelos a .gitignore antes de reintentar 'gtm ship'."
                    ),
                )
            raise UsageError(
                "SECURITY_BLOCKED",
                f"Archivos sensibles o locales sin ignorar en git status: {', '.join(forbidden)}",
                suggestion=(
                    "Añádelos a .gitignore o exclúyelos del staging; para subir solo código usa "
                    "'gtm exec -- git add <rutas>' y después 'gtm ship -m \"mensaje\"'."
                ),
            )
        if check_only:
            return {
                "schema": "gtm/v1",
                "ok": True,
                "data": {"clean_for_ship": True, "forbidden_files": []},
            }

        target_dir = repo_dir or None
        if commit_message:
            use_signoff = False
            if callable(self._contrib_checker):
                policy = self._contrib_checker(repo_dir)
                if policy.get("cla_detected"):
                    cla_src = policy.get("cla_source")
                    src_txt = f" (detectado en {cla_src})" if cla_src else ""
                    raise UsageError(
                        "SECURITY_BLOCKED",
                        f"Este repositorio exige CLA humano{src_txt}; se detiene el commit.",
                        suggestion=(
                            "Revisa y firma el CLA personalmente (o solicita confirmación en 1 clic con ask_question "
                            "si ya está cubierto / es tu repo). Si es un falso positivo, aclara la redacción en "
                            "CONTRIBUTING.md (p. ej. 'No se exige CLA') o usa 'gtm exec -- git commit -s -m \"...\" && gtm exec -- git push'."
                        ),
                    )
                use_signoff = bool(policy.get("dco_detected"))
            if callable(self._backup_fn):
                try:
                    self._backup_fn(repo_dir or ".", reason="gtm-ship-pre-commit")
                except Exception:
                    pass
            if stage_all:
                self._git_runner([self._git_bin, "add", "-A"], cwd=target_dir, capture_output=True, text=True, timeout=30)
            commit_cmd = [self._git_bin, "commit"]
            if use_signoff:
                commit_cmd.append("-s")
            commit_cmd.extend(["-m", commit_message])
            c_proc = self._git_runner(commit_cmd, cwd=target_dir, capture_output=True, text=True, timeout=30)
            if int(c_proc.returncode) != 0:
                raise UsageError(
                    "CONFIG_ERROR",
                    (c_proc.stderr or c_proc.stdout or "Fallo git commit").strip()[:240],
                    suggestion="Revisa 'gtm status', la identidad con 'gtm git status' o añade cambios con '--all'.",
                )

        target_branch = branch or (self._branch_fn(repo_dir) if self._branch_fn else None)
        cmd = ["git", "push", remote]
        if target_branch:
            cmd.append(target_branch)
        if extra_args:
            cmd.extend(extra_args)
        perms: dict[str, str] | None = None
        if self._outgoing_touches_workflows(remote, target_branch, target_dir):
            perms = {"contents": "write", "workflows": "write"}
        if perms is not None:
            return self._exec_use_case.execute(cmd, repo_dir=repo_dir, auto_app=True, permissions=perms)
        return self._exec_use_case.execute(cmd, repo_dir=repo_dir)

    def _outgoing_touches_workflows(self, remote: str, branch: str | None, repo_dir: str | None) -> bool:
        """Comprueba si los commits por subir modifican archivos en `.github/workflows/`."""
        diff_args = (
            [self._git_bin, "diff", "--name-only", f"{remote}/{branch}..HEAD"]
            if branch
            else [self._git_bin, "show", "--name-only", "--pretty=format:", "HEAD"]
        )
        try:
            proc = self._git_runner(diff_args, cwd=repo_dir, capture_output=True, text=True, timeout=15)
            if int(proc.returncode) != 0 and branch:
                proc = self._git_runner(
                    [self._git_bin, "show", "--name-only", "--pretty=format:", "HEAD"],
                    cwd=repo_dir,
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
            if int(proc.returncode) != 0:
                return False
            for line in (proc.stdout or "").splitlines():
                norm = line.strip().replace("\\", "/").lower()
                if norm.startswith(".github/workflows/"):
                    return True
        except (OSError, subprocess.SubprocessError):
            return False
        return False
