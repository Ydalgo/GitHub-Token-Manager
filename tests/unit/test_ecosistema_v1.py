# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas unitarias de cumplimiento de ECOSISTEMA_V1 en gtm (0.3.3)."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from github_token_manager import __version__, dependencias
from github_token_manager.errors import UsageError
from github_token_manager.infrastructure.updater import get_version_info, run_self_update
from github_token_manager.presentation.cli import run


class EcosistemaV1Test(unittest.TestCase):
    def test_version_es_0_3_3_y_registro_ecosistema_tiene_tres_pilares(self) -> None:
        self.assertEqual(__version__, "0.3.3")
        for slug in ("gt", "gtm", "norma"):
            self.assertIn(slug, dependencias.REPOS_ECOSISTEMA)
            self.assertTrue(dependencias.REPOS_ECOSISTEMA[slug]["repo_url"].startswith("https://"))

    def test_compact_serializa_en_una_sola_linea(self) -> None:
        out = io.StringIO()
        err = io.StringIO()
        platform_uc = MagicMock()
        platform_uc.execute.return_value = {
            "schema": "gtm/v1",
            "ok": True,
            "data": {"os": "Windows", "python_version": "3.12.10"},
        }
        code = run(["--compact", "platform"], deps={"stdout": out, "stderr": err, "platform_use_case": platform_uc})
        self.assertEqual(code, 0)
        raw = out.getvalue().strip()
        self.assertEqual(len(raw.splitlines()), 1)
        self.assertEqual(json.loads(raw)["ok"], True)
        self.assertNotIn(": ", raw)

    def test_errors_to_stdout_y_sugerencia_en_error_json(self) -> None:
        out = io.StringIO()
        err = io.StringIO()
        platform_uc = MagicMock()
        platform_uc.execute.side_effect = UsageError("CONFIG_ERROR", "Falta config")

        code = run(
            ["--compact", "--errors-to-stdout", "platform"],
            deps={"stdout": out, "stderr": err, "platform_use_case": platform_uc},
        )
        self.assertEqual(code, 1)
        self.assertEqual(err.getvalue(), "")
        raw = out.getvalue().strip()
        self.assertEqual(len(raw.splitlines()), 1)
        parsed = json.loads(raw)
        self.assertFalse(parsed["ok"])
        self.assertEqual(parsed["error"]["code"], "CONFIG_ERROR")
        self.assertIn("sugerencia", parsed["error"])

    def test_doctor_incluye_pilares_informativos_sin_exigir_instalacion(self) -> None:
        out = io.StringIO()
        err = io.StringIO()
        doctor_uc = MagicMock()
        doctor_uc.execute.return_value = {
            "schema": "gtm/v1",
            "ok": True,
            "data": {"checks": []},
        }
        with patch("github_token_manager.dependencias.shutil.which", return_value=None):
            code = run(["doctor"], deps={"stdout": out, "stderr": err, "doctor_use_case": doctor_uc})
        self.assertEqual(code, 0)
        parsed = json.loads(out.getvalue())
        eco = parsed["data"]["ecosystem"]
        self.assertIn("gt", eco)
        self.assertIn("norma", eco)
        self.assertFalse(eco["gt"]["instalada"])
        self.assertFalse(eco["norma"]["instalada"])
        recs = parsed["data"].get("recomendaciones") or []
        self.assertFalse(any("gtm update --install-missing" in r for r in recs))

    def test_version_info_incluye_python_plataforma_y_ecosistema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch("github_token_manager.dependencias.shutil.which", side_effect=lambda b: f"/bin/{b}" if b == "norma" else None):
                info = get_version_info(Path(tmp))
        self.assertEqual(info["version"], __version__)
        self.assertIn("python_version", info)
        self.assertIn("platform", info)
        self.assertFalse(info["ecosystem"]["gt"]["instalada"])
        self.assertTrue(info["ecosystem"]["norma"]["instalada"])

    def test_update_check_solo_lectura_reporta_ecosistema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            with patch("github_token_manager.infrastructure.updater.detect_agent_targets", return_value=[]):
                with patch("github_token_manager.dependencias.shutil.which", return_value=None):
                    with patch("github_token_manager.infrastructure.updater._platform.system", return_value="Windows"):
                        with patch("github_token_manager.infrastructure.updater.subprocess.run") as mock_run:
                            res = run_self_update(proj, check_only=True, pull=False, install_missing=True)
            mock_run.assert_not_called()
            self.assertTrue(res["check_only"])
            self.assertIn("gt", res["ecosystem"])
            self.assertIn("norma", res["ecosystem"])

    def test_update_install_missing_clona_e_instala_mockeado(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "gtm"
            proj.mkdir()
            tools_dir = Path(tmp) / "tools"
            calls: list[list[str]] = []

            def fake_run(cmd, **kwargs):
                calls.append(list(cmd))
                return SimpleNamespace(returncode=0, stdout="ok", stderr="")

            which_state = {"gt": None, "norma": "/bin/norma"}

            def fake_which(name: str):
                if name == "gt" and any("pip" in c for c in calls):
                    return "/bin/gt"
                return which_state.get(name)

            with patch("github_token_manager.infrastructure.updater.detect_agent_targets", return_value=[]):
                with patch("github_token_manager.infrastructure.updater.ensure_windows_path_shim", return_value={"skipped": True}):
                    with patch("github_token_manager.dependencias.shutil.which", side_effect=fake_which):
                        with patch("github_token_manager.infrastructure.updater.shutil.which", side_effect=fake_which):
                            with patch("github_token_manager.infrastructure.updater.subprocess.run", side_effect=fake_run):
                                res = run_self_update(
                                    proj,
                                    check_only=False,
                                    pull=False,
                                    update_path=False,
                                    update_integrations=False,
                                    install_missing=True,
                                    tools_dir=tools_dir,
                                )

            self.assertEqual(res["ecosystem"]["gt"]["action"], "installed")
            self.assertTrue(res["ecosystem"]["gt"]["instalada"])
            self.assertEqual(res["ecosystem"]["norma"]["action"], "none")
            self.assertTrue(any("clone" in c for c in calls))
            self.assertTrue(any("pip" in c for c in calls))

    def test_update_sync_ecosystem_actualiza_pilar_existente(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "gtm"
            proj.mkdir()
            tools_dir = Path(tmp) / "tools"
            (tools_dir / "Norma" / ".git").mkdir(parents=True)
            calls: list[list[str]] = []

            def fake_run(cmd, **kwargs):
                calls.append(list(cmd))
                return SimpleNamespace(returncode=0, stdout="Already up to date.", stderr="")

            with patch("github_token_manager.infrastructure.updater.detect_agent_targets", return_value=[]):
                with patch("github_token_manager.dependencias.shutil.which", side_effect=lambda n: f"/bin/{n}"):
                    with patch("github_token_manager.infrastructure.updater.subprocess.run", side_effect=fake_run):
                        res = run_self_update(
                            proj,
                            check_only=False,
                            pull=False,
                            update_path=False,
                            update_integrations=False,
                            sync_ecosystem=True,
                            tools_dir=tools_dir,
                        )

            self.assertEqual(res["ecosystem"]["norma"]["action"], "synced")
            self.assertTrue(any("pull" in c and "--ff-only" in c for c in calls))

    def test_gt_tools_dir_override(self) -> None:
        with patch.dict(os.environ, {"GT_TOOLS_DIR": "/tmp/custom-ydalgo-tools"}):
            self.assertEqual(dependencias.default_tools_dir(), Path("/tmp/custom-ydalgo-tools"))

    def test_ship_solicita_workflows_write_si_toca_workflows(self) -> None:
        from github_token_manager.application.ecosystem_use_cases import ShipUseCase

        exec_uc = MagicMock()
        exec_uc.execute.return_value = 0

        def fake_git(cmd, **kwargs):
            del kwargs
            if "diff" in cmd:
                return SimpleNamespace(returncode=0, stdout=".github/workflows/ci.yml\nREADME.md\n", stderr="")
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        ship = ShipUseCase(
            exec_uc,
            status_fn=lambda _d: "",
            branch_fn=lambda _d: "main",
            git_runner=fake_git,
        )
        rc = ship.execute(remote="origin", branch="main")
        self.assertEqual(rc, 0)
        exec_uc.execute.assert_called_once_with(
            ["git", "push", "origin", "main"],
            repo_dir=None,
            auto_app=True,
            permissions={"contents": "write", "workflows": "write"},
        )

        exec_uc.reset_mock()

        def fake_git_normal(cmd, **kwargs):
            del kwargs
            if "diff" in cmd:
                return SimpleNamespace(returncode=0, stdout="src/app.py\nREADME.md\n", stderr="")
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        ship_normal = ShipUseCase(
            exec_uc,
            status_fn=lambda _d: "",
            branch_fn=lambda _d: "main",
            git_runner=fake_git_normal,
        )
        rc2 = ship_normal.execute(remote="origin", branch="main")
        self.assertEqual(rc2, 0)
        exec_uc.execute.assert_called_once_with(["git", "push", "origin", "main"], repo_dir=None)

    def test_ship_permite_db_sin_staging_y_bloquea_si_esta_staged_o_con_all(self) -> None:
        from github_token_manager.application.ecosystem_use_cases import ShipUseCase
        from github_token_manager.errors import UsageError

        exec_uc = MagicMock()
        exec_uc.execute.return_value = 0

        def fake_git(cmd, **kwargs):
            del cmd, kwargs
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        # 1) Sin --all: .norma/project.db solo en worktree no bloquea el commit de lo que si esta staged
        ship_unstaged = ShipUseCase(
            exec_uc,
            status_fn=lambda _d: "M  src/app.py\n M .norma/project.db\n",
            branch_fn=lambda _d: "main",
            git_runner=fake_git,
        )
        rc = ship_unstaged.execute(remote="origin", branch="main", commit_message="feat: test", stage_all=False)
        self.assertEqual(rc, 0)
        exec_uc.execute.assert_called_once()

        # 2) Sin --all: .norma/project.db staged si bloquea
        ship_staged = ShipUseCase(
            exec_uc,
            status_fn=lambda _d: "M  .norma/project.db\n",
            branch_fn=lambda _d: "main",
            git_runner=fake_git,
        )
        with self.assertRaises(UsageError) as ctx_staged:
            ship_staged.execute(remote="origin", branch="main", commit_message="feat: test", stage_all=False)
        self.assertEqual(ctx_staged.exception.code, "SECURITY_BLOCKED")
        self.assertIn("staging", str(ctx_staged.exception).lower())

        # 3) Con --all: .norma/project.db en worktree tambien bloquea (porque git add -A la incluiria)
        with self.assertRaises(UsageError) as ctx_all:
            ship_unstaged.execute(remote="origin", branch="main", commit_message="feat: test", stage_all=True)
        self.assertEqual(ctx_all.exception.code, "SECURITY_BLOCKED")
        self.assertIn("git status", str(ctx_all.exception).lower())

    def test_permission_error_emite_sugerencia_de_sandbox(self) -> None:
        import io
        import json
        from github_token_manager.presentation.cli import run

        out = io.StringIO()
        err = io.StringIO()

        def boom():
            raise PermissionError("blocked")

        code = run(
            ["--compact", "--errors-to-stdout", "version"],
            deps={"self_update_use_case": SimpleNamespace(version_status=boom), "stdout": out, "stderr": err},
        )
        self.assertNotEqual(code, 0)
        payload = json.loads(out.getvalue().strip())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], "INTERNAL_ERROR")
        self.assertIn("sandbox", payload["error"]["sugerencia"].lower())


if __name__ == "__main__":
    unittest.main()
