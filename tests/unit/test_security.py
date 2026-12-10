# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas de seguridad, tokens de instalación (F2) y personalización."""

from __future__ import annotations

import io
import json
import shutil
import unittest
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from github_token_manager.application.use_cases import (
    CreateInstallationTokenUseCase,
    ExecWithSessionUseCase,
    GitCredentialUseCase,
    LoginUseCase,
    RevokeInstallationTokenUseCase,
    StartSessionUseCase,
    WhoAmIUseCase,
)
from github_token_manager.errors import UsageError
from github_token_manager.infrastructure.session_store import (
    FileInstallationTokenCache,
    FileSessionStore,
    ProjectBindingStore,
    normalize_profile,
)
from github_token_manager.infrastructure.storage import JsonFileConfigStore
from github_token_manager.infrastructure.tools import download_and_install
from github_token_manager.presentation.cli import run

_TMP_ROOT = Path(__file__).resolve().parents[2] / "tmp_tests"


class _FakeClock:
    def now(self) -> datetime:
        return datetime(2026, 12, 4, 3, 0, 0, tzinfo=timezone.utc)


class _FakeConfigStore:
    def __init__(self, oauth_client_id: str | None = None) -> None:
        self._oauth = oauth_client_id

    def load(self, path: str | None = None) -> dict:
        data = {"app_id": "12345", "private_key_path": "/tmp/key.pem"}
        if self._oauth:
            data["oauth_client_id"] = self._oauth
        return data


class _FakeKeyProvider:
    def load(self, path: str) -> bytes:
        return b"-----BEGIN PRIVATE KEY-----\nSECRETO_PEM\n-----END PRIVATE KEY-----\n"


class _FakeSigner:
    def sign_app_jwt(self, app_id: str, private_key_pem: bytes, now: datetime) -> str:
        return "jwt-secreto-de-prueba"


class _FakeGitHubF2:
    def __init__(self) -> None:
        self.last_call: dict = {}

    def get_user(self, token: str) -> dict:
        return {"login": "ydalgo", "type": "User"}

    def create_installation_token(
        self,
        jwt: str,
        installation_id: int,
        repositories: list[str] | None = None,
        permissions: dict[str, str] | None = None,
    ) -> dict:
        self.last_call = {
            "jwt": jwt,
            "installation_id": installation_id,
            "repositories": repositories,
            "permissions": permissions,
        }
        return {
            "token": "ghs_INSTALACION_SECRETO_999",
            "expires_at": "2026-12-04T04:00:00Z",
            "permissions": permissions or {"contents": "write"},
            "repositories": [{"name": r} for r in (repositories or [])],
        }


class _MemorySessionStore:
    def __init__(self, initial: str | None = None) -> None:
        self.token = initial

    def save(self, token: str) -> None:
        self.token = token

    def load(self) -> str | None:
        return self.token

    def clear(self) -> None:
        self.token = None


