# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Casos de uso de respaldo local append-only y nube cifrada E2EE."""

from __future__ import annotations

import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from github_token_manager.application.ports import BackupManager, SessionStore
from github_token_manager.domain.backup_policy import OAUTH_FULL_ACCOUNT_WARNING
from github_token_manager.errors import UsageError


class BackupUseCase:
    """Gestiona copias locales append-only, estadísticas y recuperación para IA (ADR-0007)."""

    def __init__(self, backup_manager: BackupManager, session_store: SessionStore | None = None) -> None:
        self._backup = backup_manager
        self._session_store = session_store

    def status(self, repo_dir: str | None = None) -> dict:
        data = self._backup.status(repo_dir=repo_dir)
        if self._session_store is not None and self._session_store.load():
            warnings = list(data.get("warnings", []))
            warnings.append({"code": "SESSION_ACTIVE_CHECK", "message": OAUTH_FULL_ACCOUNT_WARNING})
            data["warnings"] = warnings
        return {"schema": "gtm/v1", "ok": True, "data": data}

    def stats(self, repo_dir: str | None = None) -> dict:
        return {"schema": "gtm/v1", "ok": True, "data": self._backup.stats(repo_dir=repo_dir)}

    def configure(
        self,
        short_enabled: bool | None = None,
        long_enabled: bool | None = None,
        short_ttl_days: int | None = None,
        long_ttl_days: int | None = None,
        max_size_mb: int | None = None,
    ) -> dict:
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": self._backup.configure(
                short_enabled=short_enabled,
                long_enabled=long_enabled,
                short_ttl_days=short_ttl_days,
                long_ttl_days=long_ttl_days,
                max_size_mb=max_size_mb,
            ),
        }

    def snapshot(self, repo_dir: str | None = None, reason: str = "manual") -> dict:
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": self._backup.ensure_backup_before_destructive(
                repo_dir or os.getcwd(), reason, require_remote=False
            ),
        }

    def install_hooks(self, repo_dir: str | None = None, force: bool = False) -> dict:
        return {"schema": "gtm/v1", "ok": True, "data": self._backup.install_hooks(repo_dir=repo_dir, force=force)}

    def uninstall_hooks(self, repo_dir: str | None = None) -> dict:
        return {"schema": "gtm/v1", "ok": True, "data": self._backup.uninstall_hooks(repo_dir=repo_dir)}

    def list_snapshots(self, repo_dir: str | None = None, tier: str | None = None) -> dict:
        return {"schema": "gtm/v1", "ok": True, "data": self._backup.list_snapshots(repo_dir=repo_dir, tier=tier)}

    def inspect_snapshot(self, snapshot_id: str, repo_dir: str | None = None) -> dict:
        return {"schema": "gtm/v1", "ok": True, "data": self._backup.inspect_snapshot(snapshot_id, repo_dir=repo_dir)}

    def diff_snapshot(self, snapshot_id: str, path: str | None = None, repo_dir: str | None = None) -> dict:
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": self._backup.diff_snapshot(snapshot_id, path=path, repo_dir=repo_dir),
        }

    def restore_snapshot(
        self,
        snapshot_id: str,
        target_dir: str | None = None,
        path: str | None = None,
        branch: str | None = None,
        push_to: str | None = None,
        repo_dir: str | None = None,
    ) -> dict:
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": self._backup.restore_snapshot(
                snapshot_id=snapshot_id,
                target_dir=target_dir,
                path=path,
                branch=branch,
                push_to=push_to,
                repo_dir=repo_dir,
            ),
        }


