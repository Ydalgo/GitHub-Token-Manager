# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas unitarias y funcionales locales del sistema de respaldo append-only (ADR-0007)."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from github_token_manager.application.use_cases import (
    BackupUseCase,
    ExecWithSessionUseCase,
    LoginUseCase,
    SetupUseCase,
    StartSessionUseCase,
)
from github_token_manager.domain.backup_policy import (
    OAUTH_FULL_ACCOUNT_WARNING,
    is_destructive_command,
    requires_explicit_confirmation,
)
from github_token_manager.errors import NetworkError, UsageError
from github_token_manager.infrastructure.app_manifest import build_app_manifest, save_manifest_credentials
from github_token_manager.infrastructure.backup_store import GitBackupManager
from github_token_manager.presentation.cli import run as run_cli


class _MemSessionStore:
    def __init__(self, token: str | None = "tok-test") -> None:
        self._token = token

    def save(self, token: str) -> None:
        self._token = token

    def load(self) -> str | None:
        return self._token

    def clear(self) -> None:
        self._token = None


class _FakeOAuth:
    def request_device_code(self, client_id: str, scope: str = "") -> dict:
        return {
            "device_code": "dev",
            "user_code": "ABCD-1234",
            "verification_uri": "https://github.com/login/device",
            "expires_in": 600,
            "interval": 5,
        }

    def poll_access_token(self, client_id: str, device_code: str) -> dict:
        return {"access_token": "gho_fake_token"}


class _FakeWhoAmI:
    def execute(self, token: str) -> dict:
        return {"schema": "gtm/v1", "ok": True, "data": {"login": "tester"}}


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, check=True)


def _init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-b", "main")
    _git(path, "config", "user.name", "Tester")
    _git(path, "config", "user.email", "tester@example.com")


class BackupPolicyTest(unittest.TestCase):
    def test_detecta_comandos_destructivos_y_seguros(self) -> None:
        for cmd in (
            ["git", "push", "--force", "origin", "main"],
            ["git", "push", "-f", "origin", "main"],
            ["git", "push", "origin", ":rama-vieja"],
            ["git", "push", "origin", "+main:main"],
            ["git", "reset", "--hard", "HEAD~1"],
            ["git", "clean", "-fd"],
            ["git", "branch", "-D", "feature"],
            ["gh", "repo", "delete", "Ydalgo/Demo", "--yes"],
            ["gh", "api", "-X", "DELETE", "/repos/a/b"],
        ):
            flag, reason = is_destructive_command(cmd)
            self.assertTrue(flag, f"Debió detectar como destructivo: {cmd}")
            self.assertIsNotNone(reason)

        for safe in (
            ["git", "status"],
            ["git", "push", "origin", "main"],
            ["git", "log", "-n", "5"],
            ["gh", "pr", "list"],
        ):
            flag, _ = is_destructive_command(safe)
            self.assertFalse(flag, f"No debió marcar como destructivo: {safe}")

    def test_oauth_emite_aviso_de_riesgo_y_recomendacion_github_app(self) -> None:
        notices: list[str] = []
        store = _MemSessionStore(token=None)
        login_uc = LoginUseCase(_FakeOAuth(), notify=notices.append, sleep=lambda _: None, session_store=store)
        start_uc = StartSessionUseCase(store, login_uc, _FakeWhoAmI())

        res = start_uc.execute(client_id="cid-1")
        self.assertTrue(any("TODA tu cuenta" in msg for msg in notices))
        self.assertEqual(res["data"]["warning"], OAUTH_FULL_ACCOUNT_WARNING)
        self.assertIn("GitHub App", res["data"]["recommended_auth"])