class SecurityAndF2Test(unittest.TestCase):
    def setUp(self) -> None:
        _TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.dir = _TMP_ROOT / f"sec_{uuid4().hex}"
        self.dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_installation_token_acotado_no_filtra_secreto_en_json(self) -> None:
        api = _FakeGitHubF2()
        store = _MemorySessionStore()
        uc = CreateInstallationTokenUseCase(
            config_store=_FakeConfigStore(),
            key_provider=_FakeKeyProvider(),
            token_signer=_FakeSigner(),
            clock=_FakeClock(),
            github_api=api,
            session_store=store,
        )
        out = io.StringIO()
        code = run(
            [
                "app",
                "token",
                "--installation-id",
                "77",
                "--repo",
                "GitHub-Token-Manager",
                "--perm",
                "contents=write",
                "--save-session",
            ],
            deps={
                "token_signer": _FakeSigner(),
                "config_store": _FakeConfigStore(),
                "app_token_use_case": uc,
                "stdout": out,
                "stderr": io.StringIO(),
            },
        )
        self.assertEqual(code, 0)
        raw_out = out.getvalue()
        self.assertNotIn("ghs_INSTALACION_SECRETO_999", raw_out)
        self.assertNotIn("jwt-secreto-de-prueba", raw_out)
        self.assertNotIn("SECRETO_PEM", raw_out)
        payload = json.loads(raw_out)
        self.assertEqual(payload["data"]["installation_id"], 77)
        self.assertEqual(payload["data"]["repositories"], ["GitHub-Token-Manager"])
        self.assertEqual(payload["data"]["permissions"], {"contents": "write"})
        self.assertTrue(payload["data"]["saved_to_session"])
        self.assertEqual(store.load(), "ghs_INSTALACION_SECRETO_999")

    def test_exec_solo_inyecta_config_git_para_binario_git(self) -> None:
        store = _MemorySessionStore("tok-solo-entorno")
        captured: dict = {}

        class _Done:
            returncode = 0

        def _runner(cmd, env=None):
            captured["cmd"] = cmd
            captured["env"] = env
            return _Done()

        uc = ExecWithSessionUseCase(store)
        uc.execute(["gh", "repo", "list"], runner=_runner, base_env={})
        self.assertEqual(captured["env"]["GH_TOKEN"], "tok-solo-entorno")
        self.assertEqual(captured["env"]["GITHUB_TOKEN"], "tok-solo-entorno")
        self.assertNotIn("GIT_CONFIG_COUNT", captured["env"])
        self.assertNotIn("tok-solo-entorno", " ".join(captured["cmd"]))

    def test_config_json_admite_oauth_client_id_para_cualquier_proyecto(self) -> None:
        cfg_file = self.dir / "config.json"
        cfg_file.write_text(
            json.dumps({
                "app_id": "999",
                "private_key_path": "/tmp/a.pem",
                "oauth_client_id": "Ov23liPersonalizado",
            }),
            encoding="utf-8",
        )
        loaded = JsonFileConfigStore(str(self.dir)).load()
        self.assertEqual(loaded["oauth_client_id"], "Ov23liPersonalizado")

        seen_clients: list[str] = []

        class _Flow:
            def request_device_code(self, client_id: str, scope: str = "") -> dict:
                seen_clients.append(client_id)
                return {
                    "device_code": "dc",
                    "user_code": "1234-5678",
                    "verification_uri": "https://github.com/login/device",
                    "expires_in": 900,
                    "interval": 1,
                }

            def poll_access_token(self, client_id: str, device_code: str) -> dict:
                return {"access_token": "tok-custom"}

        store = _MemorySessionStore()
        login_uc = LoginUseCase(_Flow(), notify=lambda m: None, sleep=lambda s: None, session_store=store)
        start_uc = StartSessionUseCase(
            store,
            login_uc,
            WhoAmIUseCase(_FakeGitHubF2()),
            config_store=JsonFileConfigStore(str(self.dir)),
        )
        res = start_uc.execute()
        self.assertTrue(res["ok"])
        self.assertEqual(seen_clients, ["Ov23liPersonalizado"])

    def test_cache_renovacion_y_revocacion_f2(self) -> None:
        class _CountingGitHub(_FakeGitHubF2):
            def __init__(self) -> None:
                super().__init__()
                self.created = 0
                self.revoked: list[str] = []

            def create_installation_token(self, jwt, installation_id, repositories=None, permissions=None) -> dict:
                self.created += 1
                res = super().create_installation_token(jwt, installation_id, repositories, permissions)
                res["token"] = f"ghs_tok_{self.created}"
                return res

            def revoke_installation_token(self, token: str) -> None:
                self.revoked.append(token)

        api = _CountingGitHub()
        cache = FileInstallationTokenCache(str(self.dir))
        store = _MemorySessionStore()
        uc = CreateInstallationTokenUseCase(
            config_store=_FakeConfigStore(),
            key_provider=_FakeKeyProvider(),
            token_signer=_FakeSigner(),
            clock=_FakeClock(),
            github_api=api,
            session_store=store,
            token_cache=cache,
        )
        # 1. Primera llamada solicita a GitHub y guarda en caché.
        r1 = uc.execute(77, repositories=["repo-a"], permissions={"contents": "write"}, save_session=True)
        self.assertFalse(r1["data"]["cached"])
        self.assertEqual(api.created, 1)

        # 2. Segunda llamada reutiliza caché sin llamar a GitHub.
        r2 = uc.execute(77, repositories=["repo-a"], permissions={"contents": "write"}, save_session=True)
        self.assertTrue(r2["data"]["cached"])
        self.assertEqual(api.created, 1)

        # 3. Revocación llama a DELETE y limpia caché + sesión.
        revoke_uc = RevokeInstallationTokenUseCase(api, cache, store)
        out = io.StringIO()
        code = run(["app", "revoke"], deps={"app_revoke_use_case": revoke_uc, "stdout": out, "stderr": io.StringIO()})
        self.assertEqual(code, 0)
        self.assertEqual(api.revoked, ["ghs_tok_1"])
        self.assertIsNone(cache.load_entry())
        self.assertIsNone(store.load())

    def test_perfiles_aislan_sesion_y_config(self) -> None:
        s_default = FileSessionStore(str(self.dir), profile="default")
        s_work = FileSessionStore(str(self.dir), profile="trabajo")
        s_default.save("tok-personal")
        s_work.save("tok-trabajo")
        self.assertEqual(s_default.load(), "tok-personal")
        self.assertEqual(s_work.load(), "tok-trabajo")

        (self.dir / "config_trabajo.json").write_text(
            json.dumps({"app_id": "555", "private_key_path": "/tmp/w.pem"}),
            encoding="utf-8",
        )
        cfg = JsonFileConfigStore(str(self.dir), profile="trabajo").load()
        self.assertEqual(cfg["app_id"], "555")

    def test_bind_asocia_carpeta_y_resuelve_desde_subdirectorio(self) -> None:
        binding_store = ProjectBindingStore(str(self.dir))
        repo_dir = self.dir / "mi_proyecto"
        sub_dir = repo_dir / "src" / "modulo"
        sub_dir.mkdir(parents=True)

        out = io.StringIO()
        code = run(
            ["bind", "trabajo", "--dir", str(repo_dir)],
            deps={"binding_store": binding_store, "stdout": out, "stderr": io.StringIO()},
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["data"]["profile"], "trabajo")
        self.assertEqual(binding_store.resolve_profile(sub_dir), "trabajo")

        out_list = io.StringIO()
        self.assertEqual(run(["bindings"], deps={"binding_store": binding_store, "stdout": out_list, "stderr": io.StringIO()}), 0)
        self.assertEqual(len(json.loads(out_list.getvalue())["data"]["bindings"]), 1)

        out_un = io.StringIO()
        self.assertEqual(
            run(["unbind", "--dir", str(repo_dir)], deps={"binding_store": binding_store, "stdout": out_un, "stderr": io.StringIO()}),
            0,
        )
        self.assertTrue(json.loads(out_un.getvalue())["data"]["unbound"])
        self.assertIsNone(binding_store.resolve_profile(sub_dir))

    def test_auditoria_seguridad_perfiles_hosts_y_urls(self) -> None:
        import os

        # 1. Perfiles rechazan path traversal e inyecciones.
        for bad in ("../otro", "a/b", "a\\b", "perfil con espacios", "ñandú"):
            with self.assertRaises(UsageError):
                normalize_profile(bad)

        # 2. Descargas rechazan protocolos inseguros (HTTP remoto, file://, ftp://).
        for bad_url in ("http://ejemplo.com/a.zip", "file:///C:/Windows/win.ini", "ftp://ejemplo.com/a.zip"):
            with self.assertRaises(UsageError):
                download_and_install(bad_url, "0" * 64, self.dir)

        # 3. git-credential nunca entrega el token a hosts o protocolos ajenos a https://github.com.
        uc = GitCredentialUseCase(_MemorySessionStore("tok-secreto"))
        for attrs in (
            {"protocol": "http", "host": "github.com"},
            {"protocol": "https", "host": "evil-github.com"},
            {"protocol": "https", "host": "github.com.attacker.tld"},
            {"protocol": "https", "host": "gitlab.com"},
        ):
            self.assertIsNone(uc.execute("get", attrs))

        # 4. Caché F2 en Windows no almacena el token en texto plano.
        cache = FileInstallationTokenCache(str(self.dir))
        cache.save_entry({"token": "ghs_SECRETO_EN_CACHE", "expires_at": "2099-01-01T00:00:00Z"})
        if os.name == "nt":
            raw = (self.dir / "app_token_cache.dat").read_bytes()
            self.assertNotIn(b"ghs_SECRETO_EN_CACHE", raw)

    def test_auditoria_backup_setup_sin_secretos_ni_traversal(self) -> None:
        from github_token_manager.application.use_cases import BackupUseCase
        from github_token_manager.infrastructure.app_manifest import save_manifest_credentials
        from github_token_manager.infrastructure.backup_store import GitBackupManager
        import subprocess

        # 1. save_manifest_credentials no devuelve la clave PEM en el payload
        pem_secret = "-----BEGIN PRIVATE KEY-----\nSECRETO_MANIFEST_PEM\n-----END PRIVATE KEY-----"
        saved = save_manifest_credentials({"id": 777, "slug": "sec-app", "pem": pem_secret}, self.dir, profile="sec")
        self.assertNotIn("SECRETO_MANIFEST_PEM", json.dumps(saved))

        # 2. BackupUseCase.status / stats / restore no filtran tokens de sesión en JSON
        repo = self.dir / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-b", "main"], cwd=repo, capture_output=True, check=True)
        subprocess.run(["git", "config", "user.name", "Sec"], cwd=repo, capture_output=True, check=True)
        subprocess.run(["git", "config", "user.email", "sec@example.com"], cwd=repo, capture_output=True, check=True)
        (repo / "ok.txt").write_text("hola\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True, check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=repo, capture_output=True, check=True)

        mgr = GitBackupManager(self.dir / "datos", self.dir / "cfg", profile="sec")
        snap = mgr.ensure_backup_before_destructive(str(repo), "audit")["snapshot_id"]
        uc = BackupUseCase(mgr, session_store=_MemorySessionStore("gho_TOKEN_ULTRA_SECRETO"))
        out = json.dumps({"status": uc.status(str(repo)), "stats": uc.stats(str(repo))})
        self.assertNotIn("gho_TOKEN_ULTRA_SECRETO", out)

        # 3. restore_snapshot rechaza rutas con path traversal
        with self.assertRaises(UsageError):
            mgr.restore_snapshot(snap, path="../../etc/passwd", target_dir=str(self.dir / "out"), repo_dir=str(repo))

    def test_app_token_normaliza_owner_repo_a_solo_nombre(self) -> None:
        gh = _FakeGitHubF2()
        uc = CreateInstallationTokenUseCase(
            _FakeConfigStore(),
            _FakeKeyProvider(),
            _FakeSigner(),
            _FakeClock(),
            gh,
        )
        res = uc.execute(188899581, repositories=["Ydalgo/Norma", "https://github.com/Ydalgo/Demo.git"])
        self.assertTrue(res["ok"])
        self.assertEqual(gh.last_call["repositories"], ["Norma", "Demo"])


if __name__ == "__main__":
    unittest.main()
