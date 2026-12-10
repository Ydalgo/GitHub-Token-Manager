# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Conectores de almacenamiento remoto cifrado en la nube (ADR-0008 + ADR-0010)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from github_token_manager.application.ports import CloudBackupProvider
from github_token_manager.errors import NetworkError, UsageError
from github_token_manager.infrastructure.session_store import normalize_profile

_SUPPORTED_CLOUD_PROVIDERS = ("folder", "gdrive", "onedrive", "s3", "r2", "nextcloud", "rclone")


def _validate_https_url(url: str, label: str) -> str:
    parsed = urllib.parse.urlparse(url.strip())
    is_local = parsed.hostname in ("127.0.0.1", "localhost")
    if parsed.scheme != "https" and not (parsed.scheme == "http" and is_local):
        raise UsageError("INVALID_ARGUMENT", f"El endpoint de {label} debe usar HTTPS (recibido: '{url}')")
    return url.strip().rstrip("/")


class CloudConfigStore:
    """Almacena la configuración de destino cloud del perfil (sin claves secretas)."""

    def __init__(self, config_dir: str | Path, profile: str = "default") -> None:
        self._dir = Path(config_dir)
        self._profile = normalize_profile(profile)
        suffix = "" if self._profile == "default" else f"_{self._profile}"
        self._path = self._dir / f"cloud{suffix}.json"

    def save(
        self,
        provider: str,
        target: str,
        endpoint: str | None = None,
        region: str | None = None,
        auto_cloud: bool | None = None,
    ) -> dict:
        clean_provider = provider.strip().lower()
        clean_target = target.strip()
        if clean_provider not in _SUPPORTED_CLOUD_PROVIDERS:
            raise UsageError("INVALID_ARGUMENT", f"Proveedor no soportado: {provider}")
        if not clean_target:
            raise UsageError("INVALID_ARGUMENT", "Debes indicar la ruta, URL o bucket destino (--target)")
        existing = self.load() or {}
        data: dict = {
            "provider": clean_provider,
            "target": clean_target,
            "auto_cloud": existing.get("auto_cloud", False) if auto_cloud is None else bool(auto_cloud),
        }
        if endpoint is not None and endpoint.strip():
            data["endpoint"] = _validate_https_url(endpoint, clean_provider)
        elif existing.get("endpoint") and clean_provider in ("r2", "s3"):
            data["endpoint"] = existing["endpoint"]
        if region is not None and region.strip():
            data["region"] = region.strip()
        elif clean_provider == "r2":
            data["region"] = "auto"
        elif clean_provider == "s3":
            data["region"] = existing.get("region", "us-east-1")

        self._dir.mkdir(parents=True, exist_ok=True)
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
    """Almacena paquetes `.gtmenc` en una carpeta sincronizada (Google Drive, OneDrive, Nextcloud local)."""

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


