"""Conectores de almacenamiento remoto cifrado en la nube (ADR-0008)."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

from github_token_manager.application.ports import CloudBackupProvider
from github_token_manager.errors import NetworkError, UsageError
from github_token_manager.infrastructure.session_store import normalize_profile


class CloudConfigStore:
    """Almacena la configuración de destino cloud del perfil (sin claves secretas)."""

    def __init__(self, config_dir: str | Path, profile: str = "default") -> None:
        self._dir = Path(config_dir)
        self._profile = normalize_profile(profile)
        suffix = "" if self._profile == "default" else f"_{self._profile}"
        self._path = self._dir / f"cloud{suffix}.json"

    def save(self, provider: str, target: str) -> dict:
        clean_provider = provider.strip().lower()
        clean_target = target.strip()
        if clean_provider not in ("folder", "gdrive", "onedrive", "s3", "rclone"):
            raise UsageError("INVALID_ARGUMENT", f"Proveedor no soportado: {provider}")
        if not clean_target:
            raise UsageError("INVALID_ARGUMENT", "Debes indicar la ruta o destino remoto (--target)")
        self._dir.mkdir(parents=True, exist_ok=True)
        data = {"provider": clean_provider, "target": clean_target}
        self._path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return data

    def load(self) -> dict | None:
        if not self._path.is_file():
            return None
        try:
            return json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise UsageError("CONFIG_ERROR", f"Configuración de nube dañada: {self._path}") from exc


class LocalSyncFolderCloudProvider(CloudBackupProvider):
    """Almacena paquetes `.gtmenc` en una carpeta sincronizada (Google Drive, OneDrive, etc.)."""

    def __init__(self, sync_root: str | Path, label: str = "folder") -> None:
        self._root = Path(sync_root).resolve()
        self._label = label

    def provider_name(self) -> str:
        return self._label

    def upload_encrypted_bundle(self, encrypted_path: str, remote_key: str) -> dict:
        src = Path(encrypted_path)
        if not src.is_file():
            raise UsageError("NOT_FOUND", f"No existe el paquete cifrado: {src}")
        safe_key = remote_key.strip().lstrip("/\\")
        dst = (self._root / safe_key).resolve()
        if not str(dst).startswith(str(self._root)):
            raise UsageError("INVALID_ARGUMENT", "Clave remota fuera de la carpeta de sincronización")
        if dst.exists():
            raise UsageError("INVALID_ARGUMENT", f"El paquete remoto '{safe_key}' ya existe (modo append-only)")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        digest = hashlib.sha256(dst.read_bytes()).hexdigest().lower()
        (dst.with_suffix(dst.suffix + ".sha256")).write_text(f"{digest}  {dst.name}\n", encoding="utf-8")
        return {
            "uploaded": True,
            "provider": self._label,
            "remote_key": safe_key,
            "sha256": digest,
            "size_bytes": dst.stat().st_size,
        }

    def list_remote_bundles(self, prefix: str = "") -> list[dict]:
        if not self._root.is_dir():
            return []
        clean_prefix = prefix.strip().lstrip("/\\")
        items: list[dict] = []
        for item in sorted(self._root.rglob("*.gtmenc"), reverse=True):
            rel = item.relative_to(self._root).as_posix()
            if clean_prefix and not rel.startswith(clean_prefix):
                continue
            items.append({"remote_key": rel, "size_bytes": item.stat().st_size})
        return items

    def download_encrypted_bundle(self, remote_key: str, dest_path: str) -> dict:
        safe_key = remote_key.strip().lstrip("/\\")
        src = (self._root / safe_key).resolve()
        if not str(src).startswith(str(self._root)) or not src.is_file():
            raise UsageError("NOT_FOUND", f"No se encontró el paquete remoto '{safe_key}'")
        sha_file = src.with_suffix(src.suffix + ".sha256")
        actual_sha = hashlib.sha256(src.read_bytes()).hexdigest().lower()
        if sha_file.is_file():
            expected = sha_file.read_text(encoding="utf-8").strip().split()[0].lower()
            if expected != actual_sha:
                raise UsageError("CONFIG_ERROR", f"Integridad SHA-256 comprometida en '{safe_key}'")
        dst = Path(dest_path)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        return {"downloaded": True, "remote_key": safe_key, "local_path": str(dst), "sha256": actual_sha}


class RcloneCloudProvider(CloudBackupProvider):
    """Conector opcional vía `rclone` (AWS S3, Google Drive, OneDrive) sin SDKs en Python."""

    def __init__(self, remote_base: str, rclone_bin: str = "rclone", label: str = "rclone") -> None:
        self._remote_base = remote_base.rstrip("/")
        self._rclone_bin = rclone_bin
        self._label = label

    def provider_name(self) -> str:
        return self._label

    def upload_encrypted_bundle(self, encrypted_path: str, remote_key: str) -> dict:
        target = f"{self._remote_base}/{remote_key.lstrip('/')}"
        proc = subprocess.run([self._rclone_bin, "copyto", encrypted_path, target], capture_output=True, text=True)
        if proc.returncode != 0:
            raise NetworkError(f"Error al subir con rclone ({self._label}): {proc.stderr.strip()}")
        return {"uploaded": True, "provider": self._label, "remote_key": remote_key}

    def list_remote_bundles(self, prefix: str = "") -> list[dict]:
        target = f"{self._remote_base}/{prefix.strip('/')}" if prefix else self._remote_base
        proc = subprocess.run([self._rclone_bin, "lsjson", target], capture_output=True, text=True)
        if proc.returncode != 0:
            return []
        try:
            entries = json.loads(proc.stdout)
        except json.JSONDecodeError:
            return []
        return [
            {"remote_key": e.get("Path", e.get("Name", "")), "size_bytes": e.get("Size", 0)}
            for e in entries
            if str(e.get("Name", "")).endswith(".gtmenc")
        ]

    def download_encrypted_bundle(self, remote_key: str, dest_path: str) -> dict:
        target = f"{self._remote_base}/{remote_key.lstrip('/')}"
        proc = subprocess.run([self._rclone_bin, "copyto", target, dest_path], capture_output=True, text=True)
        if proc.returncode != 0:
            raise NetworkError(f"Error al descargar con rclone ({self._label}): {proc.stderr.strip()}")
        return {"downloaded": True, "remote_key": remote_key, "local_path": dest_path}
