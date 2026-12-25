# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Casos de uso de ecosistema, autoactualización y envío seguro (`ship`)."""

from __future__ import annotations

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
        )
        return {"schema": "gtm/v1", "ok": True, "data": res}


class ShipUseCase:
    """Valida que no haya archivos locales/sensibles sin ignorar y realiza push autenticado."""

    def __init__(self, exec_use_case: Any, status_fn, branch_fn=None) -> None:
        self._exec_use_case = exec_use_case
        self._status_fn = status_fn
        self._branch_fn = branch_fn

    def execute(
        self,
        remote: str = "origin",
        branch: str | None = None,
        repo_dir: str | None = None,
        check_only: bool = False,
        extra_args: list[str] | None = None,
    ) -> int | dict:
        porcelain = self._status_fn(repo_dir)
        forbidden = find_forbidden_git_status_files(porcelain)
        if forbidden:
            raise UsageError(
                "SECURITY_BLOCKED",
                f"Archivos sensibles o locales sin ignorar en git status: {', '.join(forbidden)}",
            )
        if check_only:
            return {
                "schema": "gtm/v1",
                "ok": True,
                "data": {"clean_for_ship": True, "forbidden_files": []},
            }
        target_branch = branch or (self._branch_fn(repo_dir) if self._branch_fn else None)
        cmd = ["git", "push", remote]
        if target_branch:
            cmd.append(target_branch)
        if extra_args:
            cmd.extend(extra_args)
        return self._exec_use_case.execute(cmd, repo_dir=repo_dir)
