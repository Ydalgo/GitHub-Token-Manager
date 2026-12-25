# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Almacenamiento local append-only de copias Git y recuperación (ADR-0007)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from github_token_manager.application.ports import BackupManager
from github_token_manager.domain.backup_policy import BACKUPS_DISABLED_WARNING, BackupPolicyConfig
from github_token_manager.errors import NetworkError, UsageError

_SAFE_RE = re.compile(r"[^a-zA-Z0-9._-]+")
_SNAP_ID_RE = re.compile(r"^(\d{8}T\d{6}Z)-(\d{3,})$")


def _parse_snapshot_ts(snapshot_id: str) -> datetime | None:
    match = _SNAP_ID_RE.match(snapshot_id)
    if not match:
        return None
    try:
        return datetime.strptime(match.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _dir_size_bytes(root: Path) -> int:
    if not root.exists():
        return 0
    total = 0
    for item in root.rglob("*"):
        if item.is_file():
            try:
                total += item.stat().st_size
            except OSError:
                pass
    return total


class GitBackupManager(BackupManager):
    """Gestiona dos copias Git bare independientes (short y long) en modo append-only."""

    def __init__(
        self,
        data_dir: str | Path,
        config_dir: str | Path,
        profile: str = "default",
        git_bin: str = "git",
        now_fn=None,
    ) -> None:
        self._data_dir = Path(data_dir)
        self._config_dir = Path(config_dir)
        self._profile = profile
        self._git_bin = git_bin
        self._now_fn = now_fn or (lambda: datetime.now(timezone.utc))
        self._config_path = self._config_dir / f"backup_{profile}.json"
        self._backups_root = self._data_dir / "respaldos" / profile

    def _run_git(
        self,
        args: list[str],
        cwd: str | Path | None = None,
        env: dict[str, str] | None = None,
        timeout: int = 60,
    ) -> subprocess.CompletedProcess[str]:
        run_env = dict(env if env is not None else os.environ)
        run_env.setdefault("GIT_TERMINAL_PROMPT", "0")
        return subprocess.run(
            [self._git_bin, *args],
            cwd=str(cwd) if cwd is not None else None,
            env=run_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )

    def _load_policy(self) -> BackupPolicyConfig:
        if not self._config_path.is_file():
            return BackupPolicyConfig()
        try:
            raw = json.loads(self._config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return BackupPolicyConfig()
        return BackupPolicyConfig(
            short_enabled=bool(raw.get("short_enabled", True)),
            long_enabled=bool(raw.get("long_enabled", True)),
            short_ttl_days=max(1, int(raw.get("short_ttl_days", 7))),
            long_ttl_days=max(1, int(raw.get("long_ttl_days", 45))),
            max_size_mb=max(1, int(raw.get("max_size_mb", 1024))),
            min_free_disk_mb=max(1, int(raw.get("min_free_disk_mb", 512))),
        )

    def _save_policy(self, policy: BackupPolicyConfig) -> None:
        self._config_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "short_enabled": policy.short_enabled,
            "long_enabled": policy.long_enabled,
            "short_ttl_days": policy.short_ttl_days,
            "long_ttl_days": policy.long_ttl_days,
            "max_size_mb": policy.max_size_mb,
            "min_free_disk_mb": policy.min_free_disk_mb,
        }
        self._config_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def _disk_warnings(self, policy: BackupPolicyConfig, total_size_bytes: int = 0) -> tuple[list[dict], int]:
        warnings: list[dict] = []
        probe = self._backups_root if self._backups_root.exists() else self._data_dir
        probe.mkdir(parents=True, exist_ok=True)
        free_bytes = shutil.disk_usage(probe).free
        if free_bytes < policy.min_free_disk_mb * 1024 * 1024:
            warnings.append(
                {
                    "code": "LOW_DISK_SPACE",
                    "message": f"Espacio libre en disco bajo ({free_bytes // (1024 * 1024)} MB disponibles).",
                }
            )
        if total_size_bytes > policy.max_size_mb * 1024 * 1024:
            warnings.append(
                {
                    "code": "BACKUP_QUOTA_EXCEEDED",
                    "message": (
                        f"El tamaño de las copias ({total_size_bytes // (1024 * 1024)} MB) supera "
                        f"la cuota configurada ({policy.max_size_mb} MB)."
                    ),
                }
            )
        return warnings, free_bytes

    def _warnings_for_policy(self, policy: BackupPolicyConfig) -> list[dict]:
        warnings: list[dict] = []
        if not policy.short_enabled and not policy.long_enabled:
            warnings.append({"code": "ALL_BACKUPS_DISABLED", "message": BACKUPS_DISABLED_WARNING})
        elif not policy.short_enabled:
            warnings.append(
                {
                    "code": "SHORT_BACKUP_DISABLED",
                    "message": "La copia corta está desactivada; solo se mantiene la copia de retención larga.",
                }
            )
        elif not policy.long_enabled:
            warnings.append(
                {
                    "code": "LONG_BACKUP_DISABLED",
                    "message": "La copia larga está desactivada; los errores tardíos podrían superar el TTL corto.",
                }
            )
        return warnings

    def get_config(self) -> dict:
        policy = self._load_policy()
        disk_warnings, free_bytes = self._disk_warnings(policy)
        return {
            "short_enabled": policy.short_enabled,
            "long_enabled": policy.long_enabled,
            "short_ttl_days": policy.short_ttl_days,
            "long_ttl_days": policy.long_ttl_days,
            "max_size_mb": policy.max_size_mb,
            "free_disk_bytes": free_bytes,
            "warnings": self._warnings_for_policy(policy) + disk_warnings,
        }

    def configure(
        self,
        short_enabled: bool | None = None,
        long_enabled: bool | None = None,
        short_ttl_days: int | None = None,
        long_ttl_days: int | None = None,
        max_size_mb: int | None = None,
    ) -> dict:
        current = self._load_policy()
        if short_ttl_days is not None and short_ttl_days < 1:
            raise UsageError("INVALID_ARGUMENT", "short_ttl_days debe ser mayor o igual a 1")
        if long_ttl_days is not None and long_ttl_days < 1:
            raise UsageError("INVALID_ARGUMENT", "long_ttl_days debe ser mayor o igual a 1")
        if max_size_mb is not None and max_size_mb < 1:
            raise UsageError("INVALID_ARGUMENT", "max_size_mb debe ser mayor o igual a 1")
        updated = BackupPolicyConfig(
            short_enabled=current.short_enabled if short_enabled is None else short_enabled,
            long_enabled=current.long_enabled if long_enabled is None else long_enabled,
            short_ttl_days=current.short_ttl_days if short_ttl_days is None else short_ttl_days,
            long_ttl_days=current.long_ttl_days if long_ttl_days is None else long_ttl_days,
            max_size_mb=current.max_size_mb if max_size_mb is None else max_size_mb,
            min_free_disk_mb=current.min_free_disk_mb,
        )
        self._save_policy(updated)
        return self.get_config()

    def _resolve_repo_root(self, repo_dir: str | None) -> Path:
        base = Path(repo_dir or os.getcwd()).resolve()
        proc = self._run_git(["rev-parse", "--show-toplevel"], cwd=base)
        if proc.returncode == 0 and proc.stdout.strip():
            return Path(proc.stdout.strip()).resolve()
        return base

    def _repo_slug(self, repo_root: Path) -> str:
        origin_url = ""
        proc = self._run_git(["config", "--get", "remote.origin.url"], cwd=repo_root)
        if proc.returncode == 0:
            origin_url = proc.stdout.strip()
        label = repo_root.name or "repo"
        if origin_url:
            tail = origin_url.rstrip("/").removesuffix(".git").split("/")[-2:]
            if len(tail) == 2 and all(tail):
                label = f"{tail[0]}_{tail[1]}"
        clean = _SAFE_RE.sub("_", label).strip("_")[:48] or "repo"
        digest = hashlib.sha256(str(repo_root).encode("utf-8")).hexdigest()[:8]
        return f"{clean}_{digest}"

    def _tier_dir(self, repo_slug: str, tier: str) -> Path:
        return self._backups_root / repo_slug / f"{tier}.git"

    def _ensure_bare_repo(self, bare_dir: Path) -> None:
        if not (bare_dir / "HEAD").is_file():
            bare_dir.mkdir(parents=True, exist_ok=True)
            init_proc = self._run_git(["init", "--bare", str(bare_dir)])
            if init_proc.returncode != 0:
                raise UsageError("CONFIG_ERROR", f"No se pudo inicializar copia local en {bare_dir}: {init_proc.stderr.strip()}")
        self._run_git(["config", "gc.auto", "0"], cwd=bare_dir)

    def _list_tier_snapshot_ids(self, bare_dir: Path) -> list[str]:
        if not (bare_dir / "HEAD").is_file():
            return []
        proc = self._run_git(["for-each-ref", "--format=%(refname)", "refs/backups/"], cwd=bare_dir)
        if proc.returncode != 0:
            return []
        ids: set[str] = set()
        for line in proc.stdout.splitlines():
            parts = line.strip().split("/")
            if len(parts) >= 3 and parts[0] == "refs" and parts[1] == "backups":
                ids.add(parts[2])
        return sorted(ids, reverse=True)

    def _next_snapshot_id(self, short_dir: Path, long_dir: Path) -> str:
        now = self._now_fn().astimezone(timezone.utc)
        prefix = now.strftime("%Y%m%dT%H%M%SZ")
        existing = set(self._list_tier_snapshot_ids(short_dir)) | set(self._list_tier_snapshot_ids(long_dir))
        seq = 1
        while f"{prefix}-{seq:03d}" in existing:
            seq += 1
        return f"{prefix}-{seq:03d}"

    def _capture_worktree_commit(self, repo_root: Path) -> str | None:
        status_proc = self._run_git(["status", "--porcelain"], cwd=repo_root)
        if status_proc.returncode != 0 or not status_proc.stdout.strip():
            return None

        with tempfile.NamedTemporaryFile(prefix="gtm_idx_", delete=False) as tmp:
            idx_path = Path(tmp.name)
        try:
            idx_path.unlink(missing_ok=True)
            env = dict(os.environ)
            env["GIT_INDEX_FILE"] = str(idx_path)
            add_proc = self._run_git(["add", "-A"], cwd=repo_root, env=env)
            if add_proc.returncode != 0:
                return None
            tree_proc = self._run_git(["write-tree"], cwd=repo_root, env=env)
            if tree_proc.returncode != 0 or not tree_proc.stdout.strip():
                return None
            tree_sha = tree_proc.stdout.strip()
            head_proc = self._run_git(["rev-parse", "--verify", "HEAD"], cwd=repo_root)
            commit_args = ["commit-tree", tree_sha, "-m", "GTM snapshot worktree"]
            if head_proc.returncode == 0 and head_proc.stdout.strip():
                commit_args.extend(["-p", head_proc.stdout.strip()])
            commit_proc = self._run_git(commit_args, cwd=repo_root, env=env)
            if commit_proc.returncode == 0 and commit_proc.stdout.strip():
                return commit_proc.stdout.strip()
            return None
        finally:
            idx_path.unlink(missing_ok=True)

    def _transfer_local_refs_via_bundle(
        self,
        src_repo: Path,
        dst_repo: Path,
        bundle_patterns: list[str],
        refspecs: list[str],
    ) -> subprocess.CompletedProcess[str]:
        with tempfile.NamedTemporaryFile(prefix="gtm_bnd_", suffix=".bundle", delete=False) as tmp:
            bnd_path = Path(tmp.name)
        try:
            bnd_path.unlink(missing_ok=True)
            create_p = self._run_git(["bundle", "create", str(bnd_path), *bundle_patterns], cwd=src_repo)
            if create_p.returncode != 0:
                return create_p
            return self._run_git(["fetch", "--no-tags", str(bnd_path), *refspecs], cwd=dst_repo)
        finally:
            bnd_path.unlink(missing_ok=True)

    def _fetch_into_bare(
        self,
        bare_dir: Path,
        repo_root: Path,
        snapshot_id: str,
        env: dict[str, str] | None,
        require_remote: bool,
        worktree_sha: str | None,
    ) -> dict:
        self._ensure_bare_repo(bare_dir)
        fetched_local = False
        fetched_remote = False

        local_refs = self._run_git(["show-ref"], cwd=repo_root)
        if local_refs.returncode == 0 and local_refs.stdout.strip():
            has_heads = any(" refs/heads/" in line for line in local_refs.stdout.splitlines())
            has_tags = any(" refs/tags/" in line for line in local_refs.stdout.splitlines())
            patterns: list[str] = []
            refspecs: list[str] = []
            if has_heads:
                patterns.append("--branches")
                refspecs.append(f"refs/heads/*:refs/backups/{snapshot_id}/local/heads/*")
            if has_tags:
                patterns.append("--tags")
                refspecs.append(f"refs/tags/*:refs/backups/{snapshot_id}/local/tags/*")
            if patterns:
                p_local = self._transfer_local_refs_via_bundle(repo_root, bare_dir, patterns, refspecs)
                if p_local.returncode != 0:
                    raise UsageError(
                        "CONFIG_ERROR", f"Error al respaldar estado local en {bare_dir}: {p_local.stderr.strip()}"
                    )
                fetched_local = True

        if worktree_sha:
            tmp_ref = f"refs/gtm_wt_{snapshot_id}"
            self._run_git(["update-ref", tmp_ref, worktree_sha], cwd=repo_root)
            try:
                p_wt = self._transfer_local_refs_via_bundle(
                    repo_root, bare_dir, [tmp_ref], [f"{tmp_ref}:refs/backups/{snapshot_id}/worktree"]
                )
                if p_wt.returncode == 0:
                    fetched_local = True
            finally:
                self._run_git(["update-ref", "-d", tmp_ref], cwd=repo_root)

        origin_proc = self._run_git(["config", "--get", "remote.origin.url"], cwd=repo_root)
        origin_url = origin_proc.stdout.strip() if origin_proc.returncode == 0 else ""
        if origin_url:
            p_remote = self._run_git(
                [
                    "fetch",
                    "--no-tags",
                    origin_url,
                    f"refs/heads/*:refs/backups/{snapshot_id}/remote/heads/*",
                    f"refs/tags/*:refs/backups/{snapshot_id}/remote/tags/*",
                ],
                cwd=bare_dir,
                env=env,
            )
            if p_remote.returncode == 0:
                fetched_remote = True
            elif require_remote:
                raise NetworkError(
                    f"No se pudo sincronizar el remoto '{origin_url}' antes de la operación destructiva: "
                    f"{p_remote.stderr.strip()}"
                )

        if not fetched_local and not fetched_remote:
            raise UsageError("CONFIG_ERROR", "El repositorio no tiene commits ni referencias que respaldar.")

        return {"snapshot_id": snapshot_id, "local_synced": fetched_local, "remote_synced": fetched_remote}

    def _prune_expired(self, bare_dir: Path, ttl_days: int, keep_at_least_one: bool = True) -> int:
        ids = self._list_tier_snapshot_ids(bare_dir)
        if not ids:
            return 0
        cutoff = self._now_fn().astimezone(timezone.utc) - timedelta(days=ttl_days)
        removed = 0
        remaining = len(ids)
        # Iteramos de más antiguo a más reciente
        for snap_id in sorted(ids):
            if keep_at_least_one and remaining <= 1:
                break
            ts = _parse_snapshot_ts(snap_id)
            if ts is None or ts >= cutoff:
                continue
            refs_proc = self._run_git(["for-each-ref", "--format=%(refname)", f"refs/backups/{snap_id}/"], cwd=bare_dir)
            if refs_proc.returncode != 0:
                continue
            for ref in refs_proc.stdout.splitlines():
                ref = ref.strip()
                if ref:
                    self._run_git(["update-ref", "-d", ref], cwd=bare_dir)
            removed += 1
            remaining -= 1
        return removed

    def ensure_backup_before_destructive(
        self,
        repo_dir: str,
        reason: str,
        env: dict[str, str] | None = None,
        require_remote: bool = False,
    ) -> dict:
        policy = self._load_policy()
        warnings = self._warnings_for_policy(policy)
        if not policy.short_enabled and not policy.long_enabled:
            return {
                "backed_up": False,
                "reason": reason,
                "warnings": warnings,
            }

        repo_root = self._resolve_repo_root(repo_dir)
        if not (repo_root / ".git").exists():
            return {
                "backed_up": False,
                "reason": reason,
                "warnings": warnings + [{"code": "NOT_A_GIT_REPO", "message": f"{repo_root} no es un repositorio Git."}],
            }

        slug = self._repo_slug(repo_root)
        short_dir = self._tier_dir(slug, "short")
        long_dir = self._tier_dir(slug, "long")
        snapshot_id = self._next_snapshot_id(short_dir, long_dir)
        worktree_sha = self._capture_worktree_commit(repo_root)

        short_result = None
        long_result = None

        if policy.short_enabled:
            short_result = self._fetch_into_bare(short_dir, repo_root, snapshot_id, env, require_remote, worktree_sha)
            self._prune_expired(short_dir, policy.short_ttl_days, keep_at_least_one=True)

        if policy.long_enabled:
            long_ids = self._list_tier_snapshot_ids(long_dir)
            should_consolidate = not long_ids
            if long_ids:
                last_ts = _parse_snapshot_ts(long_ids[0])
                if last_ts is None or (self._now_fn().astimezone(timezone.utc) - last_ts) >= timedelta(hours=24):
                    should_consolidate = True
            if should_consolidate:
                long_result = self._fetch_into_bare(long_dir, repo_root, snapshot_id, env, require_remote, worktree_sha)
                self._prune_expired(long_dir, policy.long_ttl_days, keep_at_least_one=True)

        return {
            "backed_up": True,
            "snapshot_id": snapshot_id,
            "repo_slug": slug,
            "reason": reason,
            "short": short_result,
            "long": long_result,
            "warnings": warnings,
        }

    def _tier_summary(self, bare_dir: Path, enabled: bool, ttl_days: int) -> dict:
        ids = self._list_tier_snapshot_ids(bare_dir)
        last_ts = _parse_snapshot_ts(ids[0]) if ids else None
        next_exp = None
        if ids:
            oldest_ts = _parse_snapshot_ts(ids[-1])
            if oldest_ts is not None:
                next_exp = (oldest_ts + timedelta(days=ttl_days)).isoformat()
        return {
            "enabled": enabled,
            "ttl_days": ttl_days,
            "path": str(bare_dir),
            "snapshot_count": len(ids),
            "size_bytes": _dir_size_bytes(bare_dir),
            "latest_snapshot": ids[0] if ids else None,
            "latest_at": last_ts.isoformat() if last_ts else None,
            "next_expiration_at": next_exp,
        }

    def status(self, repo_dir: str | None = None) -> dict:
        policy = self._load_policy()
        repo_root = self._resolve_repo_root(repo_dir)
        slug = self._repo_slug(repo_root)
        short_dir = self._tier_dir(slug, "short")
        long_dir = self._tier_dir(slug, "long")
        warnings = self._warnings_for_policy(policy)
        short_ids = self._list_tier_snapshot_ids(short_dir)
        long_ids = self._list_tier_snapshot_ids(long_dir)
        if policy.short_enabled and not short_ids:
            warnings.append({"code": "NO_SHORT_SNAPSHOTS", "message": "Aún no hay instantáneas en la copia corta."})
        if policy.long_enabled and not long_ids:
            warnings.append({"code": "NO_LONG_SNAPSHOTS", "message": "Aún no hay instantáneas en la copia larga."})
        return {
            "repo_dir": str(repo_root),
            "repo_slug": slug,
            "short_enabled": policy.short_enabled,
            "long_enabled": policy.long_enabled,
            "short_ttl_days": policy.short_ttl_days,
            "long_ttl_days": policy.long_ttl_days,
            "short_count": len(short_ids),
            "long_count": len(long_ids),
            "warnings": warnings,
        }

    def stats(self, repo_dir: str | None = None) -> dict:
        policy = self._load_policy()
        repo_root = self._resolve_repo_root(repo_dir)
        slug = self._repo_slug(repo_root)
        short_info = self._tier_summary(self._tier_dir(slug, "short"), policy.short_enabled, policy.short_ttl_days)
        long_info = self._tier_summary(self._tier_dir(slug, "long"), policy.long_enabled, policy.long_ttl_days)
        total_size = short_info["size_bytes"] + long_info["size_bytes"]
        disk_warnings, free_bytes = self._disk_warnings(policy, total_size_bytes=total_size)
        return {
            "repo_dir": str(repo_root),
            "repo_slug": slug,
            "total_size_bytes": total_size,
            "max_size_mb": policy.max_size_mb,
            "free_disk_bytes": free_bytes,
            "short": short_info,
            "long": long_info,
            "warnings": self._warnings_for_policy(policy) + disk_warnings,
        }

    def list_snapshots(self, repo_dir: str | None = None, tier: str | None = None) -> dict:
        if tier is not None and tier not in ("short", "long"):
            raise UsageError("INVALID_ARGUMENT", "tier debe ser 'short' o 'long'")
        repo_root = self._resolve_repo_root(repo_dir)
        slug = self._repo_slug(repo_root)
        policy = self._load_policy()
        items: list[dict] = []
        tiers = [tier] if tier else ["short", "long"]
        for t in tiers:
            bare_dir = self._tier_dir(slug, t)
            ttl = policy.short_ttl_days if t == "short" else policy.long_ttl_days
            for snap_id in self._list_tier_snapshot_ids(bare_dir):
                ts = _parse_snapshot_ts(snap_id)
                items.append(
                    {
                        "snapshot_id": snap_id,
                        "tier": t,
                        "created_at": ts.isoformat() if ts else None,
                        "expires_at": (ts + timedelta(days=ttl)).isoformat() if ts else None,
                    }
                )
        items.sort(key=lambda x: (x["snapshot_id"], x["tier"]), reverse=True)
        return {"repo_slug": slug, "snapshots": items, "count": len(items)}

    def _locate_snapshot(self, repo_slug: str, snapshot_id: str) -> tuple[Path, str]:
        for t in ("short", "long"):
            bare_dir = self._tier_dir(repo_slug, t)
            if snapshot_id in self._list_tier_snapshot_ids(bare_dir):
                return bare_dir, t
        raise UsageError("NOT_FOUND", f"No existe la instantánea '{snapshot_id}' en las copias locales")

    def _snapshot_refs(self, bare_dir: Path, snapshot_id: str) -> list[str]:
        proc = self._run_git(["for-each-ref", "--format=%(refname)", f"refs/backups/{snapshot_id}/"], cwd=bare_dir)
        if proc.returncode != 0:
            return []
        return [line.strip() for line in proc.stdout.splitlines() if line.strip()]

    def _primary_ref_for_snapshot(self, refs: list[str]) -> str:
        for ref in refs:
            if ref.endswith("/worktree"):
                return ref
        for preferred in ("/local/heads/main", "/local/heads/master", "/remote/heads/main", "/remote/heads/master"):
            for ref in refs:
                if ref.endswith(preferred):
                    return ref
        for ref in refs:
            if "/heads/" in ref:
                return ref
        return refs[0]

    def inspect_snapshot(self, snapshot_id: str, repo_dir: str | None = None) -> dict:
        repo_root = self._resolve_repo_root(repo_dir)
        slug = self._repo_slug(repo_root)
        bare_dir, tier = self._locate_snapshot(slug, snapshot_id)
        refs = self._snapshot_refs(bare_dir, snapshot_id)
        if not refs:
            raise UsageError("NOT_FOUND", f"La instantánea '{snapshot_id}' no contiene referencias")
        primary = self._primary_ref_for_snapshot(refs)
        log_proc = self._run_git(["log", "-1", "--format=%H|%s|%ai", primary], cwd=bare_dir)
        head_commit = None
        if log_proc.returncode == 0 and log_proc.stdout.strip():
            parts = log_proc.stdout.strip().split("|", 2)
            head_commit = {"sha": parts[0], "subject": parts[1] if len(parts) > 1 else "", "date": parts[2] if len(parts) > 2 else ""}
        return {
            "snapshot_id": snapshot_id,
            "tier": tier,
            "repo_slug": slug,
            "primary_ref": primary,
            "refs": refs,
            "head_commit": head_commit,
        }

    def diff_snapshot(self, snapshot_id: str, path: str | None = None, repo_dir: str | None = None) -> dict:
        repo_root = self._resolve_repo_root(repo_dir)
        slug = self._repo_slug(repo_root)
        bare_dir, tier = self._locate_snapshot(slug, snapshot_id)
        refs = self._snapshot_refs(bare_dir, snapshot_id)
        primary = self._primary_ref_for_snapshot(refs)

        # Compara contra HEAD actual del repo_root trayendo temporalmente el objeto desde bare_dir o leyendo árbol
        head_proc = self._run_git(["rev-parse", "--verify", "HEAD"], cwd=repo_root)
        current_sha = head_proc.stdout.strip() if head_proc.returncode == 0 else None

        if current_sha:
            # Asegurar que el commit actual exista en bare_dir (solo lectura/fetch local sin modificar refs de backup)
            self._transfer_local_refs_via_bundle(repo_root, bare_dir, ["HEAD"], [])
            diff_args = ["diff", "--name-status", primary, current_sha]
            if path:
                diff_args.extend(["--", path])
            diff_proc = self._run_git(diff_args, cwd=bare_dir)
            changes = [line for line in diff_proc.stdout.splitlines() if line.strip()] if diff_proc.returncode == 0 else []
        else:
            changes = []

        return {
            "snapshot_id": snapshot_id,
            "tier": tier,
            "primary_ref": primary,
            "path_filter": path,
            "changes": changes,
        }

    def restore_snapshot(
        self,
        snapshot_id: str,
        target_dir: str | None = None,
        path: str | None = None,
        branch: str | None = None,
        push_to: str | None = None,
        repo_dir: str | None = None,
        env: dict[str, str] | None = None,
    ) -> dict:
        repo_root = self._resolve_repo_root(repo_dir)
        slug = self._repo_slug(repo_root)
        bare_dir, tier = self._locate_snapshot(slug, snapshot_id)
        refs = self._snapshot_refs(bare_dir, snapshot_id)
        if not refs:
            raise UsageError("NOT_FOUND", f"La instantánea '{snapshot_id}' está vacía")

        # Caso 1: Recuperación parcial de fichero o directorio
        if path:
            dest_root = Path(target_dir).resolve() if target_dir else repo_root
            dest_root.mkdir(parents=True, exist_ok=True)
            ref = self._primary_ref_for_snapshot(refs)
            if branch:
                matching = [r for r in refs if r.endswith(f"/heads/{branch}")]
                if not matching:
                    raise UsageError("NOT_FOUND", f"No se encontró la rama '{branch}' en la instantánea '{snapshot_id}'")
                ref = matching[0]

            ls_proc = self._run_git(["ls-tree", "-r", "--name-only", ref, "--", path], cwd=bare_dir)
            if ls_proc.returncode != 0 or not ls_proc.stdout.strip():
                raise UsageError("NOT_FOUND", f"La ruta '{path}' no existe en la instantánea '{snapshot_id}'")

            restored_files: list[str] = []
            for rel_file in ls_proc.stdout.splitlines():
                rel_file = rel_file.strip()
                if not rel_file:
                    continue
                blob_proc = subprocess.run(
                    [self._git_bin, "show", f"{ref}:{rel_file}"],
                    cwd=str(bare_dir),
                    capture_output=True,
                    timeout=30,
                )
                if blob_proc.returncode != 0:
                    raise UsageError("CONFIG_ERROR", f"No se pudo extraer '{rel_file}' de '{snapshot_id}'")
                out_file = (dest_root / rel_file).resolve()
                if not str(out_file).startswith(str(dest_root)):
                    raise UsageError("INVALID_ARGUMENT", "Ruta de salida fuera del directorio destino")
                out_file.parent.mkdir(parents=True, exist_ok=True)
                out_file.write_bytes(blob_proc.stdout)
                restored_files.append(rel_file)

            return {
                "restored": True,
                "mode": "partial_files",
                "snapshot_id": snapshot_id,
                "tier": tier,
                "target_dir": str(dest_root),
                "files": restored_files,
                "snapshot_preserved": True,
            }

        # Caso 2: Empujar a un remoto (recuperación de rama o repositorio completo)
        if push_to:
            pushed_refs: list[str] = []
            if branch:
                matching = [r for r in refs if r.endswith(f"/heads/{branch}")]
                if not matching:
                    raise UsageError("NOT_FOUND", f"No se encontró la rama '{branch}' en la instantánea '{snapshot_id}'")
                src_ref = matching[0]
                p = self._run_git(["push", push_to, f"{src_ref}:refs/heads/{branch}"], cwd=bare_dir, env=env)
                if p.returncode != 0:
                    raise NetworkError(f"No se pudo restaurar la rama '{branch}' en '{push_to}': {p.stderr.strip()}")
                pushed_refs.append(f"refs/heads/{branch}")
            else:
                # Priorizar ramas locales o remotas evitando duplicados
                head_map: dict[str, str] = {}
                for r in refs:
                    if "/remote/heads/" in r:
                        bname = r.split("/remote/heads/", 1)[1]
                        head_map[bname] = r
                for r in refs:
                    if "/local/heads/" in r:
                        bname = r.split("/local/heads/", 1)[1]
                        head_map[bname] = r
                for bname, src_ref in head_map.items():
                    p = self._run_git(["push", push_to, f"{src_ref}:refs/heads/{bname}"], cwd=bare_dir, env=env)
                    if p.returncode != 0:
                        raise NetworkError(f"Error al empujar '{bname}' a '{push_to}': {p.stderr.strip()}")
                    pushed_refs.append(f"refs/heads/{bname}")
            return {
                "restored": True,
                "mode": "remote_push",
                "snapshot_id": snapshot_id,
                "tier": tier,
                "push_to": push_to,
                "pushed_refs": pushed_refs,
                "snapshot_preserved": True,
            }

        # Caso 3: Restauración completa a un directorio destino limpio
        if not target_dir:
            raise UsageError("INVALID_ARGUMENT", "Debes indicar --target <ruta>, --path <fichero> o --push-to <remoto>")
        dest_root = Path(target_dir).resolve()
        if dest_root.exists() and any(dest_root.iterdir()):
            raise UsageError("INVALID_ARGUMENT", f"El directorio destino '{dest_root}' ya existe y no está vacío")
        dest_root.mkdir(parents=True, exist_ok=True)
        init_p = self._run_git(["init", str(dest_root)])
        if init_p.returncode != 0:
            raise UsageError("CONFIG_ERROR", f"No se pudo inicializar '{dest_root}': {init_p.stderr.strip()}")

        restored_branches: list[str] = []
        head_map: dict[str, str] = {}
        for r in refs:
            if "/remote/heads/" in r:
                head_map[r.split("/remote/heads/", 1)[1]] = r
        for r in refs:
            if "/local/heads/" in r:
                head_map[r.split("/local/heads/", 1)[1]] = r

        if head_map:
            patterns = list(head_map.values())
            refspecs = [f"{src_ref}:refs/heads/{bname}" for bname, src_ref in head_map.items()]
            fetch_p = self._transfer_local_refs_via_bundle(bare_dir, dest_root, patterns, refspecs)
            if fetch_p.returncode == 0:
                restored_branches.extend(head_map.keys())

        if restored_branches:
            default_b = "main" if "main" in restored_branches else ("master" if "master" in restored_branches else restored_branches[0])
            self._run_git(["checkout", default_b], cwd=dest_root)

        return {
            "restored": True,
            "mode": "full_local",
            "snapshot_id": snapshot_id,
            "tier": tier,
            "target_dir": str(dest_root),
            "branches": restored_branches,
            "snapshot_preserved": True,
        }

    _HOOK_MARKER = "# GTM-MANAGED-HOOK"

    def install_hooks(self, repo_dir: str | None = None, force: bool = False) -> dict:
        repo_root = self._resolve_repo_root(repo_dir)
        hooks_dir = repo_root / ".git" / "hooks"
        if not (repo_root / ".git").exists():
            raise UsageError("CONFIG_ERROR", f"{repo_root} no es un repositorio Git válido")
        hooks_dir.mkdir(parents=True, exist_ok=True)
        hook_path = hooks_dir / "pre-push"
        if hook_path.exists():
            content = hook_path.read_text(encoding="utf-8", errors="ignore")
            if self._HOOK_MARKER not in content and not force:
                raise UsageError(
                    "CONFIG_ERROR",
                    f"Ya existe {hook_path} ajeno a GTM. Usa --force si deseas reemplazarlo.",
                )
        src_root = Path(__file__).resolve().parents[2]
        py_exe = sys.executable.replace("\\", "/")
        repo_posix = str(repo_root).replace("\\", "/")
        src_posix = str(src_root).replace("\\", "/")
        script = (
            "#!/bin/sh\n"
            f"{self._HOOK_MARKER}\n"
            f'PYTHONPATH="{src_posix}" "{py_exe}" -m github_token_manager backup snapshot --repo-dir "{repo_posix}" >/dev/null 2>&1 || exit 1\n'
        )
        hook_path.write_text(script, encoding="utf-8")
        if os.name != "nt":
            os.chmod(hook_path, 0o755)
        return {"installed": True, "hook_path": str(hook_path), "repo_dir": str(repo_root)}

    def uninstall_hooks(self, repo_dir: str | None = None) -> dict:
        repo_root = self._resolve_repo_root(repo_dir)
        hook_path = repo_root / ".git" / "hooks" / "pre-push"
        if not hook_path.is_file():
            return {"uninstalled": False, "reason": "No existe hook pre-push", "hook_path": str(hook_path)}
        content = hook_path.read_text(encoding="utf-8", errors="ignore")
        if self._HOOK_MARKER not in content:
            raise UsageError("CONFIG_ERROR", f"El hook {hook_path} no está gestionado por GTM; no se eliminará.")
        hook_path.unlink()
        return {"uninstalled": True, "hook_path": str(hook_path)}
