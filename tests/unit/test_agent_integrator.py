# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas del integrador multi-agente (Antigravity, Claude, Codex, Cursor, OpenCode, DSH)."""

from __future__ import annotations

import io
import json
import shutil
import unittest
from pathlib import Path
from uuid import uuid4

from github_token_manager.application.use_cases import AgentIntegrationUseCase
from github_token_manager.errors import UsageError
from github_token_manager.infrastructure.agent_integrator import (
    detect_agent_targets,
    install_agent_integration,
    uninstall_agent_integration,
)
from github_token_manager.presentation.cli import run

_TMP_ROOT = Path(__file__).resolve().parents[2] / "tmp_tests"


class AgentIntegratorTest(unittest.TestCase):
    def setUp(self) -> None:
        _TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.dir = _TMP_ROOT / f"agents_{uuid4().hex}"
        self.home = self.dir / "home"
        self.proj = self.dir / "gtm"
        self.home.mkdir(parents=True)
        self.proj.mkdir(parents=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_detecta_solo_agentes_presentes_y_instala_formato_adaptado(self) -> None:
        (self.home / ".gemini").mkdir()
        (self.home / ".claude").mkdir()
        (self.home / ".cursor").mkdir()

        items = {a["agent"]: a for a in detect_agent_targets(home=self.home)}
        self.assertTrue(items["antigravity"]["detected"])
        self.assertTrue(items["claude-code"]["detected"])
        self.assertTrue(items["cursor"]["detected"])
        self.assertFalse(items["codex"]["detected"])
        self.assertFalse(items["deepseek-harness"]["detected"])

        res_agy = install_agent_integration("antigravity", self.proj, home=self.home)
        self.assertTrue((Path(res_agy["install_dir"]) / "plugin.json").is_file())
        skill_agy = Path(res_agy["install_dir"]) / "skills" / "github-token-manager" / "SKILL.md"
        self.assertTrue(skill_agy.is_file())
        self.assertIn("exec --", skill_agy.read_text(encoding="utf-8"))

        res_cur = install_agent_integration("cursor", self.proj, home=self.home)
        self.assertTrue((Path(res_cur["install_dir"]) / "SKILL.md").is_file())
        self.assertTrue((self.home / ".cursor" / "rules" / "github-token-manager.mdc").is_file())

        after = {a["agent"]: a for a in detect_agent_targets(home=self.home)}
        self.assertTrue(after["antigravity"]["installed"])
        self.assertTrue(after["cursor"]["installed"])

        uninstall_agent_integration("antigravity", home=self.home)
        uninstall_agent_integration("cursor", home=self.home)
        self.assertFalse((self.home / ".cursor" / "rules" / "github-token-manager.mdc").exists())

    def test_cli_integrate_all_instala_en_detectados(self) -> None:
        (self.home / ".codex").mkdir()
        (self.home / ".dsh").mkdir()

        uc = AgentIntegrationUseCase(
            lambda: detect_agent_targets(home=self.home),
            lambda agent, root, custom_dir=None: install_agent_integration(agent, root, home=self.home, custom_dir=custom_dir),
            lambda agent, custom_dir=None: uninstall_agent_integration(agent, home=self.home, custom_dir=custom_dir),
            self.proj,
        )
        out = io.StringIO()
        code = run(
            ["integrate", "install", "all"],
            deps={"agent_integration_use_case": uc, "stdout": out, "stderr": io.StringIO()},
        )
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["data"]["total"], 2)
        self.assertTrue((self.home / ".codex" / "skills" / "github-token-manager" / "SKILL.md").is_file())
        self.assertTrue((self.home / ".dsh" / "skills" / "github-token-manager" / "SKILL.md").is_file())

    def test_agente_desconocido_lanza_invalid_argument(self) -> None:
        with self.assertRaises(UsageError):
            install_agent_integration("desconocido", self.proj, home=self.home)

    def test_opencode_detecta_share_y_genera_comando_sin_ampersand_en_windows(self) -> None:
        import os

        (self.home / ".local" / "share" / "opencode").mkdir(parents=True)
        items = {a["agent"]: a for a in detect_agent_targets(home=self.home)}
        self.assertTrue(items["opencode"]["detected"])

        res = install_agent_integration("opencode", self.proj, home=self.home)
        skill_file = Path(res["install_dir"]) / "SKILL.md"
        self.assertTrue(skill_file.is_file())
        if os.name == "nt" and res["launcher"] != "gtm":
            self.assertFalse(res["launcher"].startswith("& "))
        content = skill_file.read_text(encoding="utf-8")
        self.assertIn("exec --", content)


if __name__ == "__main__":
    unittest.main()
