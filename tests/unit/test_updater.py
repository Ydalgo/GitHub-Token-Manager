# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas de versión, detección de desfase en extensiones y autoactualizador."""

from __future__ import annotations

import io
import json
import shutil
import unittest
from pathlib import Path
from uuid import uuid4

from github_token_manager import __version__
from github_token_manager.application.use_cases import SelfUpdateUseCase
from github_token_manager.infrastructure.agent_integrator import (
    detect_agent_targets,
    install_agent_integration,
)
from github_token_manager.infrastructure.updater import get_version_info, run_self_update
from github_token_manager.presentation.cli import run

_TMP_ROOT = Path(__file__).resolve().parents[2] / "tmp_tests"


class UpdaterAndVersionTest(unittest.TestCase):
    def setUp(self) -> None:
        _TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.dir = _TMP_ROOT / f"updater_{uuid4().hex}"
        self.home = self.dir / "home"
        self.proj = self.dir / "gtm"
        self.home.mkdir(parents=True)
        self.proj.mkdir(parents=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_detecta_extension_desfasada_y_actualiza_con_run_self_update(self) -> None:
        # Simular Antigravity con version antigua 0.1.0 y OpenCode sin marca de version
        agy_dir = self.home / ".gemini" / "config" / "plugins" / "github-token-manager"
        (agy_dir / "skills" / "github-token-manager").mkdir(parents=True)
        (agy_dir / "plugin.json").write_text(json.dumps({"name": "github-token-manager", "version": "0.1.0"}), encoding="utf-8")
        (agy_dir / "skills" / "github-token-manager" / "SKILL.md").write_text("# Old", encoding="utf-8")

        oc_dir = self.home / ".config" / "opencode" / "skills" / "github-token-manager"
        oc_dir.mkdir(parents=True)
        (oc_dir / "SKILL.md").write_text("# Old OpenCode", encoding="utf-8")

        before = {t["agent"]: t for t in detect_agent_targets(home=self.home)}
        self.assertFalse(before["antigravity"]["up_to_date"])
        self.assertEqual(before["antigravity"]["installed_version"], "0.1.0")
        self.assertFalse(before["opencode"]["up_to_date"])
        self.assertIsNone(before["opencode"]["installed_version"])

        res = run_self_update(
            self.proj,
            check_only=False,
            pull=False,
            update_path=False,
            update_integrations=True,
            home=self.home,
        )
        self.assertEqual(res["version"], __version__)
        self.assertEqual(sorted(res["outdated_integrations_before"]), ["antigravity", "opencode"])
        self.assertEqual(len(res["integrations"]), 2)

        after = {t["agent"]: t for t in detect_agent_targets(home=self.home)}
        self.assertTrue(after["antigravity"]["up_to_date"])
        self.assertEqual(after["antigravity"]["installed_version"], __version__)
        self.assertTrue(after["opencode"]["up_to_date"])
        self.assertEqual(after["opencode"]["installed_version"], __version__)

    def test_cli_version_y_update_devuelven_esquema_v1(self) -> None:
        (self.home / ".gemini").mkdir()
        install_agent_integration("antigravity", self.proj, home=self.home)
        uc = SelfUpdateUseCase(
            version_fn=lambda root: get_version_info(root),
            update_fn=lambda root, **kw: run_self_update(root, home=self.home, **kw),
            detect_integrations_fn=lambda: detect_agent_targets(home=self.home),
            project_root=self.proj,
        )
        out_ver = io.StringIO()
        rc_ver = run(["version"], deps={"self_update_use_case": uc, "stdout": out_ver, "stderr": io.StringIO()})
        self.assertEqual(rc_ver, 0)
        payload_ver = json.loads(out_ver.getvalue())
        self.assertEqual(payload_ver["data"]["version"], __version__)
        self.assertTrue(payload_ver["data"]["all_integrations_up_to_date"])

        out_upd = io.StringIO()
        rc_upd = run(
            ["update", "--no-pull", "--no-path"],
            deps={"self_update_use_case": uc, "stdout": out_upd, "stderr": io.StringIO()},
        )
        self.assertEqual(rc_upd, 0)
        payload_upd = json.loads(out_upd.getvalue())
        self.assertEqual(payload_upd["data"]["version"], __version__)


if __name__ == "__main__":
    unittest.main()
