# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas del contrato unificado de ciclo de vida global para gtm."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from github_token_manager.infrastructure.agent_integrator import (
    auto_sincronizar_integraciones_si_desactualizadas,
    install_agent_integration,
)
from github_token_manager.infrastructure.platform import (
    PlatformSystemInfoProvider,
    load_user_config,
    resolve_project_root,
    save_user_config,
)
from github_token_manager.infrastructure.updater import (
    SUBPROCESS_RESYNC_ENV,
    auto_update_if_due,
    get_installation_info,
    run_lifecycle_setup,
    run_self_update,
    run_uninstall,
)


class UnifiedLifecycleContractTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.home = self.root / "home"
        self.home.mkdir(parents=True)
        self.cfg_dir = self.root / "cfg"
        self.data_dir = self.root / "data"
        self.data_dir.mkdir(parents=True)
        self.repo = self.root / "repo"
        (self.repo / "src" / "github_token_manager").mkdir(parents=True)
        (self.repo / "pyproject.toml").write_text(
            '[project]\nname = "github-token-manager"\nversion = "0.3.1"\n',
            encoding="utf-8",
        )
        (self.repo / "src" / "github_token_manager" / "__init__.py").write_text(
            '__version__ = "0.3.1"\n',
            encoding="utf-8",
        )
        (self.repo / ".git").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_puntero_project_root_y_rutas_usuario(self) -> None:
        env = {
            "GTM_CONFIG_DIR": str(self.cfg_dir),
            "GTM_USER_DATA_DIR": str(self.data_dir),
        }
        with patch.dict(os.environ, env, clear=False):
            os.environ.pop("GTM_PROJECT_ROOT", None)
            info = PlatformSystemInfoProvider().get()
            self.assertEqual(Path(info.config_dir), self.cfg_dir.resolve())
            self.assertEqual(Path(info.data_dir), self.data_dir.resolve())
            self.assertNotEqual(info.config_dir, info.data_dir)

            # Guardar y leer project_root en config.json preservando claves existentes
            save_user_config({"app_id": "12345", "project_root": str(self.repo)})
            cfg = load_user_config()
            self.assertEqual(cfg["app_id"], "12345")
            self.assertEqual(cfg["project_root"], str(self.repo))
            self.assertEqual(resolve_project_root(), self.repo.resolve())

            # GTM_PROJECT_ROOT tiene prioridad sobre config.json
            override_repo = self.root / "override_repo"
            override_repo.mkdir()
            with patch.dict(os.environ, {"GTM_PROJECT_ROOT": str(override_repo)}, clear=False):
                self.assertEqual(resolve_project_root(), override_repo.resolve())

    def test_ciclo_vida_global_setup_update_doctor_uninstall(self) -> None:
        (self.home / ".gemini").mkdir(parents=True)
        (self.data_dir / "backups.txt").write_text("respaldo", encoding="utf-8")
        commands: list[list[str]] = []

        def fake_runner(cmd, **kwargs):
            del kwargs
            commands.append(list(cmd))
            if "pull" in cmd:
                return SimpleNamespace(returncode=0, stdout="Updating abc..def\nFast-forward\n", stderr="")
            return SimpleNamespace(returncode=0, stdout="ok", stderr="")

        # 1. setup: puntero + pip install no-editable + integracion
        setup_res = run_lifecycle_setup(
            self.repo,
            config_dir=self.cfg_dir,
            install_package=True,
            update_integrations=True,
            home=self.home,
            runner=fake_runner,
        )
        self.assertEqual(load_user_config(self.cfg_dir)["project_root"], str(self.repo.resolve()))
        pip_install_cmds = [c for c in commands if "pip" in c and "install" in c]
        self.assertEqual(len(pip_install_cmds), 1)
        self.assertIn("--no-build-isolation", pip_install_cmds[0])
        self.assertIn("--no-deps", pip_install_cmds[0])
        self.assertNotIn("-e", pip_install_cmds[0])
        self.assertTrue(any(i["agent"] == "antigravity" for i in setup_res["integrations"]))

        # 2. update: git pull + reinstala wheel no-editable
        commands.clear()
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(SUBPROCESS_RESYNC_ENV, None)
            upd = run_self_update(
                self.repo,
                check_only=False,
                pull=True,
                update_path=False,
                update_integrations=False,
                home=self.home,
                reinstall=True,
                config_dir=self.cfg_dir,
                runner=fake_runner,
            )
        self.assertTrue(upd["global_install"]["reinstalled"])
        self.assertNotIn("-e", upd["global_install"]["command"])

        # 2b. update --no-reinstall: omite pip
        commands.clear()
        upd_no = run_self_update(
            self.repo,
            check_only=False,
            pull=True,
            update_path=False,
            update_integrations=False,
            home=self.home,
            reinstall=False,
            config_dir=self.cfg_dir,
            runner=fake_runner,
        )
        self.assertTrue(upd_no["global_install"]["skipped"])
        self.assertFalse(any("pip" in c for c in commands))

        # 3. doctor (bloque instalacion)
        inst = get_installation_info(self.repo, config_dir=self.cfg_dir)
        self.assertIn(inst["modo"], ("global_no_editable", "editable_o_fuente"))
        self.assertTrue(inst["project_root_valido"])
        self.assertEqual(Path(inst["config_usuario"]), self.cfg_dir.resolve() / "config.json")

        # 4. uninstall --dry-run: no borra nada ni ejecuta pip uninstall
        commands.clear()
        dry = run_uninstall(
            config_dir=self.cfg_dir,
            data_dir=self.data_dir,
            dry_run=True,
            purge=False,
            home=self.home,
            runner=fake_runner,
        )
        self.assertTrue(dry["dry_run"])
        self.assertTrue((self.cfg_dir / "config.json").is_file())
        self.assertTrue((self.data_dir / "backups.txt").is_file())
        self.assertFalse(any("uninstall" in c for c in commands))

        # 5. uninstall (sin --purge): borra integracion + config.json + pip uninstall; preserva datos
        commands.clear()
        uninst = run_uninstall(
            config_dir=self.cfg_dir,
            data_dir=self.data_dir,
            dry_run=False,
            purge=False,
            home=self.home,
            runner=fake_runner,
        )
        self.assertFalse((self.cfg_dir / "config.json").exists())
        self.assertTrue((self.data_dir / "backups.txt").is_file())
        self.assertTrue(uninst["data_preserved"])
        self.assertTrue(any("pip" in c and "uninstall" in c for c in commands))

        # 6. uninstall --purge: elimina tambien datos
        purged = run_uninstall(
            config_dir=self.cfg_dir,
            data_dir=self.data_dir,
            dry_run=False,
            purge=True,
            keep_package=True,
            home=self.home,
            runner=fake_runner,
        )
        self.assertTrue(purged["data_purged"])
        self.assertFalse(self.data_dir.exists())

    def test_auto_update_ttl_24h(self) -> None:
        calls: list[list[str]] = []

        def fake_runner(cmd, **kwargs):
            del kwargs
            calls.append(list(cmd))
            if "fetch" in cmd:
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            if "rev-list" in cmd:
                return SimpleNamespace(returncode=0, stdout="2\n", stderr="")
            if "pull" in cmd:
                return SimpleNamespace(returncode=0, stdout="Updating a..b\n", stderr="")
            return SimpleNamespace(returncode=0, stdout="ok", stderr="")

        # Sin timestamp previo -> comprueba remoto y guarda ultimo_auto_update
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GTM_NO_AUTO_UPDATE", None)
            first = auto_update_if_due(
                self.repo,
                config_dir=self.cfg_dir,
                ttl_s=86400,
                home=self.home,
                runner=fake_runner,
            )
        self.assertEqual(first["estado"], "actualizado")
        self.assertIn("ultimo_auto_update", load_user_config(self.cfg_dir))
        self.assertTrue(any("pull" in c for c in calls))
        self.assertTrue(any("pip" in c and "install" in c for c in calls))

        # Llamada inmediata -> omitido_ttl con 0 llamadas a git/pip
        calls.clear()
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GTM_NO_AUTO_UPDATE", None)
            second = auto_update_if_due(
                self.repo,
                config_dir=self.cfg_dir,
                ttl_s=86400,
                home=self.home,
                runner=fake_runner,
            )
        self.assertEqual(second["estado"], "omitido_ttl")
        self.assertEqual(len(calls), 0)

        # Timestamp >24 h + commits pendientes -> git pull + pip install no-editable
        old_ts = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
        save_user_config({"ultimo_auto_update": old_ts}, config_dir=self.cfg_dir)
        calls.clear()
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GTM_NO_AUTO_UPDATE", None)
            third = auto_update_if_due(
                self.repo,
                config_dir=self.cfg_dir,
                ttl_s=86400,
                home=self.home,
                runner=fake_runner,
            )
        self.assertEqual(third["estado"], "actualizado")
        self.assertTrue(any("pull" in c for c in calls))
        self.assertTrue(any("pip" in c and "install" in c for c in calls))

        # GTM_NO_AUTO_UPDATE=1 -> desactivado con 0 llamadas
        calls.clear()
        with patch.dict(os.environ, {"GTM_NO_AUTO_UPDATE": "1"}, clear=False):
            disabled = auto_update_if_due(
                self.repo,
                config_dir=self.cfg_dir,
                ttl_s=0,
                home=self.home,
                runner=fake_runner,
            )
        self.assertEqual(disabled["estado"], "desactivado")
        self.assertEqual(len(calls), 0)

    def test_independencia_y_plantillas_idempotente(self) -> None:
        (self.home / ".gemini").mkdir(parents=True)
        first = install_agent_integration("antigravity", self.repo, home=self.home)
        self.assertFalse(first["sin_cambios"])
        rules_text = (Path(first["install_dir"]) / "rules" / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("no son obligatorias", rules_text)
        self.assertNotIn("gt update --install-missing", rules_text)

        # Auto-sync idempotente
        sync = auto_sincronizar_integraciones_si_desactualizadas(self.repo, home=self.home)
        self.assertFalse(sync["omitido"])
        self.assertEqual(sync["integraciones_actualizadas"], [])


if __name__ == "__main__":
    unittest.main()
