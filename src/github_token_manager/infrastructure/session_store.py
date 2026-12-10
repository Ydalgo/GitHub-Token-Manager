# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Almacenamiento seguro de la sesión de usuario (ADR-0005).

En Windows cifra el token con DPAPI (`CryptProtectData` / `CryptUnprotectData`)
vinculado al usuario actual, sin dependencias externas. En POSIX guarda el
archivo con permisos `0600` dentro del directorio de datos de usuario.
El contenido del token nunca se registra ni se incluye en mensajes de error.
"""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from github_token_manager.application.ports import SessionStore
from github_token_manager.errors import InternalError, UsageError

_CRYPTPROTECT_UI_FORBIDDEN = 0x01
_PROFILE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")


def normalize_profile(profile: str | None) -> str:
    """Valida y normaliza el nombre de perfil para rutas de archivo."""
    if not profile or profile == "default":
        return "default"
    cleaned = profile.strip().lower()
    if not _PROFILE_RE.match(cleaned):
        raise UsageError(
            "INVALID_ARGUMENT",
            "Nombre de perfil inválido: usa solo minúsculas, números, '-' o '_'",
        )
    return cleaned


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _dpapi_protect(raw: bytes) -> bytes:
    """Cifra bytes con Windows DPAPI para el usuario actual."""
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    in_buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = _DataBlob(len(raw), in_buf)
    out_blob = _DataBlob()
    if not crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    ):
        raise InternalError("No se pudo cifrar la sesión con DPAPI")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(cipher: bytes) -> bytes:
    """Descifra bytes protegidos con Windows DPAPI."""
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    in_buf = ctypes.create_string_buffer(cipher, len(cipher))
    in_blob = _DataBlob(len(cipher), in_buf)
    out_blob = _DataBlob()
    if not crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    ):
        raise UsageError(
            "CONFIG_ERROR",
            "La sesión guardada no es legible; vuelve a ejecutar 'gtm login'",
        )
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


class FileSessionStore(SessionStore):
    """Persiste el token de sesión en `session.dat` (o `session_<perfil>.dat`) con TTL local."""

    DEFAULT_FILENAME = "session.dat"
    DEFAULT_TTL_SECONDS = 3600

    def __init__(self, data_dir: str, profile: str = "default", ttl_seconds: int | None = None) -> None:
        self._data_dir = Path(data_dir)
        self._profile = normalize_profile(profile)
        filename = self.DEFAULT_FILENAME if self._profile == "default" else f"session_{self._profile}.dat"
        self._file_path = self._data_dir / filename
        if ttl_seconds is not None:
            self._ttl_seconds = int(ttl_seconds)
        else:
            try:
                self._ttl_seconds = int(os.environ.get("GTM_SESSION_TTL", str(self.DEFAULT_TTL_SECONDS)))
            except ValueError:
                self._ttl_seconds = self.DEFAULT_TTL_SECONDS

    def save(self, token: str) -> None:
        if not token:
            raise UsageError("CONFIG_ERROR", "El token de sesión no puede estar vacío")
        self._data_dir.mkdir(parents=True, exist_ok=True)
        expires_at = (datetime.now(timezone.utc) + timedelta(seconds=self._ttl_seconds)).isoformat()
        raw = json.dumps({"token": token, "expires_at": expires_at}, ensure_ascii=False).encode("utf-8")
        if os.name == "nt":
            payload = base64.b64encode(_dpapi_protect(raw))
            self._file_path.write_bytes(payload)
            return

        fd = os.open(self._file_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, raw)
        finally:
            os.close(fd)
        os.chmod(self._file_path, 0o600)

    def load(self) -> str | None:
        if not self._file_path.is_file():
            return None
        try:
            content = self._file_path.read_bytes()
        except OSError as exc:
            raise UsageError("CONFIG_ERROR", f"No se pudo leer la sesión ({type(exc).__name__})")
        if not content:
            return None
        if os.name == "nt":
            try:
                cipher = base64.b64decode(content, validate=True)
            except ValueError:
                raise UsageError(
                    "CONFIG_ERROR",
                    "La sesión guardada está dañada; vuelve a ejecutar 'gtm login'",
                )
            raw = _dpapi_unprotect(cipher)
        else:
            raw = content
        try:
            decoded = raw.decode("utf-8").strip()
        except UnicodeDecodeError:
            raise UsageError(
                "CONFIG_ERROR",
                "La sesión guardada no es válida; vuelve a ejecutar 'gtm login'",
            )
        if not decoded:
            return None
        if decoded.startswith("{"):
            try:
                obj = json.loads(decoded)
            except ValueError:
                raise UsageError("CONFIG_ERROR", "La sesión guardada está dañada; vuelve a ejecutar 'gtm login'")
            exp_raw = obj.get("expires_at")
            if exp_raw:
                try:
                    exp_dt = datetime.fromisoformat(str(exp_raw).replace("Z", "+00:00"))
                    if exp_dt.tzinfo is None:
                        exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                    if datetime.now(timezone.utc) >= exp_dt:
                        self.clear()
                        return None
                except ValueError:
                    self.clear()
                    return None
            token = obj.get("token")
            return str(token).strip() if token else None
        return decoded

    def clear(self) -> None:
        self._file_path.unlink(missing_ok=True)


class FileInstallationTokenCache:
    """Caché cifrada de tokens de instalación para reutilizarlos antes de caducar."""

    def __init__(self, data_dir: str, profile: str = "default") -> None:
        self._data_dir = Path(data_dir)
        self._profile = normalize_profile(profile)
        filename = "app_token_cache.dat" if self._profile == "default" else f"app_token_cache_{self._profile}.dat"
        self._file_path = self._data_dir / filename

    def save_entry(self, entry: dict) -> None:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(entry, ensure_ascii=False).encode("utf-8")
        if os.name == "nt":
            self._file_path.write_bytes(base64.b64encode(_dpapi_protect(raw)))
            return
        fd = os.open(self._file_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, raw)
        finally:
            os.close(fd)
        os.chmod(self._file_path, 0o600)

    def load_entry(self) -> dict | None:
        if not self._file_path.is_file():
            return None
        try:
            content = self._file_path.read_bytes()
        except OSError:
            return None
        if not content:
            return None
        try:
            raw = _dpapi_unprotect(base64.b64decode(content, validate=True)) if os.name == "nt" else content
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError, UsageError):
            return None
        return data if isinstance(data, dict) else None

    def clear(self) -> None:
        self._file_path.unlink(missing_ok=True)


class ProjectBindingStore:
    """Asocia carpetas de proyecto con perfiles de `gtm` en `projects.json` (sin secretos)."""

    DEFAULT_FILENAME = "projects.json"

    def __init__(self, data_dir: str) -> None:
        self._data_dir = Path(data_dir)
        self._file_path = self._data_dir / self.DEFAULT_FILENAME

    @staticmethod
    def _norm_path(project_dir: str | Path) -> str:
        resolved = str(Path(project_dir).expanduser().resolve())
        return resolved.lower() if os.name == "nt" else resolved

    def list_bindings(self) -> dict[str, str]:
        try:
            if not self._file_path.is_file():
                return {}
            data = json.loads(self._file_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def bind(self, project_dir: str | Path, profile: str) -> dict[str, str]:
        norm_profile = normalize_profile(profile)
        key = self._norm_path(project_dir)
        bindings = self.list_bindings()
        bindings[key] = norm_profile
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._file_path.write_text(json.dumps(bindings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return {"path": key, "profile": norm_profile}

    def unbind(self, project_dir: str | Path) -> bool:
        key = self._norm_path(project_dir)
        bindings = self.list_bindings()
        if key not in bindings:
            return False
        del bindings[key]
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._file_path.write_text(json.dumps(bindings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return True

    def resolve_profile(self, cwd: str | Path) -> str | None:
        bindings = self.list_bindings()
        if not bindings:
            return None
        current = Path(cwd).expanduser().resolve()
        for candidate in (current, *current.parents):
            key = self._norm_path(candidate)
            if key in bindings:
                return bindings[key]
        return None
