# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Registro de auditoría local append-only encadenado con SHA-256 (anti-manipulación)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from github_token_manager.infrastructure.session_store import (
    normalize_profile,
    retry_on_permission_error,
)

_GENESIS_HASH = "0" * 64


class HashChainedAuditLog:
    """Registra eventos de ejecución sin secretos, encadenando cada entrada por SHA-256."""

    def __init__(self, data_dir: str | Path, profile: str = "default") -> None:
        self._dir = Path(data_dir)
        self._profile = normalize_profile(profile)
        suffix = "" if self._profile == "default" else f"_{self._profile}"
        self._path = self._dir / f"audit{suffix}.jsonl"

    def _last_hash(self) -> str:
        if not self._path.is_file():
            return _GENESIS_HASH
        lines = [ln for ln in self._path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
        if not lines:
            return _GENESIS_HASH
        try:
            return str(json.loads(lines[-1]).get("entry_hash", _GENESIS_HASH))
        except json.JSONDecodeError:
            return _GENESIS_HASH

    @staticmethod
    def _compute_hash(payload: dict) -> str:
        canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()

    def record(self, binary: str, subcommand: str, outcome: str, detail: str = "") -> dict:
        self._dir.mkdir(parents=True, exist_ok=True)

        def _append_entry() -> dict:
            prev = self._last_hash()
            core = {
                "ts": datetime.now(timezone.utc).isoformat(),
                "profile": self._profile,
                "binary": Path(binary).stem.lower() if binary else "",
                "subcommand": subcommand[:64],
                "outcome": outcome,
                "detail": detail[:160],
                "prev_hash": prev,
            }
            entry = {**core, "entry_hash": self._compute_hash(core)}
            with self._path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            return entry

        return retry_on_permission_error(_append_entry)

    def verify_chain(self) -> dict:
        if not self._path.is_file():
            return {"valid": True, "entries": 0, "path": str(self._path)}
        lines = [ln for ln in self._path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
        expected_prev = _GENESIS_HASH
        for idx, raw in enumerate(lines, start=1):
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                return {"valid": False, "broken_at_line": idx, "reason": "JSON inválido"}
            stored_hash = obj.pop("entry_hash", None)
            if obj.get("prev_hash") != expected_prev:
                return {"valid": False, "broken_at_line": idx, "reason": "prev_hash no coincide"}
            if self._compute_hash(obj) != stored_hash:
                return {"valid": False, "broken_at_line": idx, "reason": "entry_hash manipulado"}
            expected_prev = str(stored_hash)
        return {"valid": True, "entries": len(lines), "path": str(self._path)}
