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
import os
from pathlib import Path

from github_token_manager.application.ports import SessionStore
from github_token_manager.errors import InternalError, UsageError

_CRYPTPROTECT_UI_FORBIDDEN = 0x01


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
    """Persiste el token de sesión en `session.dat` dentro de `data_dir`."""

    DEFAULT_FILENAME = "session.dat"

    def __init__(self, data_dir: str) -> None:
        self._data_dir = Path(data_dir)
        self._file_path = self._data_dir / self.DEFAULT_FILENAME

    def save(self, token: str) -> None:
        if not token:
            raise UsageError("CONFIG_ERROR", "El token de sesión no puede estar vacío")
        self._data_dir.mkdir(parents=True, exist_ok=True)
        raw = token.encode("utf-8")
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
            token = raw.decode("utf-8").strip()
        except UnicodeDecodeError:
            raise UsageError(
                "CONFIG_ERROR",
                "La sesión guardada no es válida; vuelve a ejecutar 'gtm login'",
            )
        return token or None

    def clear(self) -> None:
        self._file_path.unlink(missing_ok=True)