class NextcloudWebDavCloudProvider(CloudBackupProvider):
    """Conector nativo WebDAV HTTPS para Nextcloud (ADR-0010)."""

    def __init__(self, base_webdav_url: str, username: str, password: str, timeout: int = 30) -> None:
        self._base = _validate_https_url(base_webdav_url, "Nextcloud")
        self._auth_header = "Basic " + base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
        self._timeout = timeout

    def provider_name(self) -> str:
        return "nextcloud"

    def _request(self, method: str, url: str, data: bytes | None = None, headers: dict | None = None) -> bytes:
        hdrs = {"Authorization": self._auth_header, "User-Agent": "GitHub-Token-Manager"}
        if headers:
            hdrs.update(headers)
        req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            raise NetworkError(f"Nextcloud devolvió HTTP {exc.code} en {method}") from exc
        except urllib.error.URLError as exc:
            raise NetworkError(f"Error de red conectando a Nextcloud ({exc.reason})") from exc

    def _ensure_parent_dirs(self, remote_key: str) -> None:
        parts = [p for p in remote_key.strip("/").split("/")[:-1] if p]
        acc = self._base
        for part in parts:
            acc = f"{acc}/{urllib.parse.quote(part, safe='')}"
            req = urllib.request.Request(
                acc,
                method="MKCOL",
                headers={"Authorization": self._auth_header, "User-Agent": "GitHub-Token-Manager"},
            )
            try:
                with urllib.request.urlopen(req, timeout=self._timeout):
                    pass
            except urllib.error.HTTPError as exc:
                if exc.code not in (301, 405, 409):
                    raise NetworkError(f"Nextcloud MKCOL falló (HTTP {exc.code})") from exc
            except urllib.error.URLError as exc:
                raise NetworkError(f"Error de red en Nextcloud MKCOL ({exc.reason})") from exc

    def upload_encrypted_bundle(self, encrypted_path: str, remote_key: str) -> dict:
        src = Path(encrypted_path)
        if not src.is_file():
            raise UsageError("NOT_FOUND", f"No existe el paquete cifrado: {src}")
        clean_key = remote_key.strip().lstrip("/")
        self._ensure_parent_dirs(clean_key)
        payload = src.read_bytes()
        url = f"{self._base}/{urllib.parse.quote(clean_key, safe='/')}"
        self._request("PUT", url, data=payload, headers={"Content-Type": "application/octet-stream"})
        digest = hashlib.sha256(payload).hexdigest().lower()
        return {
            "uploaded": True,
            "provider": "nextcloud",
            "remote_key": clean_key,
            "sha256": digest,
            "size_bytes": len(payload),
        }

    def list_remote_bundles(self, prefix: str = "") -> list[dict]:
        clean_prefix = prefix.strip().strip("/")
        target = f"{self._base}/{urllib.parse.quote(clean_prefix, safe='/')}" if clean_prefix else self._base
        raw = self._request("PROPFIND", target, data=b"", headers={"Depth": "infinity"})
        try:
            root = ET.fromstring(raw)
        except ET.ParseError:
            return []
        base_path = urllib.parse.urlparse(self._base).path.rstrip("/")
        items: list[dict] = []
        for elem in root.iter():
            if elem.tag.lower().endswith("href") and elem.text:
                href_path = urllib.parse.unquote(urllib.parse.urlparse(elem.text).path)
                if href_path.endswith(".gtmenc"):
                    rel = href_path[len(base_path) :].lstrip("/") if href_path.startswith(base_path) else href_path.lstrip("/")
                    items.append({"remote_key": rel})
        return items

    def download_encrypted_bundle(self, remote_key: str, dest_path: str) -> dict:
        clean_key = remote_key.strip().lstrip("/")
        url = f"{self._base}/{urllib.parse.quote(clean_key, safe='/')}"
        data = self._request("GET", url)
        dst = Path(dest_path)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        return {
            "downloaded": True,
            "remote_key": clean_key,
            "local_path": str(dst),
            "sha256": hashlib.sha256(data).hexdigest().lower(),
        }