class GitBackupManagerTest(unittest.TestCase):
    def test_doble_copia_append_only_mismo_segundo_y_recuperacion_parcial_e_inmutable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "proyecto"
            _init_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "app.py").write_text("linea = 'v1'\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "v1")

            fixed_now = datetime(2026, 12, 4, 12, 0, 0, tzinfo=timezone.utc)
            mgr = GitBackupManager(root / "datos", root / "cfg", profile="default", now_fn=lambda: fixed_now)

            # Respaldo 1 en t=0s
            r1 = mgr.ensure_backup_before_destructive(str(repo), "test v1")
            self.assertTrue(r1["backed_up"])
            snap1 = r1["snapshot_id"]

            # Modificamos la MISMA línea en el mismo segundo (t=0s) -> debe coexistir
            (repo / "src" / "app.py").write_text("linea = 'v2'\n", encoding="utf-8")
            _git(repo, "commit", "-am", "v2")
            r2 = mgr.ensure_backup_before_destructive(str(repo), "test v2")
            snap2 = r2["snapshot_id"]
            self.assertNotEqual(snap1, snap2)

            # El agente destruye/sustituye el fichero
            (repo / "src" / "app.py").write_text("CORRUPTO\n", encoding="utf-8")

            # Recuperación parcial de snap1 (v1) sobre el repo actual
            restored = mgr.restore_snapshot(snap1, path="src/app.py", repo_dir=str(repo))
            self.assertTrue(restored["restored"])
            self.assertTrue(restored["snapshot_preserved"])
            self.assertEqual((repo / "src" / "app.py").read_text(encoding="utf-8"), "linea = 'v1'\n")

            # Verificar que snap1 y snap2 siguen intactos tras recuperar
            listed = mgr.list_snapshots(repo_dir=str(repo), tier="short")
            ids = {item["snapshot_id"] for item in listed["snapshots"]}
            self.assertIn(snap1, ids)
            self.assertIn(snap2, ids)

            # Recuperación completa en un directorio separado
            full_target = root / "rescate_completo"
            full_res = mgr.restore_snapshot(snap2, target_dir=str(full_target), repo_dir=str(repo))
            self.assertEqual(full_res["mode"], "full_local")
            self.assertEqual((full_target / "src" / "app.py").read_text(encoding="utf-8"), "linea = 'v2'\n")

    def test_desactivar_copias_emite_avisos_obligatorios_y_caducidad_selectiva(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "proyecto"
            _init_repo(repo)
            (repo / "a.txt").write_text("uno\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")

            clock = [datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)]
            mgr = GitBackupManager(root / "datos", root / "cfg", profile="default", now_fn=lambda: clock[0])
            s1 = mgr.ensure_backup_before_destructive(str(repo), "inicial")["snapshot_id"]

            # Avanzamos 10 días: short (TTL 7d) debería caducar s1 cuando haya s2; long (TTL 45d) NO
            clock[0] = clock[0] + timedelta(days=10)
            (repo / "a.txt").write_text("dos\n", encoding="utf-8")
            _git(repo, "commit", "-am", "segundo")
            s2 = mgr.ensure_backup_before_destructive(str(repo), "segundo")["snapshot_id"]

            short_ids = {i["snapshot_id"] for i in mgr.list_snapshots(str(repo), tier="short")["snapshots"]}
            long_ids = {i["snapshot_id"] for i in mgr.list_snapshots(str(repo), tier="long")["snapshots"]}
            self.assertNotIn(s1, short_ids)
            self.assertIn(s2, short_ids)
            self.assertIn(s1, long_ids)
            self.assertIn(s2, long_ids)

            # Desactivar copia corta y luego ambas emite avisos en config y stats
            cfg1 = mgr.configure(short_enabled=False)
            self.assertTrue(any(w["code"] == "SHORT_BACKUP_DISABLED" for w in cfg1["warnings"]))
            cfg2 = mgr.configure(long_enabled=False)
            self.assertTrue(any(w["code"] == "ALL_BACKUPS_DISABLED" for w in cfg2["warnings"]))
            stats = mgr.stats(str(repo))
            self.assertTrue(any(w["code"] == "ALL_BACKUPS_DISABLED" for w in stats["warnings"]))

    def test_exec_aborta_comando_destructivo_si_respaldo_remoto_falla_y_cli_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "proyecto"
            _init_repo(repo)
            (repo / "f.txt").write_text("ok\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")
            _git(repo, "remote", "add", "origin", str(root / "remoto_inexistente.git"))

            mgr = GitBackupManager(root / "datos", root / "cfg", profile="default")
            exec_uc = ExecWithSessionUseCase(_MemSessionStore(), backup_manager=mgr)
            called = []

            def fake_runner(cmd, env=None):
                called.append(cmd)
                return subprocess.CompletedProcess(cmd, 0)

            with self.assertRaises(NetworkError):
                exec_uc.execute(
                    ["git", "push", "--force", "origin", "feature"],
                    runner=fake_runner,
                    repo_dir=str(repo),
                )
            self.assertEqual(called, [])

            # Probar CLI `gtm backup stats`
            import io

            out = io.StringIO()
            code = run_cli(
                ["backup", "stats", "--repo-dir", str(repo)],
                deps={"backup_use_case": BackupUseCase(mgr), "stdout": out, "stderr": io.StringIO()},
            )
            self.assertEqual(code, 0)
            self.assertIn('"short"', out.getvalue())

    def test_mejoras_confirmacion_cuota_hooks_y_setup_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "proyecto"
            _init_repo(repo)
            (repo / "f.txt").write_text("ok\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")

            mgr = GitBackupManager(root / "datos", root / "cfg", profile="default")

            # 3. Confirmación explícita obligatoria para gh repo delete
            exec_uc = ExecWithSessionUseCase(_MemSessionStore(), backup_manager=mgr)
            flag_crit, _ = requires_explicit_confirmation(["gh", "repo", "delete", "Ydalgo/Demo"])
            self.assertTrue(flag_crit)
            with self.assertRaises(UsageError) as ctx:
                exec_uc.execute(["gh", "repo", "delete", "Ydalgo/Demo"], repo_dir=str(repo))
            self.assertEqual(ctx.exception.code, "CONFIRMATION_REQUIRED")

            # 4. Cuota de disco y free_disk_bytes en stats
            cfg = mgr.configure(max_size_mb=512)
            self.assertEqual(cfg["max_size_mb"], 512)
            stats = mgr.stats(str(repo))
            self.assertIn("free_disk_bytes", stats)
            self.assertEqual(stats["max_size_mb"], 512)

            # 5. Hooks locales opcionales
            inst = mgr.install_hooks(str(repo))
            self.assertTrue(inst["installed"])
            hook_file = repo / ".git" / "hooks" / "pre-push"
            self.assertTrue(hook_file.is_file())
            uninst = mgr.uninstall_hooks(str(repo))
            self.assertTrue(uninst["uninstalled"])
            self.assertFalse(hook_file.exists())

            # 2. Setup sin fricción + App Manifest
            manifest = build_app_manifest("mi-app", "http://127.0.0.1:9999/callback")
            self.assertEqual(manifest["default_permissions"]["contents"], "write")
            saved = save_manifest_credentials(
                {"id": 12345, "slug": "mi-app", "pem": "-----BEGIN PRIVATE KEY-----\nFAKE-PEM\n-----END PRIVATE KEY-----"},
                root / "cfg",
                profile="demo",
            )
            self.assertTrue(saved["configured"])
            setup_uc = SetupUseCase(
                root / "cfg",
                "demo",
                manifest_wizard=lambda name, cdir, prof: saved,
                backup_manager=mgr,
            )
            res = setup_uc.execute(manifest=True, app_name="mi-app", short_enabled=True, long_enabled=True)
            self.assertEqual(res["data"]["app_setup"]["app_id"], "12345")


if __name__ == "__main__":
    unittest.main()
