# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas unitarias de cumplimiento de ECOSISTEMA_V1 en gtm (0.3.4)."""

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
        self.assertEqual(__version__, "0.3.4")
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
        self.assertIn("--skip-forbidden", ctx_all.exception.suggestion or "")

    def test_ship_skip_forbidden_exclude_y_add_en_una_llamada(self) -> None:
        from github_token_manager.application.ecosystem_use_cases import ShipUseCase

        porcelain = " M NORMA/.norma/project.db\n M NORMA/norma/cli.py\n?? UNIVERSALES/versionado.md\n"
        git_calls: list[list[str]] = []

        def fake_git(cmd, **kwargs):
            del kwargs
            git_calls.append(list(cmd))
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        exec_uc = MagicMock()
        exec_uc.execute.return_value = 0
        ship = ShipUseCase(
            exec_uc,
            status_fn=lambda _d: porcelain,
            branch_fn=lambda _d: "main",
            contrib_checker=lambda _d: {"dco_detected": True, "cla_detected": False},
            git_runner=fake_git,
        )

        # 1) --all --skip-forbidden omite la .db y hace add solo de rutas seguras + commit -s + push
        rc = ship.execute(
            remote="origin",
            branch="main",
            commit_message="feat: 1-call",
            stage_all=True,
            skip_forbidden=True,
        )
        self.assertEqual(rc, 0)
        add_cmd = next(c for c in git_calls if c[1] == "add")
        self.assertIn("NORMA/norma/cli.py", add_cmd)
        self.assertIn("UNIVERSALES/versionado.md", add_cmd)
        self.assertNotIn("NORMA/.norma/project.db", add_cmd)
        commit_cmd = next(c for c in git_calls if c[1] == "commit")
        self.assertIn("-s", commit_cmd)

        # 2) --all --exclude permite excluir manualmente la .db sin bloquear
        git_calls.clear()
        exec_uc.reset_mock()
        rc2 = ship.execute(
            remote="origin",
            branch="main",
            commit_message="feat: exclude",
            stage_all=True,
            excludes=["NORMA/.norma/project.db"],
        )
        self.assertEqual(rc2, 0)
        add_cmd2 = next(c for c in git_calls if c[1] == "add")
        self.assertNotIn("NORMA/.norma/project.db", add_cmd2)
        self.assertIn("NORMA/norma/cli.py", add_cmd2)

        # 3) --add permite hacer staging de rutas explicitas dentro de gtm ship
        git_calls.clear()
        exec_uc.reset_mock()
        rc3 = ship.execute(
            remote="origin",
            branch="main",
            commit_message="feat: add",
            add_paths=["NORMA/norma/cli.py"],
        )
        self.assertEqual(rc3, 0)
        add_cmd3 = next(c for c in git_calls if c[1] == "add")
        self.assertEqual(add_cmd3, ["git", "add", "--", "NORMA/norma/cli.py"])

        # 4) Sin staged ni --all ni --add falla rapido con sugerencia de 1 llamada
        with self.assertRaises(UsageError) as ctx_empty:
            ship.execute(remote="origin", branch="main", commit_message="feat: vacio")
        self.assertEqual(ctx_empty.exception.code, "CONFIG_ERROR")
        self.assertIn("--all --skip-forbidden", ctx_empty.exception.suggestion or "")

    def test_cli_ship_reenvia_add_exclude_y_skip_forbidden(self) -> None:
        out = io.StringIO()
        err = io.StringIO()
        ship_uc = MagicMock()
        ship_uc.execute.return_value = 0
        code = run(
            [
                "ship",
                "--all",
                "--skip-forbidden",
                "--add",
                "a.py",
                "-x",
                "*.db",
                "-m",
                "feat: ok",
            ],
            deps={"ship_use_case": ship_uc, "stdout": out, "stderr": err},
        )
        self.assertEqual(code, 0)
        ship_uc.execute.assert_called_once_with(
            remote="origin",
            branch=None,
            repo_dir=None,
            check_only=False,
            commit_message="feat: ok",
            stage_all=True,
            add_paths=["a.py"],
            excludes=["*.db"],
            skip_forbidden=True,
        )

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

    def test_detect_outgoing_workflow_sin_rama_usa_upstream_y_fallback_head(self) -> None:
        from github_token_manager.application.use_cases import ExecWithSessionUseCase, detect_outgoing_workflow_changes

        seen_cmds: list[list[str]] = []

        def fake_git_upstream(cmd, **kwargs):
            del kwargs
            seen_cmds.append(list(cmd))
            if "@{u}..HEAD" in cmd:
                return SimpleNamespace(
                    returncode=0,
                    stdout=".github/workflows/verificar.yml\nsrc/app.py\n",
                    stderr="",
                )
            return SimpleNamespace(returncode=0, stdout="src/app.py\n", stderr="")

        self.assertTrue(
            ExecWithSessionUseCase._outgoing_push_touches_workflows(
                ["git", "push"], repo_dir=None, runner=fake_git_upstream
            )
        )
        self.assertIn("@{u}..HEAD", seen_cmds[0])

        # Refspec local:remota -> usa destino remoto
        seen_cmds.clear()

        def fake_git_refspec(cmd, **kwargs):
            del kwargs
            seen_cmds.append(list(cmd))
            if "origin/main..HEAD" in cmd:
                return SimpleNamespace(returncode=0, stdout=".github/workflows/ci.yml\n", stderr="")
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        self.assertTrue(
            ExecWithSessionUseCase._outgoing_push_touches_workflows(
                ["git", "push", "origin", "HEAD:main"], repo_dir=None, runner=fake_git_refspec
            )
        )
        self.assertIn("origin/main..HEAD", seen_cmds[0])

        # Sin upstream -> fallback a HEAD
        seen_cmds.clear()

        def fake_git_no_upstream(cmd, **kwargs):
            del kwargs
            seen_cmds.append(list(cmd))
            if "@{u}..HEAD" in cmd:
                return SimpleNamespace(returncode=128, stdout="", stderr="no upstream configured")
            return SimpleNamespace(returncode=0, stdout=".github/workflows/ci.yml\n", stderr="")

        self.assertTrue(detect_outgoing_workflow_changes("git", "origin", None, None, fake_git_no_upstream))
        self.assertEqual(len(seen_cmds), 2)
        self.assertIn("HEAD", seen_cmds[1])

    def test_exec_retry_preserva_workflows_write(self) -> None:
        from github_token_manager.application.use_cases import ExecWithSessionUseCase

        session_store = MagicMock()
        session_store.load.return_value = "tok-cache"
        auto_app = MagicMock()
        auto_app.is_app_configured.return_value = True
        auto_app.is_cached_session_sufficient.return_value = True
        auto_app.uses_ssh_remote.return_value = False
        auto_app.issue_ephemeral_token.return_value = ("tok-eph", {})

        calls = {"push": 0}

        def fake_runner(cmd, **kwargs):
            del kwargs
            if cmd == ["git", "diff", "--name-only", "@{u}..HEAD"]:
                return SimpleNamespace(returncode=0, stdout=".github/workflows/verificar.yml\n", stderr="")
            if cmd == ["git", "push"]:
                calls["push"] += 1
                return SimpleNamespace(returncode=1 if calls["push"] == 1 else 0, stdout="", stderr="")
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        uc = ExecWithSessionUseCase(session_store=session_store, auto_app_use_case=auto_app)
        rc = uc.execute(["git", "push"], runner=fake_runner)
        self.assertEqual(rc, 0)
        auto_app.issue_ephemeral_token.assert_called_once_with(
            ["git", "push"],
            repo_dir=None,
            permissions={"contents": "write", "workflows": "write"},
        )

    def test_requires_github_token_e_infer_owner(self) -> None:
        from github_token_manager.domain.github_command import (
            infer_owner_from_command,
            requires_github_token,
        )

        self.assertFalse(requires_github_token(["git", "init", "-b", "main"]))
        self.assertFalse(requires_github_token(["git", "status"]))
        self.assertFalse(requires_github_token(["git", "remote", "add", "origin", "https://github.com/Ydalgo/Test.git"]))
        self.assertTrue(requires_github_token(["git", "push"]))
        self.assertTrue(requires_github_token(["git", "clone", "https://github.com/Ydalgo/Test.git"]))
        self.assertTrue(requires_github_token(["gh", "repo", "list", "Ydalgo"]))
        self.assertEqual(infer_owner_from_command(["gh", "repo", "list", "Ydalgo"]), "Ydalgo")
        self.assertEqual(infer_owner_from_command(["gh", "repo", "list", "Ydalgo", "--limit", "10"]), "Ydalgo")
        self.assertIsNone(infer_owner_from_command(["gh", "repo", "list"]))
        self.assertIsNone(infer_owner_from_command(["git", "init"]))

    def test_exec_git_local_sin_sesion_ni_origin(self) -> None:
        from github_token_manager.application.use_cases import ExecWithSessionUseCase

        session_store = MagicMock()
        session_store.load.return_value = None
        auto_app = MagicMock()
        auto_app.is_app_configured.return_value = True
        captured: dict = {}

        def fake_runner(cmd, env=None, **kwargs):
            del kwargs
            captured["cmd"] = list(cmd)
            captured["env"] = dict(env or {})
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        uc = ExecWithSessionUseCase(session_store=session_store, auto_app_use_case=auto_app)
        rc = uc.execute(["git", "init", "-b", "main"], runner=fake_runner, base_env={"PATH": "/usr/bin"})
        self.assertEqual(rc, 0)
        self.assertEqual(captured["cmd"], ["git", "init", "-b", "main"])
        self.assertNotIn("GITHUB_TOKEN", captured["env"])
        self.assertNotIn("GH_TOKEN", captured["env"])
        auto_app.issue_ephemeral_token.assert_not_called()

    def test_issue_ephemeral_token_gh_repo_list_owner_sin_origin(self) -> None:
        from datetime import datetime, timezone

        from github_token_manager.application.use_cases import CreateInstallationTokenUseCase
        from github_token_manager.errors import UsageError

        cfg_store = MagicMock()
        cfg_store.load.return_value = {"app_id": "123", "private_key_path": "clave.pem"}
        key_provider = MagicMock()
        key_provider.load_private_key.return_value = b"pem-fake"
        signer = MagicMock()
        signer.sign_app_jwt.return_value = "jwt-fake"
        clock = MagicMock()
        clock.now.return_value = datetime(2026, 1, 1, tzinfo=timezone.utc)
        api = MagicMock()
        api.get_installations.return_value = [{"id": 77, "account": {"login": "Ydalgo"}}]
        api.create_installation_token.return_value = {"token": "ghs_fake_owner", "permissions": {"contents": "read"}}

        uc = CreateInstallationTokenUseCase(
            config_store=cfg_store,
            key_provider=key_provider,
            token_signer=signer,
            clock=clock,
            github_api=api,
            remote_url_fn=lambda _dir: None,
        )
        token, meta = uc.issue_ephemeral_token(["gh", "repo", "list", "Ydalgo"])
        self.assertEqual(token, "ghs_fake_owner")
        self.assertEqual(meta["installation_id"], 77)
        self.assertIsNone(meta["repositories"])
        api.create_installation_token.assert_called_once_with(
            "jwt-fake",
            installation_id=77,
            repositories=None,
            permissions={"contents": "read"},
        )
        with self.assertRaises(UsageError) as ctx:
            uc.issue_ephemeral_token(["git", "push"])
        self.assertEqual(ctx.exception.code, "CONFIG_ERROR")


if __name__ == "__main__":
    unittest.main()