class CloudBackupUseCase:
    """Orquesta copias remotas cifradas en la nube E2EE (ADR-0008 + ADR-0010)."""

    def __init__(
        self,
        key_store,
        config_store,
        provider_factory,
        encrypt_fn,
        decrypt_fn,
        git_bin: str = "git",
        credential_store=None,
    ) -> None:
        self._key_store = key_store
        self._config_store = config_store
        self._provider_factory = provider_factory
        self._encrypt = encrypt_fn
        self._decrypt = decrypt_fn
        self._git_bin = git_bin
        self._cred_store = credential_store

    def is_auto_cloud_enabled(self) -> bool:
        cfg = self._config_store.load()
        return bool(cfg and cfg.get("auto_cloud", False))

    def init_key(self, passphrase: str | None = None) -> dict:
        if passphrase is not None:
            data = self._key_store.save_secret(passphrase.encode("utf-8"))
        else:
            data = self._key_store.generate_if_missing()
        return {"schema": "gtm/v1", "ok": True, "data": data}

    def set_credentials(
        self,
        username: str | None = None,
        password: str | None = None,
        access_key: str | None = None,
        secret_key: str | None = None,
    ) -> dict:
        if self._cred_store is None:
            raise UsageError("INTERNAL_ERROR", "Almacén de credenciales cloud no disponible")
        creds = {
            "username": username or "",
            "password": password or "",
            "access_key_id": access_key or "",
            "secret_access_key": secret_key or "",
        }
        return {"schema": "gtm/v1", "ok": True, "data": self._cred_store.save_credentials(creds)}

    def configure(
        self,
        provider: str,
        target: str,
        endpoint: str | None = None,
        region: str | None = None,
        auto_cloud: bool | None = None,
    ) -> dict:
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": self._config_store.save(
                provider, target, endpoint=endpoint, region=region, auto_cloud=auto_cloud
            ),
        }

    def _active_provider(self):
        cfg = self._config_store.load()
        if not cfg:
            raise UsageError("CONFIG_ERROR", "Configura primero el destino cloud con 'gtm backup cloud configure'")
        return self._provider_factory(cfg["provider"], cfg["target"], cfg)

    def _active_secret(self) -> bytes:
        secret = self._key_store.load_secret()
        if not secret:
            raise UsageError("CONFIG_ERROR", "Falta la clave de cifrado cloud; ejecuta 'gtm backup cloud init-key'")
        return secret

    def push_snapshot(self, repo_dir: str | None = None) -> dict:
        import tempfile

        secret = self._active_secret()
        provider = self._active_provider()
        repo = Path(repo_dir or os.getcwd()).resolve()
        top = subprocess.run([self._git_bin, "rev-parse", "--show-toplevel"], cwd=repo, capture_output=True, text=True)
        if top.returncode == 0 and top.stdout.strip():
            repo = Path(top.stdout.strip()).resolve()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        remote_key = f"{repo.name}/{stamp}.gtmenc"

        with tempfile.TemporaryDirectory(prefix="gtm_cloud_") as tmp:
            bnd = Path(tmp) / "repo.bundle"
            enc = Path(tmp) / "repo.gtmenc"
            p = subprocess.run(
                [self._git_bin, "bundle", "create", str(bnd), "--all"],
                cwd=repo,
                capture_output=True,
                text=True,
            )
            if p.returncode != 0:
                raise UsageError("CONFIG_ERROR", f"No se pudo empaquetar el repositorio '{repo}': {p.stderr.strip()}")
            enc_info = self._encrypt(bnd, enc, secret)
            up_info = provider.upload_encrypted_bundle(str(enc), remote_key)
            return {
                "schema": "gtm/v1",
                "ok": True,
                "data": {**up_info, "encrypted_sha256": enc_info["sha256"]},
            }

    def list_remote(self, prefix: str = "") -> dict:
        provider = self._active_provider()
        items = provider.list_remote_bundles(prefix=prefix)
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": {"provider": provider.provider_name(), "bundles": items, "count": len(items)},
        }

    def restore_remote(self, remote_key: str, target_dir: str) -> dict:
        import tempfile

        secret = self._active_secret()
        provider = self._active_provider()
        dest = Path(target_dir).resolve()
        if dest.exists() and any(dest.iterdir()):
            raise UsageError("INVALID_ARGUMENT", f"El directorio destino '{dest}' ya existe y no está vacío")
        with tempfile.TemporaryDirectory(prefix="gtm_cloud_res_") as tmp:
            enc = Path(tmp) / "dl.gtmenc"
            bnd = Path(tmp) / "dl.bundle"
            provider.download_encrypted_bundle(remote_key, str(enc))
            self._decrypt(enc, bnd, secret)
            dest.mkdir(parents=True, exist_ok=True)
            p = subprocess.run([self._git_bin, "clone", str(bnd), str(dest)], capture_output=True, text=True)
            if p.returncode != 0:
                raise UsageError("CONFIG_ERROR", f"No se pudo restaurar el bundle descifrado: {p.stderr.strip()}")
            return {
                "schema": "gtm/v1",
                "ok": True,
                "data": {"restored": True, "remote_key": remote_key, "target_dir": str(dest)},
            }

