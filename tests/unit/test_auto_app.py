# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas de inferencia de repositorio, presets de permisos y auto-aprovisionamiento F2."""

from __future__ import annotations

import io
import json
import unittest
from datetime import datetime, timedelta, timezone

from github_token_manager.application.use_cases import (
    CreateInstallationTokenUseCase,
    ExecWithSessionUseCase,
    ShipUseCase,
)
from github_token_manager.domain.github_command import (
    extract_git_workdir,
    find_forbidden_git_status_files,
    infer_permissions_from_command,
    infer_repo_from_command,
    parse_github_repo_slug,
    resolve_permission_preset,
)
from github_token_manager.errors import UsageError
from github_token_manager.presentation.cli import run


class _FakeConfigStore:
    def __init__(self, cfg: dict | None = None) -> None:
        self._cfg = cfg if cfg is not None else {"app_id": "12345", "private_key_path": "/tmp/app.pem"}

    def load(self, path=None):
        return dict(self._cfg)


class _FakeKeyProvider:
    def load(self, path: str) -> bytes:
        return b"PEM"


class _FakeSigner:
    def sign_app_jwt(self, app_id: str, private_key_pem: bytes, now) -> str:
        return "jwt-test"


class _FakeClock:
    def now(self) -> datetime:
        return datetime(2026, 12, 15, 12, 0, 0, tzinfo=timezone.utc)


class _MemorySessionStore:
    def __init__(self, token: str | None = None) -> None:
        self.token = token

    def load(self) -> str | None:
        return self.token

    def save(self, token: str) -> None:
        self.token = token


class _MemoryTokenCache:
    def __init__(self) -> None:
        self.entry: dict | None = None

    def load_entry(self) -> dict | None:
        return self.entry

    def save_entry(self, entry: dict) -> None:
        self.entry = dict(entry)

    def clear(self) -> None:
        self.entry = None


class _FakeGitHubApi:
    def __init__(self, installations: list[dict] | None = None) -> None:
        self.installations = installations if installations is not None else [
            {"id": 188899581, "account": {"login": "Ydalgo"}},
            {"id": 999, "account": {"login": "OtroOrg"}},
        ]
        self.token_requests: list[dict] = []
        self.revoked_tokens: list[str] = []

    def get_installations(self, jwt: str) -> list[dict]:
        return list(self.installations)

    def create_installation_token(
        self,
        jwt: str,
        installation_id: int,
        repositories: list[str] | None = None,
        permissions: dict[str, str] | None = None,
    ) -> dict:
        self.token_requests.append({
            "installation_id": installation_id,
            "repositories": repositories,
            "permissions": permissions,
        })
        return {
            "token": "ghs_EFIMERO_123",
            "expires_at": (_FakeClock().now() + timedelta(hours=1)).isoformat(),
            "repositories": [{"name": r} for r in (repositories or [])],
            "permissions": permissions or {},
        }

    def revoke_installation_token(self, token: str) -> None:
        self.revoked_tokens.append(token)


class DomainGithubCommandTest(unittest.TestCase):
    def test_parse_github_repo_slug_formatos(self) -> None:
        self.assertEqual(parse_github_repo_slug("https://github.com/Ydalgo/GuarIdA.git"), ("Ydalgo", "GuarIdA"))
        self.assertEqual(parse_github_repo_slug("git@github.com:Ydalgo/GuarIdA.git"), ("Ydalgo", "GuarIdA"))
        self.assertEqual(parse_github_repo_slug("ssh://git@github.com/Ydalgo/GuarIdA"), ("Ydalgo", "GuarIdA"))
        self.assertEqual(parse_github_repo_slug("Ydalgo/GuarIdA"), ("Ydalgo", "GuarIdA"))
        self.assertIsNone(parse_github_repo_slug("https://gitlab.com/Ydalgo/GuarIdA.git"))

    def test_infer_permissions_y_presets(self) -> None:
        self.assertEqual(infer_permissions_from_command(["git", "push", "origin", "main"]), {"contents": "write"})
        self.assertEqual(infer_permissions_from_command(["git", "pull", "origin", "main"]), {"contents": "read"})
        self.assertEqual(infer_permissions_from_command(["git", "-C", "sub", "fetch"]), {"contents": "read"})
        self.assertEqual(
            infer_permissions_from_command(["gh", "pr", "create", "--fill"]),
            {"contents": "write", "pull_requests": "write"},
        )
        self.assertEqual(resolve_permission_preset("read"), {"contents": "read"})
        self.assertEqual(resolve_permission_preset("write"), {"contents": "write"})
        self.assertEqual(resolve_permission_preset("pr"), {"contents": "write", "pull_requests": "write"})

    def test_infer_repo_y_workdir_desde_comando(self) -> None:
        self.assertEqual(
            infer_repo_from_command(["git", "clone", "https://github.com/Ydalgo/GuarIdA.git"]),
            ("Ydalgo", "GuarIdA"),
        )
        self.assertEqual(
            infer_repo_from_command(["gh", "pr", "create", "--repo", "Ydalgo/GuarIdA"]),
            ("Ydalgo", "GuarIdA"),
        )
        self.assertEqual(extract_git_workdir(["git", "-C", "C:/repo", "push"]), "C:/repo")


