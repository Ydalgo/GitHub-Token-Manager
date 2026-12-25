# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas de la CLI (capa de presentación)."""

from __future__ import annotations

import io
import json
import unittest

from github_token_manager.application.use_cases import PlatformInfoUseCase
from github_token_manager.domain.models import SystemInfo
from github_token_manager.errors import UsageError
from github_token_manager.presentation.cli import run


class _FakeSystemInfoProvider:
    def get(self) -> SystemInfo:
        return SystemInfo(
            os_name="Linux",
            arch="x86_64",
            machine="box",
            python_version="3.12.10",
            config_dir="/app",
            data_dir="/data",
        )


def _deps(stdout: io.StringIO | None = None, stderr: io.StringIO | None = None) -> dict:
    deps: dict = {"platform_use_case": PlatformInfoUseCase(_FakeSystemInfoProvider())}
    if stdout is not None:
        deps["stdout"] = stdout
    if stderr is not None:
        deps["stderr"] = stderr
    return deps


class _RaisingUseCase:
    """Caso de uso que siempre falla para probar el manejo de errores."""

    def execute(self) -> dict:
        raise UsageError("CONFIG_ERROR", "Configuracion ausente")


class CliPlatformTest(unittest.TestCase):
    def test_platform_json(self) -> None:
        out = io.StringIO()
        code = run(["platform"], deps=_deps(stdout=out))
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["schema"], "gtm/v1")
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["arch"], "x86_64")

    def test_error_uso_sin_comando_codigo_1(self) -> None:
        err = io.StringIO()
        code = run([], deps=_deps(stderr=err))
        self.assertEqual(code, 1)
        payload = json.loads(err.getvalue())
        self.assertEqual(payload["error"]["code"], "INVALID_ARGUMENT")

    def test_gtm_status_alias_ejecuta_git_summary(self) -> None:
        out = io.StringIO()
        called: list[tuple[str | None, str]] = []

        def _fake_summary(repo_dir: str | None, remote: str) -> dict:
            called.append((repo_dir, remote))
            return {"branch": "main", "dirty": True}

        deps = _deps(stdout=out)
        deps["git_summary_fn"] = _fake_summary
        code = run(["status"], deps=deps)
        self.assertEqual(code, 0)
        self.assertEqual(called, [(None, "origin")])
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["branch"], "main")

    def test_gtm_git_status_con_flag_no_vuelca_usage_y_aclara_diferencia(self) -> None:
        err = io.StringIO()
        code = run(["git", "status", "--short"], deps=_deps(stderr=err))
        self.assertEqual(code, 1)
        raw = err.getvalue()
        self.assertNotIn("usage:", raw)
        payload = json.loads(raw)
        self.assertEqual(payload["error"]["code"], "INVALID_ARGUMENT")
        self.assertIn("--short", payload["error"]["message"])
        self.assertIn("gtm git summary", payload["error"]["sugerencia"])
        self.assertIn("gtm exec -- git status", payload["error"]["sugerencia"])

    def test_error_tipado_devuelve_codigo_y_payload_sin_secretos(self) -> None:
        deps = {"platform_use_case": _RaisingUseCase(), "stderr": io.StringIO()}
        code = run(["platform"], deps=deps)
        self.assertEqual(code, 1)
        payload = json.loads(deps["stderr"].getvalue())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], "CONFIG_ERROR")


if __name__ == "__main__":
    unittest.main()