class S3CompatibleCloudProvider(CloudBackupProvider):
    """Conector nativo AWS SigV4 para Cloudflare R2 y AWS S3 (ADR-0010)."""

    def __init__(
        self,
        endpoint_url: str,
        bucket: str,
        access_key_id: str,
        secret_access_key: str,
        region: str = "auto",
        label: str = "r2",
        timeout: int = 30,
    ) -> None:
        self._endpoint = _validate_https_url(endpoint_url, label)
        self._bucket = bucket.strip().strip("/")
        self._access_key = access_key_id.strip()
        self._secret_key = secret_access_key.strip()
        self._region = region.strip() or "auto"
        self._label = label
        self._timeout = timeout

    def provider_name(self) -> str:
        return self._label

    @staticmethod
    def _hmac(key: bytes, msg: str) -> bytes:
        return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()

    def _signed_headers(self, method: str, uri: str, query: str, payload: bytes) -> dict[str, str]:
        now = datetime.now(timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        parsed = urllib.parse.urlparse(self._endpoint)
        host = parsed.netloc
        payload_hash = hashlib.sha256(payload).hexdigest()

        canonical_headers = f"host:{host}\nx-amz-content-sha256:{payload_hash}\nx-amz-date:{amz_date}\n"
        signed_headers = "host;x-amz-content-sha256;x-amz-date"
        canonical_request = f"{method}\n{uri}\n{query}\n{canonical_headers}\n{signed_headers}\n{payload_hash}"
        scope = f"{date_stamp}/{self._region}/s3/aws4_request"
        string_to_sign = (
            f"AWS4-HMAC-SHA256\n{amz_date}\n{scope}\n"
            f"{hashlib.sha256(canonical_request.encode('utf-8')).hexdigest()}"
        )
        k_date = self._hmac(("AWS4" + self._secret_key).encode("utf-8"), date_stamp)
        k_region = self._hmac(k_date, self._region)
        k_service = self._hmac(k_region, "s3")
        k_signing = self._hmac(k_service, "aws4_request")
        signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

        return {
            "Host": host,
            "x-amz-date": amz_date,
            "x-amz-content-sha256": payload_hash,
            "Authorization": (
                f"AWS4-HMAC-SHA256 Credential={self._access_key}/{scope}, "
                f"SignedHeaders={signed_headers}, Signature={signature}"
            ),
            "User-Agent": "GitHub-Token-Manager",
        }

    def _request(self, method: str, key: str, query: str = "", payload: bytes = b"") -> bytes:
        base_path = urllib.parse.urlparse(self._endpoint).path.rstrip("/")
        clean_key = key.strip().lstrip("/")
        path = f"{base_path}/{self._bucket}/{urllib.parse.quote(clean_key, safe='/')}" if clean_key else f"{base_path}/{self._bucket}"
        url = f"{self._endpoint}/{self._bucket}/{urllib.parse.quote(clean_key, safe='/')}" if clean_key else f"{self._endpoint}/{self._bucket}"
        if query:
            url = f"{url}?{query}"
        headers = self._signed_headers(method, path, query, payload)
        req = urllib.request.Request(url, data=payload if method == "PUT" else None, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            raise NetworkError(f"{self._label.upper()} devolvió HTTP {exc.code} en {method}") from exc
        except urllib.error.URLError as exc:
            raise NetworkError(f"Error de red conectando a {self._label.upper()} ({exc.reason})") from exc

    def upload_encrypted_bundle(self, encrypted_path: str, remote_key: str) -> dict:
        src = Path(encrypted_path)
        if not src.is_file():
            raise UsageError("NOT_FOUND", f"No existe el paquete cifrado: {src}")
        payload = src.read_bytes()
        clean_key = remote_key.strip().lstrip("/")
        self._request("PUT", clean_key, payload=payload)
        return {
            "uploaded": True,
            "provider": self._label,
            "remote_key": clean_key,
            "sha256": hashlib.sha256(payload).hexdigest().lower(),
            "size_bytes": len(payload),
        }

    def list_remote_bundles(self, prefix: str = "") -> list[dict]:
        q = f"list-type=2&prefix={urllib.parse.quote(prefix.strip().lstrip('/'), safe='')}" if prefix else "list-type=2"
        raw = self._request("GET", "", query=q)
        try:
            root = ET.fromstring(raw)
        except ET.ParseError:
            return []
        items: list[dict] = []
        for elem in root.iter():
            if elem.tag.lower().endswith("contents"):
                key_val = ""
                size_val = 0
                for child in elem:
                    t = child.tag.lower()
                    if t.endswith("key") and child.text:
                        key_val = child.text
                    elif t.endswith("size") and child.text and child.text.isdigit():
                        size_val = int(child.text)
                if key_val.endswith(".gtmenc"):
                    items.append({"remote_key": key_val, "size_bytes": size_val})
        return items

    def download_encrypted_bundle(self, remote_key: str, dest_path: str) -> dict:
        clean_key = remote_key.strip().lstrip("/")
        data = self._request("GET", clean_key)
        dst = Path(dest_path)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        return {
            "downloaded": True,
            "remote_key": clean_key,
            "local_path": str(dst),
            "sha256": hashlib.sha256(data).hexdigest().lower(),
        }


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
