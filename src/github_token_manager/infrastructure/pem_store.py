# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Custodia cifrada del archivo .pem, exportación segura y captura en Descargas (ADR-0009)."""

from __future__ import annotations

import base64
import json
import os
import tempfile
import time
import webbrowser
from pathlib import Path

from github_token_manager.errors import UsageError
from github_token_manager.infrastructure.cloud_crypto import decrypt_file, encrypt_file
from github_token_manager.infrastructure.session_store import _dpapi_protect, _dpapi_unprotect

_DPAPI_PREFIX = b"GTMPEM_DPAPI1:"
_POSIX_PREFIX = b"GTMPEM_POSIX1:"


def _validate_pem(data: bytes) -> None:
    if b"-----BEGIN" not in data or b"PRIVATE KEY" not in data:
        raise UsageError("CONFIG_ERROR", "El archivo indicado no contiene una clave privada en formato PEM")


def seal_pem_level2(
    pem_bytes: bytes,
    target_dir: str | Path,
    passphrase: str,
    profile: str = "default",
) -> Path:
    """Sella el PEM en Nivel 2 (.pem.l2) cifrado con AES-256-GCM derivado de frase/PIN."""
    _validate_pem(pem_bytes)
    if len(passphrase) < 8:
        raise UsageError("INVALID_ARGUMENT", "La frase/PIN de Nivel 2 debe tener al menos 8 caracteres")
    out_dir = Path(target_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    name = "app.pem.l2" if profile == "default" else f"app_{profile}.pem.l2"
    out_path = out_dir / name

    with tempfile.NamedTemporaryFile(prefix="gtm_l2_", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        tmp_path.write_bytes(pem_bytes)
        encrypt_file(tmp_path, out_path, passphrase.encode("utf-8"))
        if os.name != "nt":
            os.chmod(out_path, 0o600)
        return out_path
    finally:
        tmp_path.unlink(missing_ok=True)


def unseal_pem_level2(l2_path: str | Path, passphrase: str) -> bytes:
    """Descifra en memoria un archivo Nivel 2 (.pem.l2) usando la frase de jornada."""
    src = Path(l2_path)
    if not src.is_file():
        raise UsageError("CONFIG_ERROR", f"No se encuentra la clave Nivel 2 en: {src}")
    with tempfile.NamedTemporaryFile(prefix="gtm_l2_dec_", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        decrypt_file(src, tmp_path, passphrase.encode("utf-8"))
        data = tmp_path.read_bytes()
        _validate_pem(data)
        return data
    finally:
        tmp_path.unlink(missing_ok=True)


class PemUnlockSessionStore:
    """Custodia temporal de la sesión de jornada (1-2 h) para Nivel 2."""

    def __init__(self, data_dir: str | Path, profile: str = "default") -> None:
        self._dir = Path(data_dir)
        self._profile = profile
        suffix = "" if profile == "default" else f"_{profile}"
        self._path = self._dir / f"pem_unlock{suffix}.dat"

    def unlock(self, l2_path: str | Path, passphrase: str, ttl_seconds: int = 7200) -> dict:
        from datetime import datetime, timedelta, timezone

        if ttl_seconds < 60 or ttl_seconds > 43200:
            raise UsageError("INVALID_ARGUMENT", "El TTL de jornada debe estar entre 60 y 43200 segundos")
        # Verifica primero que la passphrase descifra realmente el .pem.l2
        unseal_pem_level2(l2_path, passphrase)
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)
        payload = json.dumps({"passphrase": passphrase, "expires_at": expires_at.isoformat()}).encode("utf-8")
        self._dir.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            self._path.write_bytes(_dpapi_protect(payload))
        else:
            self._path.write_bytes(payload)
            os.chmod(self._path, 0o600)
        return {"unlocked": True, "profile": self._profile, "expires_at": expires_at.isoformat()}

    def lock(self) -> dict:
        existed = self._path.is_file()
        self._path.unlink(missing_ok=True)
        return {"locked": True, "profile": self._profile, "cleared_session": existed}

    def load_passphrase(self) -> str | None:
        from datetime import datetime, timezone

        if not self._path.is_file():
            return None
        raw = self._path.read_bytes()
        try:
            decoded = _dpapi_unprotect(raw) if os.name == "nt" else raw
            data = json.loads(decoded.decode("utf-8"))
            exp = datetime.fromisoformat(str(data["expires_at"]))
            if datetime.now(timezone.utc) >= exp:
                self._path.unlink(missing_ok=True)
                return None
            return str(data["passphrase"])
        except Exception:
            self._path.unlink(missing_ok=True)
            return None


def unseal_pem_bytes(raw: bytes) -> bytes:
    """Devuelve el PEM en memoria a partir de un archivo sellado o PEM clásico."""
    if raw.startswith(_DPAPI_PREFIX):
        if os.name != "nt":
            raise UsageError("CONFIG_ERROR", "Este archivo .pem.dat fue cifrado con Windows DPAPI")
        try:
            data = _dpapi_unprotect(raw[len(_DPAPI_PREFIX) :])
        except Exception as exc:
            raise UsageError("CONFIG_ERROR", "No se pudo descifrar la clave privada DPAPI") from exc
        _validate_pem(data)
        return data

    if raw.startswith(_POSIX_PREFIX):
        try:
            data = base64.b64decode(raw[len(_POSIX_PREFIX) :])
        except Exception as exc:
            raise UsageError("CONFIG_ERROR", "No se pudo decodificar la clave privada sellada") from exc
        _validate_pem(data)
        return data

    _validate_pem(raw)
    return raw


def seal_pem(pem_bytes: bytes, target_dir: str | Path, profile: str = "default") -> Path:
    """Sella el PEM cifrado en disco (`app_<perfil>.pem.dat`) sin dejar copia en claro."""
    _validate_pem(pem_bytes)
    out_dir = Path(target_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    name = "app.pem.dat" if profile == "default" else f"app_{profile}.pem.dat"
    out_path = out_dir / name

    if os.name == "nt":
        payload = _DPAPI_PREFIX + _dpapi_protect(pem_bytes)
        out_path.write_bytes(payload)
    else:
        payload = _POSIX_PREFIX + base64.b64encode(pem_bytes)
        out_path.write_bytes(payload)
        os.chmod(out_path, 0o600)
    return out_path


def export_encrypted_pem(pem_source_path: str | Path, export_path: str | Path, passphrase: str) -> dict:
    """Exporta la clave privada a un paquete portable `.gtmenc` cifrado con AES-256-GCM."""
    if len(passphrase) < 12:
        raise UsageError("INVALID_ARGUMENT", "La frase de exportación debe tener al menos 12 caracteres")
    src = Path(pem_source_path)
    if not src.is_file():
        raise UsageError("NOT_FOUND", f"No existe la clave privada en: {src}")
    pem_bytes = unseal_pem_bytes(src.read_bytes())

    with tempfile.NamedTemporaryFile(prefix="gtm_exp_", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        tmp_path.write_bytes(pem_bytes)
        info = encrypt_file(tmp_path, export_path, passphrase.encode("utf-8"))
        return {"exported": True, "export_path": info["encrypted_path"], "sha256": info["sha256"]}
    finally:
        tmp_path.unlink(missing_ok=True)


def import_encrypted_pem(
    export_path: str | Path,
    passphrase: str,
    config_dir: str | Path,
    profile: str = "default",
) -> dict:
    """Importa un paquete `.gtmenc`, lo sella localmente en `.pem.dat` y actualiza config.json."""
    src = Path(export_path)
    if not src.is_file():
        raise UsageError("NOT_FOUND", f"No existe el paquete cifrado: {src}")

    with tempfile.NamedTemporaryFile(prefix="gtm_imp_", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        decrypt_file(src, tmp_path, passphrase.encode("utf-8"))
        pem_bytes = tmp_path.read_bytes()
    finally:
        tmp_path.unlink(missing_ok=True)

    sealed_path = seal_pem(pem_bytes, config_dir, profile=profile)
    cfg_path = _update_config_key_path(Path(config_dir), profile, sealed_path)
    return {
        "imported": True,
        "sealed_key_path": str(sealed_path),
        "config_path": str(cfg_path),
    }


def _update_config_key_path(config_dir: Path, profile: str, sealed_path: Path) -> Path:
    config_dir.mkdir(parents=True, exist_ok=True)
    cfg_name = "config.json" if profile == "default" else f"config_{profile}.json"
    cfg_path = config_dir / cfg_name
    existing: dict = {}
    if cfg_path.is_file():
        try:
            existing = json.loads(cfg_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            existing = {}
    existing["private_key_path"] = str(sealed_path)
    cfg_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return cfg_path


def capture_pem_from_downloads(
    downloads_dir: str | Path,
    config_dir: str | Path,
    profile: str = "default",
    app_slug: str | None = None,
    open_browser=webbrowser.open,
    notify=None,
    timeout_seconds: int = 120,
    poll_interval: float = 0.5,
) -> dict:
    """Abre la configuración de la App en GitHub, captura el nuevo .pem de Descargas, lo cifra y borra el claro."""
    notify_fn = notify or (lambda _msg: None)
    dl_dir = Path(downloads_dir)
    if not dl_dir.is_dir():
        raise UsageError("NOT_FOUND", f"No existe la carpeta de Descargas: {dl_dir}")

    before = {p.resolve() for p in dl_dir.glob("*.pem")}
    url = f"https://github.com/settings/apps/{app_slug}" if app_slug else "https://github.com/settings/apps"
    notify_fn(f"Abre en tu navegador y pulsa 'Generate a private key': {url}")
    if open_browser is not None:
        try:
            open_browser(url)
        except Exception:
            pass

    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        for candidate in sorted(dl_dir.glob("*.pem"), key=lambda p: p.stat().st_mtime, reverse=True):
            resolved = candidate.resolve()
            if resolved in before:
                continue
            try:
                raw = candidate.read_bytes()
            except OSError:
                continue
            if b"-----BEGIN" in raw and b"PRIVATE KEY" in raw:
                sealed_path = seal_pem(raw, config_dir, profile=profile)
                candidate.unlink(missing_ok=True)
                cfg_path = _update_config_key_path(Path(config_dir), profile, sealed_path)
                return {
                    "captured": True,
                    "deleted_plaintext_download": True,
                    "sealed_key_path": str(sealed_path),
                    "config_path": str(cfg_path),
                }
        time.sleep(poll_interval)

    raise UsageError("CONFIG_ERROR", "Tiempo agotado esperando la descarga del nuevo .pem en Descargas")
