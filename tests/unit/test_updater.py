# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas de versión, detección de desfase en extensiones y autoactualizador."""

from __future__ import annotations

import io
import json
import os
import shutil
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from github_token_manager import __version__
from github_token_manager.application.use_cases import SelfUpdateUseCase
from github_token_manager.infrastructure.agent_integrator import (
    auto_sincronizar_integraciones_si_desactualizadas,
    detect_agent_targets,
    install_agent_integration,
    read_version_from_disk,
)
from github_token_manager.infrastructure.updater import (
    SUBPROCESS_RESYNC_ENV,
    get_version_info,
    run_self_update,
)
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
        self.assertIn("integraciones_actualizadas", payload_upd["data"])

    def test_check_only_no_crea_ni_modifica_archivos(self) -> None:
        (self.home / ".gemini").mkdir()
        (self.home / ".claude").mkdir()
        res = run_self_update(
            self.proj,
            check_only=True,
            pull=False,
            update_path=False,
            update_integrations=True,
            home=self.home,
        )
        self.assertTrue(res["check_only"])
        self.assertEqual(res["integraciones_actualizadas"], [])
        self.assertFalse((self.home / ".gemini" / "config").exists())
        self.assertFalse((self.home / ".claude" / "skills").exists())

    def test_primera_sincronizacion_es_nativa_y_segunda_es_idempotente(self) -> None:
        (self.home / ".gemini").mkdir()
        (self.home / ".config" / "opencode").mkdir(parents=True)
        (self.home / ".codex").mkdir()
        (self.home / ".claude").mkdir()

        res1 = install_agent_integration("antigravity", self.proj, home=self.home)
        self.assertFalse(res1["sin_cambios"])
        agy_root = Path(res1["install_dir"])
        self.assertTrue((agy_root / "plugin.json").is_file())
        self.assertTrue((agy_root / "skills" / "github-token-manager" / "SKILL.md").is_file())
        self.assertTrue((agy_root / "rules" / "AGENTS.md").is_file())

        # Regla de uso de gtm en Antigravity rules/AGENTS.md (sin obligación de gt/norma ni autoinstalación)
        rules_text = (agy_root / "rules" / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("`gtm`", rules_text)
        self.assertIn("no son obligatorias", rules_text)
        self.assertNotIn("gt update --install-missing", rules_text)
        self.assertNotIn("Prohibido sustituir", rules_text)

        # Segunda pasada idempotente
        res2 = install_agent_integration("antigravity", self.proj, home=self.home)
        self.assertTrue(res2["sin_cambios"])
        self.assertFalse(res2["actualizado"])

        # OpenCode / Codex / Claude Code usan SKILL.md sin obligación de gt/norma ni autoinstalación
        for agent in ("opencode", "codex", "claude-code"):
            first = install_agent_integration(agent, self.proj, home=self.home)
            self.assertFalse(first["sin_cambios"])
            skill_text = (Path(first["install_dir"]) / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("gtm", skill_text)
            self.assertIn("opcionales", skill_text)
            self.assertNotIn("gt update --install-missing", skill_text)
            self.assertNotIn("bootstrap --ecosystem", skill_text)
            self.assertNotIn("Prohibido sustituir", skill_text)
            second = install_agent_integration(agent, self.proj, home=self.home)
            self.assertTrue(second["sin_cambios"])

    def test_auto_sincronizar_detecta_version_nueva_en_disco_y_respeta_opt_out(self) -> None:
        dep_dir = self.proj / "src" / "github_token_manager"
        dep_dir.mkdir(parents=True)
        dep_file = dep_dir / "dependencias.py"
        dep_file.write_text('APP_VERSION: str = "9.8.7"\n', encoding="utf-8")
        self.assertEqual(read_version_from_disk(self.proj), "9.8.7")

        (self.home / ".gemini").mkdir()
        install_agent_integration("antigravity", self.proj, home=self.home)

        # Opt-out con GT_NO_AUTO_INTEGRATIONS y GTM_NO_AUTO_INTEGRATIONS
        dep_file.write_text('APP_VERSION: str = "9.9.0"\n', encoding="utf-8")
        for env_key in ("GT_NO_AUTO_INTEGRATIONS", "GTM_NO_AUTO_INTEGRATIONS"):
            with patch.dict(os.environ, {env_key: "1"}):
                skipped = auto_sincronizar_integraciones_si_desactualizadas(self.proj, home=self.home)
                self.assertTrue(skipped["omitido"])
                self.assertEqual(skipped["integraciones_actualizadas"], [])

        # Sin opt-out resincroniza y actualiza a 9.9.0
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GT_NO_AUTO_INTEGRATIONS", None)
            os.environ.pop("GTM_NO_AUTO_INTEGRATIONS", None)
            synced = auto_sincronizar_integraciones_si_desactualizadas(self.proj, home=self.home)
            self.assertFalse(synced["omitido"])
            self.assertEqual(synced["integraciones_actualizadas"], ["antigravity"])
            meta = json.loads(
                (self.home / ".gemini" / "config" / "plugins" / "github-token-manager" / "plugin.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(meta["version"], "9.9.0")

            # Segunda llamada sin cambios
            synced_again = auto_sincronizar_integraciones_si_desactualizadas(self.proj, home=self.home)
            self.assertEqual(synced_again["integraciones_actualizadas"], [])

        # Tolerancia a PermissionError
        with patch(
            "github_token_manager.infrastructure.agent_integrator.detect_agent_targets",
            side_effect=PermissionError("sin permiso"),
        ):
            safe = auto_sincronizar_integraciones_si_desactualizadas(self.proj, home=self.home)
            self.assertTrue(safe["omitido"])
            self.assertEqual(safe["motivo"], "entorno_restringido")

    def test_resincronizacion_post_pull_en_subproceso(self) -> None:
        (self.proj / ".git").mkdir()
        calls: list[list[str]] = []

        def fake_run(cmd, **kwargs):
            calls.append(list(cmd))
            if "pull" in cmd:
                return SimpleNamespace(returncode=0, stdout="Updating abc..def\nFast-forward\n", stderr="")
            if "github_token_manager" in cmd:
                self.assertEqual(kwargs["env"].get(SUBPROCESS_RESYNC_ENV), "1")
                return SimpleNamespace(
                    returncode=0,
                    stdout=json.dumps({
                        "schema": "gtm/v1",
                        "ok": True,
                        "data": {
                            "integrations": [{"agent": "antigravity", "sin_cambios": False}],
                            "integraciones_actualizadas": ["antigravity"],
                        },
                    }),
                    stderr="",
                )
            return SimpleNamespace(returncode=0, stdout="abc1234", stderr="")

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(SUBPROCESS_RESYNC_ENV, None)
            with patch("github_token_manager.infrastructure.updater.subprocess.run", side_effect=fake_run):
                with patch("github_token_manager.infrastructure.updater.detect_agent_targets", return_value=[]):
                    res = run_self_update(
                        self.proj,
                        check_only=False,
                        pull=True,
                        update_path=False,
                        update_integrations=True,
                        home=None,
                    )

        self.assertTrue(res["resincronizado_en_subproceso"])
        self.assertEqual(res["integraciones_actualizadas"], ["antigravity"])
        self.assertTrue(any("github_token_manager" in c for c in calls))

    def test_cli_y_doctor_invocan_auto_sync_segun_corresponda(self) -> None:
        auto_sync = MagicMock(return_value={
            "omitido": False,
            "integraciones": [{"agent": "antigravity", "installed": True, "up_to_date": True}],
            "integraciones_actualizadas": ["antigravity"],
        })
        doctor_uc = MagicMock()
        doctor_uc.execute.return_value = {"schema": "gtm/v1", "ok": True, "data": {"checks": []}}
        platform_uc = MagicMock()
        platform_uc.execute.return_value = {"schema": "gtm/v1", "ok": True, "data": {}}
        upd_uc = MagicMock()
        upd_uc.version_status.return_value = {"schema": "gtm/v1", "ok": True, "data": {}}
        upd_uc.update.return_value = {"schema": "gtm/v1", "ok": True, "data": {}}

        deps = {
            "stdout": io.StringIO(),
            "stderr": io.StringIO(),
            "doctor_use_case": doctor_uc,
            "platform_use_case": platform_uc,
            "self_update_use_case": upd_uc,
            "auto_sync_integrations_fn": auto_sync,
        }

        # version y update --check NO disparan auto_sync
        run(["version"], deps=deps)
        run(["update", "--check"], deps=deps)
        self.assertEqual(auto_sync.call_count, 0)

        # Comando normal SI dispara auto_sync silenciosamente
        run(["platform"], deps=deps)
        self.assertEqual(auto_sync.call_count, 1)

        # doctor SI dispara auto_sync y devuelve integraciones + integraciones_actualizadas
        out_doc = io.StringIO()
        deps["stdout"] = out_doc
        run(["doctor"], deps=deps)
        self.assertEqual(auto_sync.call_count, 2)
        payload = json.loads(out_doc.getvalue())
        self.assertEqual(payload["data"]["integraciones_actualizadas"], ["antigravity"])
        self.assertEqual(len(payload["data"]["integraciones"]), 1)

    def test_update_crea_backup_dual_automatico_antes_de_pull_y_no_en_check(self) -> None:
        (self.proj / ".git").mkdir()
        backup_calls: list[tuple[str, str]] = []

        def fake_backup(repo_dir: str, reason: str) -> dict:
            backup_calls.append((repo_dir, reason))
            return {
                "backed_up": True,
                "snapshot_id": "20261225T033000Z-001",
                "short": {"ok": True},
                "long": {"ok": True},
            }

        with patch(
            "github_token_manager.infrastructure.updater.subprocess.run",
            return_value=SimpleNamespace(returncode=0, stdout="Already up to date.", stderr=""),
        ):
            # En check_only NO se dispara backup
            chk = run_self_update(
                self.proj,
                check_only=True,
                pull=True,
                update_path=False,
                update_integrations=False,
                home=self.home,
                backup_fn=fake_backup,
            )
            self.assertEqual(len(backup_calls), 0)
            self.assertTrue(chk["backup"]["skipped"])

            # En update real SI se dispara backup automático antes del pull
            res = run_self_update(
                self.proj,
                check_only=False,
                pull=True,
                update_path=False,
                update_integrations=False,
                home=self.home,
                backup_fn=fake_backup,
            )
            self.assertEqual(len(backup_calls), 1)
            self.assertEqual(backup_calls[0][1], "gtm-update-pre-pull")
            self.assertTrue(res["backup"]["backed_up"])
            self.assertEqual(res["backup"]["snapshot_id"], "20261225T033000Z-001")

    def test_update_async_delega_en_gt_202_o_hace_fallback(self) -> None:
        accepted_resp = {
            "accepted": True,
            "status_code": 202,
            "modo": "asincrono_gt",
            "accion_agente": "FINALIZAR_TURNO",
            "polling_permitido": False,
            "job_id": "job-123",
            "correlacion": "gtm-update",
        }
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(SUBPROCESS_RESYNC_ENV, None)
            with patch(
                "github_token_manager.infrastructure.updater.submit_job_to_gt",
                return_value=accepted_resp,
            ) as mock_submit:
                res = run_self_update(
                    self.proj,
                    check_only=False,
                    pull=True,
                    update_path=False,
                    update_integrations=False,
                    home=self.home,
                    run_async=True,
                )
        mock_submit.assert_called_once()
        self.assertEqual(res["modo"], "asincrono_gt")
        self.assertEqual(res["accion_agente"], "FINALIZAR_TURNO")
        self.assertFalse(res["polling_permitido"])
        self.assertEqual(res["job_id"], "job-123")

        # Si gt no está disponible, hace fallback transparente local
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(SUBPROCESS_RESYNC_ENV, None)
            with patch(
                "github_token_manager.infrastructure.updater.submit_job_to_gt",
                return_value={"accepted": False, "status_code": None, "reason": "gt_no_disponible:URLError"},
            ):
                fallback = run_self_update(
                    self.proj,
                    check_only=False,
                    pull=False,
                    update_path=False,
                    update_integrations=False,
                    home=self.home,
                    run_async=True,
                )
        self.assertFalse(fallback["check_only"])
        self.assertEqual(fallback["version"], __version__)

    def test_resolve_project_root_prioriza_env_y_puntero(self) -> None:
        from github_token_manager.__main__ import resolve_project_root
        from github_token_manager.infrastructure.updater import save_repo_root_pointer

        cfg_dir = self.home / "gtm_cfg"
        repo_dir = self.home / "gtm_repo"
        repo_dir.mkdir(parents=True)
        (repo_dir / "pyproject.toml").write_text('[project]\nname = "github-token-manager"\n', encoding="utf-8")

        ptr = save_repo_root_pointer(repo_dir, config_dir=cfg_dir)
        self.assertIsNotNone(ptr)
        assert ptr is not None
        self.assertTrue(ptr.is_file())

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GTM_PROJECT_ROOT", None)
            self.assertEqual(resolve_project_root(config_dir=cfg_dir), repo_dir.resolve())

        env_repo = self.home / "gtm_env_repo"
        env_repo.mkdir(parents=True)
        with patch.dict(os.environ, {"GTM_PROJECT_ROOT": str(env_repo)}, clear=False):
            self.assertEqual(resolve_project_root(config_dir=cfg_dir), env_repo.resolve())

    def test_update_dirty_worktree_omite_pull_e_incluye_status_y_consejo(self) -> None:
        (self.proj / ".git").mkdir()
        called_cmds: list[list[str]] = []
        backup_calls: list[str] = []

        def fake_backup(repo_dir: str, reason: str) -> dict:
            backup_calls.append(reason)
            return {"backed_up": True, "snapshot_id": "20261226T104000Z-001"}

        def fake_run(cmd, **kwargs):
            called_cmds.append(list(cmd))
            if "status" in cmd and "--porcelain" in cmd:
                return SimpleNamespace(returncode=0, stdout=" M src/app.py\n?? nuevo.txt\n", stderr="")
            if "rev-parse" in cmd:
                return SimpleNamespace(returncode=0, stdout="abc1234\n", stderr="")
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        res = run_self_update(
            self.proj,
            check_only=False,
            pull=True,
            update_path=False,
            update_integrations=False,
            home=self.home,
            backup_fn=fake_backup,
            runner=fake_run,
        )
        self.assertEqual(backup_calls, ["gtm-update-pre-pull"])
        self.assertFalse(any("pull" in cmd for cmd in called_cmds))
        git_pull = res["git_pull"]
        self.assertFalse(git_pull["pulled"])
        self.assertTrue(git_pull["skipped"])
        self.assertEqual(git_pull["reason"], "dirty_worktree")
        self.assertEqual(git_pull["status"]["dirty"], True)
        self.assertEqual(git_pull["status"]["dirty_count"], 2)
        self.assertEqual(git_pull["status"]["sample_files"], ["src/app.py", "nuevo.txt"])
        self.assertIn("consejo", git_pull)

    def test_update_pull_failed_incluye_status_compacto_y_consejo(self) -> None:
        (self.proj / ".git").mkdir()

        def fake_run(cmd, **kwargs):
            if "status" in cmd and "--porcelain" in cmd:
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            if "pull" in cmd:
                return SimpleNamespace(returncode=1, stdout="", stderr="fatal: Not possible to fast-forward, aborting.")
            if "status" in cmd and "--branch" in cmd:
                return SimpleNamespace(returncode=0, stdout="## main...origin/main [ahead 1, behind 2]\n", stderr="")
            return SimpleNamespace(returncode=0, stdout="abc1234\n", stderr="")

        res = run_self_update(
            self.proj,
            check_only=False,
            pull=True,
            update_path=False,
            update_integrations=False,
            home=self.home,
            runner=fake_run,
        )
        git_pull = res["git_pull"]
        self.assertFalse(git_pull["pulled"])
        self.assertEqual(git_pull["reason"], "pull_failed")
        self.assertEqual(git_pull["status"]["branch"], "main...origin/main [ahead 1, behind 2]")
        self.assertFalse(git_pull["status"]["dirty"])
        self.assertIn("consejo", git_pull)


if __name__ == "__main__":
    unittest.main()
