# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Servicio local aislado gtm-broker para custodia Nivel 3 del .pem (ADR-0009)."""

from __future__ import annotations

import hmac
import json
import os
import secrets
import socket
import threading
from datetime import datetime, timezone
from pathlib import Path

from github_token_manager.application.ports import TokenSigner
from github_token_manager.errors import UsageError
from github_token_manager.infrastructure.pem_store import unseal_pem_bytes
from github_token_manager.infrastructure.session_store import _dpapi_protect, _dpapi_unprotect


class BrokerDescriptorStore:
    """Guarda el puerto y secreto efímero del broker local en ejecución."""

    def __init__(self, data_dir: str | Path, profile: str = "default") -> None:
        self._dir = Path(data_dir)
        suffix = "" if profile == "default" else f"_{profile}"
        self._path = self._dir / f"broker{suffix}.dat"

    def save(self, host: str, port: int, auth_secret: str) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        raw = json.dumps({"host": host, "port": port, "auth_secret": auth_secret}).encode("utf-8")
        if os.name == "nt":
            self._path.write_bytes(_dpapi_protect(raw))
        else:
            self._path.write_bytes(raw)
            os.chmod(self._path, 0o600)

    def load(self) -> dict | None:
        if not self._path.is_file():
            return None
        raw = self._path.read_bytes()
        try:
            decoded = _dpapi_unprotect(raw) if os.name == "nt" else raw
            return json.loads(decoded.decode("utf-8"))
        except Exception:
            return None

    def clear(self) -> None:
        self._path.unlink(missing_ok=True)


class GtmBrokerServer:
    """Servicio aislado que custodia el .pem y firma JWTs sin exponer la clave."""

    def __init__(
        self,
        pem_path: str | Path,
        signer: TokenSigner,
        descriptor_store: BrokerDescriptorStore,
        port: int = 0,
    ) -> None:
        self._pem_path = Path(pem_path)
        self._signer = signer
        self._descriptor_store = descriptor_store
        self._auth_secret = secrets.token_hex(32)
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.requested_port = int(port)
        self.port_fallback = False
        try:
            self._sock.bind(("127.0.0.1", self.requested_port))
        except OSError:
            if self.requested_port == 0:
                raise
            # Si el puerto solicitado está ocupado, asigna uno libre dinámicamente.
            self._sock.bind(("127.0.0.1", 0))
            self.port_fallback = True
        self._sock.listen(16)
        self.port = int(self._sock.getsockname()[1])
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start_background(self) -> dict:
        self._descriptor_store.save("127.0.0.1", self.port, self._auth_secret)
        self._thread = threading.Thread(target=self._serve_loop, daemon=True)
        self._thread.start()
        return {
            "running": True,
            "host": "127.0.0.1",
            "port": self.port,
            "requested_port": self.requested_port,
            "port_fallback": self.port_fallback,
        }

    def _serve_loop(self) -> None:
        self._sock.settimeout(0.2)
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                self._handle_client(conn)

    def _handle_client(self, conn: socket.socket) -> None:
        try:
            raw = conn.recv(8192).decode("utf-8", errors="replace").strip()
            req = json.loads(raw)
            if not hmac.compare_digest(str(req.get("auth", "")), self._auth_secret):
                conn.sendall(json.dumps({"ok": False, "error": "UNAUTHORIZED"}).encode("utf-8"))
                return
            action = req.get("action")
            if action == "status":
                conn.sendall(json.dumps({"ok": True, "status": "running", "port": self.port}).encode("utf-8"))
                return
            if action == "sign_jwt":
                app_id = str(req.get("app_id", "")).strip()
                if not app_id:
                    conn.sendall(json.dumps({"ok": False, "error": "MISSING_APP_ID"}).encode("utf-8"))
                    return
                pem_bytes = unseal_pem_bytes(self._pem_path.read_bytes())
                jwt_tok = self._signer.sign_app_jwt(app_id, pem_bytes, datetime.now(timezone.utc))
                conn.sendall(json.dumps({"ok": True, "jwt": jwt_tok}).encode("utf-8"))
                return
            conn.sendall(json.dumps({"ok": False, "error": "UNKNOWN_ACTION"}).encode("utf-8"))
        except Exception as exc:
            try:
                conn.sendall(json.dumps({"ok": False, "error": type(exc).__name__}).encode("utf-8"))
            except OSError:
                pass

    def stop(self) -> None:
        self._stop.set()
        try:
            self._sock.close()
        except OSError:
            pass
        if self._thread is not None:
            self._thread.join(timeout=2)
        self._descriptor_store.clear()


class BrokerTokenSigner(TokenSigner):
    """Cliente de firma que delega en GtmBrokerServer sin tocar el .pem."""

    def __init__(self, descriptor_store: BrokerDescriptorStore) -> None:
        self._store = descriptor_store

    def _rpc(self, payload: dict) -> dict:
        desc = self._store.load()
        if not desc:
            raise UsageError("CONFIG_ERROR", "El servicio gtm-broker no está en ejecución; usa 'gtm broker start'")
        req = {**payload, "auth": desc["auth_secret"]}
        with socket.create_connection((desc["host"], int(desc["port"])), timeout=5) as sock:
            sock.sendall(json.dumps(req).encode("utf-8"))
            resp = json.loads(sock.recv(16384).decode("utf-8"))
        if not resp.get("ok"):
            raise UsageError("CONFIG_ERROR", f"Error en gtm-broker: {resp.get('error')}")
        return resp

    def status(self) -> dict:
        return self._rpc({"action": "status"})

    def sign_app_jwt(self, app_id: str, private_key_pem: bytes, now: datetime) -> str:
        del private_key_pem, now
        return str(self._rpc({"action": "sign_jwt", "app_id": app_id})["jwt"])
