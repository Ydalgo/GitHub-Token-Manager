# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Casos de uso de herramientas locales, integridad, integracion con agentes y git local."""

from __future__ import annotations

from pathlib import Path

from github_token_manager.errors import UsageError


class ToolsStatusUseCase:
    """Informa sobre la disponibilidad de herramientas externas y runtime local."""

    def __init__(self, detector, project_root: Path) -> None:
        self._detector = detector
        self._root = project_root

    def execute(self) -> dict:
        runtime_dir = self._root / "runtime"
        binarios_dir = self._root / "binarios"
        tools = {
            "git": self._detector(
                "git",
                [
                    binarios_dir / "cmd" / "git.exe",
                    binarios_dir / "git" / "cmd" / "git.exe",
                    binarios_dir / "bin" / "git",
                    Path("C:/Program Files/Git/cmd/git.exe"),
                    Path("C:/Program Files (x86)/Git/cmd/git.exe"),
                ],
            ),
            "gh": self._detector("gh", [binarios_dir / "gh.exe", binarios_dir / "gh"]),
            "python": self._detector("python", [runtime_dir / "python" / "python.exe", runtime_dir / "python" / "bin" / "python3"]),
        }
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": {
                "tools": tools,
                "runtime_present": runtime_dir.is_dir(),
                "binarios_present": binarios_dir.is_dir(),
            },
        }


class VerifyIntegrityUseCase:
    """Verifica la integridad SHA-256 de un binario o paquete descargado."""

    def __init__(self, verifier) -> None:
        self._verifier = verifier

    def execute(self, file_path: str, expected_sha256: str) -> dict:
        result = self._verifier(file_path, expected_sha256)
        return {"schema": "gtm/v1", "ok": True, "data": result}


class ProvisionToolUseCase:
    """Descarga, verifica por SHA-256 e instala en `binarios/` o `runtime/`."""

    def __init__(self, installer, project_root: Path) -> None:
        self._installer = installer
        self._root = project_root

    def execute(self, url: str, expected_sha256: str, target: str = "binarios", filename: str | None = None) -> dict:
        result = self._installer(
            url=url,
            expected_sha256=expected_sha256,
            project_root=self._root,
            target=target,
            filename=filename,
        )
        return {"schema": "gtm/v1", "ok": True, "data": result}


class AgentIntegrationUseCase:
    """Detecta e instala el conector en agentes de IA compatibles."""

    def __init__(self, detector, installer, uninstaller, project_root: Path) -> None:
        self._detector = detector
        self._installer = installer
        self._uninstaller = uninstaller
        self._root = project_root

    def status(self) -> dict:
        return {"schema": "gtm/v1", "ok": True, "data": {"agents": self._detector()}}

    def install(self, target: str, custom_dir: str | None = None) -> dict:
        if target == "all":
            if custom_dir:
                raise UsageError("INVALID_ARGUMENT", "No se puede combinar 'all' con --dir")
            detected = [a["agent"] for a in self._detector() if a["detected"]]
            results = [self._installer(agent, self._root) for agent in detected]
            return {"schema": "gtm/v1", "ok": True, "data": {"installed": results, "total": len(results)}}
        res = self._installer(target, self._root, custom_dir=custom_dir)
        return {"schema": "gtm/v1", "ok": True, "data": res}

    def uninstall(self, target: str, custom_dir: str | None = None) -> dict:
        if target == "all":
            if custom_dir:
                raise UsageError("INVALID_ARGUMENT", "No se puede combinar 'all' con --dir")
            all_agents = [a["agent"] for a in self._detector()]
            results = [self._uninstaller(agent) for agent in all_agents]
            return {"schema": "gtm/v1", "ok": True, "data": {"uninstalled": results}}
        res = self._uninstaller(target, custom_dir=custom_dir)
        return {"schema": "gtm/v1", "ok": True, "data": res}


class LocalGitUseCase:
    """Comprobación, descarga/instalación opcional, DCO/CLA y configuración de Git local."""

    def __init__(self, checker, installer, configurator, project_root: Path, contrib_checker=None) -> None:
        self._checker = checker
        self._installer = installer
        self._configurator = configurator
        self._root = project_root
        self._contrib_checker = contrib_checker

    def status(self) -> dict:
        return {"schema": "gtm/v1", "ok": True, "data": self._checker(self._root)}

    def install(self, url: str, expected_sha256: str, filename: str | None = None) -> dict:
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": self._installer(url, expected_sha256, self._root, filename=filename),
        }

    def configure(
        self,
        name: str,
        email: str,
        scope: str = "local",
        repo_dir: str | None = None,
        signoff: bool | None = None,
    ) -> dict:
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": self._configurator(name, email, scope=scope, repo_dir=repo_dir, signoff=signoff),
        }

    def contrib_check(self, repo_dir: str | None = None) -> dict:
        if self._contrib_checker is None:
            raise UsageError("INTERNAL_ERROR", "Comprobador DCO/CLA no disponible")
        return {"schema": "gtm/v1", "ok": True, "data": self._contrib_checker(repo_dir)}

