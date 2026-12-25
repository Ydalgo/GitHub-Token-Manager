# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Operaciones de listado, inspeccion, diff, restauracion y hooks para GitBackupManager."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from github_token_manager.errors import UsageError

_SNAP_ID_RE = re.compile(r"^(\d{8}T\d{6}Z)-(\d{3,})$")


def _parse_snapshot_ts(snapshot_id: str) -> datetime | None:
    match = _SNAP_ID_RE.match(snapshot_id)
    if not match:
        return None
    try:
        return datetime.strptime(match.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


class BackupRestoreMixin:
    """Mixin con metodos de consulta, restauracion y hooks sobre copias locales."""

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