class AutoAppUseCaseAndCliTest(unittest.TestCase):
    def test_app_token_infiere_repo_e_installation_id_desde_origin(self) -> None:
        api = _FakeGitHubApi()
        store = _MemorySessionStore()
        cache = _MemoryTokenCache()
        uc = CreateInstallationTokenUseCase(
            config_store=_FakeConfigStore(),
            key_provider=_FakeKeyProvider(),
            token_signer=_FakeSigner(),
            clock=_FakeClock(),
            github_api=api,
            session_store=store,
            token_cache=cache,
            remote_url_fn=lambda _dir=None: "https://github.com/Ydalgo/GuarIdA.git",
        )
        out = io.StringIO()
        code = run(
            ["app", "token", "--write", "--save-session"],
            deps={
                "token_signer": _FakeSigner(),
                "config_store": _FakeConfigStore(),
                "app_token_use_case": uc,
                "stdout": out,
                "stderr": io.StringIO(),
            },
        )
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["data"]["installation_id"], 188899581)
        self.assertEqual(payload["data"]["repositories"], ["GuarIdA"])
        self.assertEqual(payload["data"]["permissions"], {"contents": "write"})
        self.assertEqual(store.load(), "ghs_EFIMERO_123")

    def test_exec_auto_aprovisiona_token_efimero_en_memoria_y_lo_revoca(self) -> None:
        api = _FakeGitHubApi()
        store = _MemorySessionStore(token=None)
        cache = _MemoryTokenCache()
        app_uc = CreateInstallationTokenUseCase(
            config_store=_FakeConfigStore(),
            key_provider=_FakeKeyProvider(),
            token_signer=_FakeSigner(),
            clock=_FakeClock(),
            github_api=api,
            session_store=store,
            token_cache=cache,
            remote_url_fn=lambda _dir=None: "git@github.com:Ydalgo/GuarIdA.git",
        )
        exec_uc = ExecWithSessionUseCase(store, auto_app_use_case=app_uc)

        captured: dict = {}

        class _Done:
            returncode = 0

        def _runner(cmd, env=None):
            captured["cmd"] = cmd
            captured["env"] = env
            return _Done()

        rc = exec_uc.execute(["git", "push", "origin", "main"], runner=_runner, base_env={})
        self.assertEqual(rc, 0)
        self.assertEqual(captured["env"]["GITHUB_TOKEN"], "ghs_EFIMERO_123")
        self.assertEqual(api.token_requests[0]["installation_id"], 188899581)
        self.assertEqual(api.token_requests[0]["repositories"], ["GuarIdA"])
        self.assertEqual(api.token_requests[0]["permissions"], {"contents": "write"})
        self.assertEqual(api.revoked_tokens, ["ghs_EFIMERO_123"])
        self.assertIsNone(store.load())
        self.assertIsNone(cache.load_entry())

    def test_exec_auto_app_revoca_aunque_comando_falle(self) -> None:
        api = _FakeGitHubApi()
        store = _MemorySessionStore(token="oauth_guardado")
        app_uc = CreateInstallationTokenUseCase(
            config_store=_FakeConfigStore(),
            key_provider=_FakeKeyProvider(),
            token_signer=_FakeSigner(),
            clock=_FakeClock(),
            github_api=api,
            remote_url_fn=lambda _dir=None: "https://github.com/Ydalgo/GuarIdA.git",
        )
        exec_uc = ExecWithSessionUseCase(store, auto_app_use_case=app_uc)

        def _failing_runner(cmd, env=None):
            raise RuntimeError("fallo de prueba")

        with self.assertRaises(RuntimeError):
            exec_uc.execute(
                ["gh", "pr", "create"],
                runner=_failing_runner,
                base_env={},
                auto_app=True,
            )
        self.assertEqual(api.token_requests[0]["permissions"], {"contents": "write", "pull_requests": "write"})
        self.assertEqual(api.revoked_tokens, ["ghs_EFIMERO_123"])
        self.assertEqual(store.load(), "oauth_guardado")

    def test_exec_sin_sesion_ni_app_configurada_lanza_config_error(self) -> None:
        store = _MemorySessionStore(token=None)
        app_uc = CreateInstallationTokenUseCase(
            config_store=_FakeConfigStore(cfg={}),
            key_provider=_FakeKeyProvider(),
            token_signer=_FakeSigner(),
            clock=_FakeClock(),
            github_api=_FakeGitHubApi(),
        )
        exec_uc = ExecWithSessionUseCase(store, auto_app_use_case=app_uc)
        with self.assertRaises(UsageError) as ctx:
            exec_uc.execute(["git", "push"])
        self.assertEqual(ctx.exception.code, "CONFIG_ERROR")

    def test_exec_escala_sesion_insuficiente_e_inyecta_instead_of_ssh(self) -> None:
        api = _FakeGitHubApi()
        store = _MemorySessionStore(token="ghs_SOLO_LECTURA")
        cache = _MemoryTokenCache()
        cache.save_entry({
            "installation_id": 188899581,
            "token": "ghs_SOLO_LECTURA",
            "expires_at": (_FakeClock().now() + timedelta(minutes=30)).isoformat(),
            "repositories": ["GuarIdA"],
            "permissions": {"contents": "read"},
        })
        app_uc = CreateInstallationTokenUseCase(
            config_store=_FakeConfigStore(),
            key_provider=_FakeKeyProvider(),
            token_signer=_FakeSigner(),
            clock=_FakeClock(),
            github_api=api,
            session_store=store,
            token_cache=cache,
            remote_url_fn=lambda _dir=None: "git@github.com:Ydalgo/GuarIdA.git",
        )
        exec_uc = ExecWithSessionUseCase(store, auto_app_use_case=app_uc)

        captured: dict = {}

        class _Done:
            returncode = 0

        def _runner(cmd, env=None):
            captured["env"] = env
            return _Done()

        rc = exec_uc.execute(["git", "push", "origin", "main"], runner=_runner, base_env={})
        self.assertEqual(rc, 0)
        self.assertEqual(captured["env"]["GITHUB_TOKEN"], "ghs_EFIMERO_123")
        self.assertEqual(captured["env"]["GIT_CONFIG_COUNT"], "4")
        self.assertEqual(captured["env"]["GIT_CONFIG_KEY_2"], "url.https://github.com/.insteadOf")
        self.assertEqual(captured["env"]["GIT_CONFIG_VALUE_2"], "git@github.com:")
        self.assertEqual(api.revoked_tokens, ["ghs_EFIMERO_123"])

    def test_exec_reintenta_con_f2_si_sesion_guardada_falla(self) -> None:
        api = _FakeGitHubApi()
        store = _MemorySessionStore(token="gho_CADUCADO")
        app_uc = CreateInstallationTokenUseCase(
            config_store=_FakeConfigStore(),
            key_provider=_FakeKeyProvider(),
            token_signer=_FakeSigner(),
            clock=_FakeClock(),
            github_api=api,
            remote_url_fn=lambda _dir=None: "https://github.com/Ydalgo/GuarIdA.git",
        )
        exec_uc = ExecWithSessionUseCase(store, auto_app_use_case=app_uc)
        tokens_seen: list[str] = []

        class _Result:
            def __init__(self, rc: int) -> None:
                self.returncode = rc

        def _runner(cmd, env=None):
            tok = env["GITHUB_TOKEN"]
            tokens_seen.append(tok)
            return _Result(128 if tok == "gho_CADUCADO" else 0)

        rc = exec_uc.execute(["git", "push", "origin", "main"], runner=_runner, base_env={})
        self.assertEqual(rc, 0)
        self.assertEqual(tokens_seen, ["gho_CADUCADO", "ghs_EFIMERO_123"])
        self.assertEqual(api.revoked_tokens, ["ghs_EFIMERO_123"])

    def test_ship_bloquea_archivos_sensibles_y_hace_push_si_esta_limpio(self) -> None:
        self.assertEqual(
            find_forbidden_git_status_files("?? datos/local.db\n?? app.log\n?? .env.local\n M src/main.py\n"),
            [".env.local", "app.log", "datos/local.db"],
        )
        api = _FakeGitHubApi()
        store = _MemorySessionStore(token=None)
        app_uc = CreateInstallationTokenUseCase(
            config_store=_FakeConfigStore(),
            key_provider=_FakeKeyProvider(),
            token_signer=_FakeSigner(),
            clock=_FakeClock(),
            github_api=api,
            remote_url_fn=lambda _dir=None: "https://github.com/Ydalgo/GuarIdA.git",
        )
        exec_uc = ExecWithSessionUseCase(store, auto_app_use_case=app_uc)

        ship_blocked = ShipUseCase(exec_uc, status_fn=lambda _d=None: "?? datos.db\n", branch_fn=lambda _d=None: "main")
        with self.assertRaises(UsageError) as ctx:
            ship_blocked.execute()
        self.assertEqual(ctx.exception.code, "SECURITY_BLOCKED")

        ship_clean = ShipUseCase(exec_uc, status_fn=lambda _d=None: " M src/app.py\n", branch_fn=lambda _d=None: "main")
        out = io.StringIO()
        code = run(["ship", "--check-only"], deps={"ship_use_case": ship_clean, "stdout": out, "stderr": io.StringIO()})
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out.getvalue())["data"]["clean_for_ship"])


if __name__ == "__main__":
    unittest.main()
