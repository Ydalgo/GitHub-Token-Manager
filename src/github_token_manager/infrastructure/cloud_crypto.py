# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Cifrado autenticado en origen (AES-256-GCM) y custodia de clave por perfil (ADR-0008)."""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
from pathlib import Path

from github_token_manager.errors import UsageError
from github_token_manager.infrastructure.session_store import (
    _dpapi_protect,
    _dpapi_unprotect,
    normalize_profile,
)

_MAGIC = b"GTMENC1"
_SALT_LEN = 16
_NONCE_LEN = 12


def _require_crypto():
    try:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

        return AESGCM, PBKDF2HMAC, hashes
    except ImportError as exc:
        raise UsageError(
            "CONFIG_ERROR",
            "Falta 'cryptography' para cifrar respaldos en la nube. Instala con: pip install cryptography",
        ) from exc


def _derive_key(master_secret: bytes, salt: bytes) -> bytes:
    _, PBKDF2HMAC, hashes = _require_crypto()
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=200_000)
    return kdf.derive(master_secret)


def encrypt_file(src_path: str | Path, dst_path: str | Path, master_secret: bytes) -> dict:
    """Cifra un archivo en origen con AES-256-GCM y devuelve su huella SHA-256."""
    AESGCM, _, _ = _require_crypto()
    src = Path(src_path)
    dst = Path(dst_path)
    plaintext = src.read_bytes()
    salt = secrets.token_bytes(_SALT_LEN)
    nonce = secrets.token_bytes(_NONCE_LEN)
    key = _derive_key(master_secret, salt)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, _MAGIC)
    payload = _MAGIC + salt + nonce + ciphertext
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest().lower()
    return {"encrypted_path": str(dst), "size_bytes": len(payload), "sha256": digest}


def decrypt_file(src_path: str | Path, dst_path: str | Path, master_secret: bytes) -> dict:
    """Verifica y descifra un archivo `.gtmenc` en local."""
    AESGCM, _, _ = _require_crypto()
    src = Path(src_path)
    dst = Path(dst_path)
    raw = src.read_bytes()
    header_len = len(_MAGIC) + _SALT_LEN + _NONCE_LEN
    if len(raw) <= header_len or not raw.startswith(_MAGIC):
        raise UsageError("CONFIG_ERROR", "El archivo cifrado no tiene formato GTMENC1 válido")
    salt = raw[len(_MAGIC) : len(_MAGIC) + _SALT_LEN]
    nonce = raw[len(_MAGIC) + _SALT_LEN : header_len]
    ciphertext = raw[header_len:]
    key = _derive_key(master_secret, salt)
    try:
        plaintext = AESGCM(key).decrypt(nonce, ciphertext, _MAGIC)
    except Exception as exc:
        raise UsageError("CONFIG_ERROR", "No se pudo descifrar el paquete: clave incorrecta o archivo dañado") from exc
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(plaintext)
    return {"decrypted_path": str(dst), "size_bytes": len(plaintext)}


class CloudKeyStore:
    """Custodia cifrada de la clave maestra de respaldo en nube por perfil."""

    def __init__(self, data_dir: str | Path, profile: str = "default") -> None:
        self._dir = Path(data_dir)
        self._profile = normalize_profile(profile)
        suffix = "" if self._profile == "default" else f"_{self._profile}"
        self._path = self._dir / f"cloud_key{suffix}.dat"

    def save_secret(self, secret: bytes) -> dict:
        if len(secret) < 16:
            raise UsageError("INVALID_ARGUMENT", "La clave/frase de cifrado debe tener al menos 16 bytes")
        self._dir.mkdir(parents=True, exist_ok=True)
        raw = base64.b64encode(secret)
        if os.name == "nt":
            self._path.write_bytes(_dpapi_protect(raw))
        else:
            self._path.write_bytes(raw)
            os.chmod(self._path, 0o600)
        fp = hashlib.sha256(secret).hexdigest()[:16]
        return {"configured": True, "profile": self._profile, "key_fingerprint": fp}

    def generate_if_missing(self) -> dict:
        existing = self.load_secret()
        if existing is not None:
            return {
                "configured": True,
                "profile": self._profile,
                "already_exists": True,
                "key_fingerprint": hashlib.sha256(existing).hexdigest()[:16],
            }
        res = self.save_secret(secrets.token_bytes(32))
        res["already_exists"] = False
        return res

    def load_secret(self) -> bytes | None:
        if not self._path.is_file():
            return None
        raw = self._path.read_bytes()
        try:
            decoded = _dpapi_unprotect(raw) if os.name == "nt" else raw
            return base64.b64decode(decoded)
        except Exception as exc:
            raise UsageError("CONFIG_ERROR", "No se pudo leer la clave maestra de nube del perfil") from exc


class CloudCredentialStore:
    """Custodia cifrada de credenciales cloud (Nextcloud / Cloudflare R2 / S3) aislada de GitHub."""

    def __init__(self, data_dir: str | Path, profile: str = "default") -> None:
        self._dir = Path(data_dir)
        self._profile = normalize_profile(profile)
        suffix = "" if self._profile == "default" else f"_{self._profile}"
        self._path = self._dir / f"cloud_creds{suffix}.dat"

    def save_credentials(self, creds: dict[str, str]) -> dict:
        import json

        clean = {k: str(v).strip() for k, v in creds.items() if v is not None and str(v).strip()}
        if not clean:
            raise UsageError("INVALID_ARGUMENT", "Debes indicar al menos un campo de credencial cloud")
        self._dir.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(clean, ensure_ascii=False).encode("utf-8")
        if os.name == "nt":
            self._path.write_bytes(_dpapi_protect(raw))
        else:
            self._path.write_bytes(raw)
            os.chmod(self._path, 0o600)
        return {"configured": True, "profile": self._profile, "fields": sorted(clean.keys())}

    def load_credentials(self) -> dict[str, str] | None:
        import json

        if not self._path.is_file():
            return None
        raw = self._path.read_bytes()
        try:
            decoded = _dpapi_unprotect(raw) if os.name == "nt" else raw
            data = json.loads(decoded.decode("utf-8"))
            return {str(k): str(v) for k, v in data.items()}
        except Exception as exc:
            raise UsageError("CONFIG_ERROR", "No se pudieron leer las credenciales cloud del perfil") from exc
