# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas de puertos dinámicos, fallback de broker, git summary y ahorro automático no-TTY."""

from __future__ import annotations

import io
import json
import os
import shutil
import socket
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from github_token_manager.application.ecosystem_use_cases import BootstrapUseCase, ShipUseCase
from github_token_manager.errors import UsageError
from github_token_manager.infrastructure.broker import BrokerDescriptorStore, GtmBrokerServer
from github_token_manager.infrastructure.git_local import get_git_summary
from github_token_manager.infrastructure.gt_bridge import find_free_local_port, resolve_gt_api_candidates
from github_token_manager.presentation.cli import run

_TMP_ROOT = Path(__file__).resolve().parents[2] / "tmp_tests"


class DynamicPortsAndCliTest(unittest.TestCase):
    def setUp(self) -> None:
        _TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.dir = _TMP_ROOT / f"dyn_{uuid4().hex}"
        self.dir.mkdir(parents=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_resolve_gt_api_candidates_prioriza_env_y_archivo_dinamico(self) -> None:
        api_file = self.dir / ".local" / "share" / "guarda-tokens" / "api.json"
        api_file.parent.mkdir(parents=True)
        api_file.write_text(json.dumps({"host": "127.0.0.1", "port": 9123}), encoding="utf-8")

        with patch.dict(os.environ, {"GT_API_URL": "http://127.0.0.1:9999"}, clear=False):
            cands = resolve_gt_api_candidates(home=self.dir)
        self.assertEqual(cands[0], "http://127.0.0.1:9999")
        self.assertIn("http://127.0.0.1:9123", cands)

    def test_find_free_local_port_evita_puerto_ocupado(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
            blocker.bind(("127.0.0.1", 0))
            blocker.listen(1)
            busy_port = int(blocker.getsockname()[1])
            chosen = find_free_local_port("127.0.0.1", preferred_port=busy_port)
            self.assertNotEqual(chosen, busy_port)
            self.assertGreater(chosen, 0)

    def test_broker_reasigna_puerto_si_el_solicitado_esta_ocupado(self) -> None:
        store = BrokerDescriptorStore(self.dir)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
            blocker.bind(("127.0.0.1", 0))
            blocker.listen(1)
            busy_port = int(blocker.getsockname()[1])
            srv = GtmBrokerServer(self.dir / "fake.pem", MagicMock(), store, port=busy_port)
            try:
                self.assertTrue(srv.port_fallback)
                self.assertEqual(srv.requested_port, busy_port)
                self.assertNotEqual(srv.port, busy_port)
            finally:
                srv.stop()

    def test_auto_compact_no_tty_y_opt_out_pretty(self) -> None:
        platform_uc = MagicMock()
        platform_uc.execute.return_value = {"schema": "gtm/v1", "ok": True, "data": {"os": "Windows"}}

        # StringIO.isatty() == False -> compacto automático en 1 línea
        out_compact = io.StringIO()
        code = run(["platform"], deps={"stdout": out_compact, "stderr": io.StringIO(), "platform_use_case": platform_uc})
        self.assertEqual(code, 0)
        self.assertEqual(len(out_compact.getvalue().strip().splitlines()), 1)

        # --pretty desactiva el compacto automático
        out_pretty = io.StringIO()
        code = run(
            ["--pretty", "platform"],
            deps={"stdout": out_pretty, "stderr": io.StringIO(), "platform_use_case": platform_uc},
        )
        self.assertEqual(code, 0)
        self.assertGreater(len(out_pretty.getvalue().strip().splitlines()), 1)

    def test_git_summary_cli_y_funcion(self) -> None:
        def fake_run(args, **kwargs):
            if "status" in args:
                return SimpleNamespace(returncode=0, stdout="M  a.py\n?? b.py\n", stderr="")
            if "rev-list" in args:
                return SimpleNamespace(returncode=0, stdout="2\t1\n", stderr="")
            if "rev-parse" in args:
                return SimpleNamespace(returncode=0, stdout="main\n", stderr="")
            if "remote" in args:
                return SimpleNamespace(returncode=0, stdout="https://github.com/Ydalgo/Demo.git\n", stderr="")
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        with patch("github_token_manager.infrastructure.git_local._run_git", side_effect=fake_run):
            with patch(
                "github_token_manager.infrastructure.git_local.subprocess.run",
                side_effect=fake_run,
            ):
                summary = get_git_summary(repo_dir=str(self.dir))
        self.assertEqual(summary["branch"], "main")
        self.assertEqual(summary["staged_count"], 1)
        self.assertEqual(summary["dirty_count"], 1)
        self.assertEqual(summary["ahead"], 2)
        self.assertEqual(summary["behind"], 1)

        out = io.StringIO()
        code = run(
            ["git", "summary"],
            deps={
                "stdout": out,
                "stderr": io.StringIO(),
                "git_summary_fn": lambda repo_dir=None, remote="origin": summary,
            },
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["data"]["ahead"], 2)

    def test_ship_commit_dco_backup_dual_y_bloqueo_cla(self) -> None:
        cmds: list[list[str]] = []
        backups: list[str] = []
        exec_uc = MagicMock()
        exec_uc.execute.return_value = 0

        def fake_runner(cmd, **kwargs):
            cmds.append(list(cmd))
            return SimpleNamespace(returncode=0, stdout="ok", stderr="")

        ship_dco = ShipUseCase(
            exec_uc,
            status_fn=lambda _: "M  a.py\n",
            branch_fn=lambda _: "main",
            contrib_checker=lambda _: {"dco_detected": True, "cla_detected": False},
            backup_fn=lambda _, reason: backups.append(reason),
            git_runner=fake_runner,
        )
        rc = ship_dco.execute(commit_message="feat: test", stage_all=True, repo_dir=str(self.dir))
        self.assertEqual(rc, 0)
        self.assertEqual(backups, ["gtm-ship-pre-commit"])
        self.assertTrue(any(c[:2] == ["git", "add"] for c in cmds))
        self.assertTrue(any("commit" in c and "-s" in c for c in cmds))
        exec_uc.execute.assert_called_once()

        ship_cla = ShipUseCase(
            exec_uc,
            status_fn=lambda _: "M  a.py\n",
            contrib_checker=lambda _: {"dco_detected": False, "cla_detected": True},
            git_runner=fake_runner,
        )
        with self.assertRaises(UsageError):
            ship_cla.execute(commit_message="feat: blocked")

    def test_bootstrap_check_solo_lectura(self) -> None:
        boot = BootstrapUseCase(
            project_root=self.dir,
            check_git_fn=lambda _: {"installed": True, "path": "git", "version": "2.45"},
        )
        res = boot.execute(check_only=True)
        self.assertEqual(res["schema"], "gtm/v1")
        self.assertEqual(res["data"]["dependencies"]["git"]["status"], "ok")


if __name__ == "__main__":
    unittest.main()
