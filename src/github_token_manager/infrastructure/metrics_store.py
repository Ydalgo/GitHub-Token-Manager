# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Almacén local ligero (sin secretos) de métricas de beneficio y coste de GTM.

Registra eventos en ``<data_dir>/metrics.jsonl`` en modo append-only.
Falla en silencio ante errores de E/S o permisos en entornos restringidos (sandbox).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Ahorros conservadores estimados frente a flujos manuales / verbosos equivalentes.
_COMMANDS_SAVED_BY_CMD: dict[str, int] = {
    "ship": 2,    # add + commit + push en 1 llamada
    "status": 1,  # evita git status + git branch + contrib-check
    "start": 1,
}

_TOKENS_SAVED_BY_CMD: dict[str, int] = {
    "ship": 180,
    "status": 140,
    "git.summary": 140,
}


class MetricsStore:
    """Persiste eventos crudos JSONL y calcula resúmenes de beneficio/coste."""

    def __init__(self, data_dir: str | Path, profile: str = "default") -> None:
        self._data_dir = Path(data_dir)
        self._profile = profile or "default"
        if self._profile == "default":
            self._path = self._data_dir / "metrics.jsonl"
        else:
            self._path = self._data_dir / "profiles" / self._profile / "metrics.jsonl"

    @property
    def path(self) -> Path:
        return self._path

    def record(
        self,
        command: str,
        ok: bool,
        duration_ms: int,
        output_bytes: int = 0,
        commands_saved: int | None = None,
        estimated_tokens_saved: int | None = None,
    ) -> dict[str, Any] | None:
        """Añade un evento crudo (sin secretos ni argumentos). Nunca lanza OSError."""
        cmd_key = (command or "unknown").strip()[:64]
        saved_cmds = _COMMANDS_SAVED_BY_CMD.get(cmd_key, 0) if commands_saved is None else max(0, int(commands_saved))
        saved_toks = (
            _TOKENS_SAVED_BY_CMD.get(cmd_key, 0)
            if estimated_tokens_saved is None
            else max(0, int(estimated_tokens_saved))
        )
        out_b = max(0, int(output_bytes))
        entry: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "command": cmd_key,
            "ok": bool(ok),
            "duration_ms": max(0, int(duration_ms)),
            "output_bytes": out_b,
            "estimated_tokens_out": (out_b + 3) // 4 if out_b else 0,
            "commands_saved": saved_cmds if ok else 0,
            "estimated_tokens_saved": saved_toks if ok else 0,
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n")
            return entry
        except (OSError, PermissionError):
            return None

    def summary(self, limit_recent: int = 10) -> dict[str, Any]:
        """Devuelve métricas agregadas de beneficio y coste a partir de los eventos crudos."""
        events: list[dict[str, Any]] = []
        readable = True
        if self._path.is_file():
            try:
                for line in self._path.read_text(encoding="utf-8").splitlines():
                    raw = line.strip()
                    if not raw:
                        continue
                    try:
                        item = json.loads(raw)
                        if isinstance(item, dict):
                            events.append(item)
                    except ValueError:
                        continue
            except (OSError, PermissionError):
                readable = False

        total = len(events)
        ok_count = sum(1 for e in events if e.get("ok"))
        fail_count = total - ok_count
        total_ms = sum(int(e.get("duration_ms") or 0) for e in events)
        total_bytes = sum(int(e.get("output_bytes") or 0) for e in events)
        total_tokens_out = sum(int(e.get("estimated_tokens_out") or 0) for e in events)
        total_cmds_saved = sum(int(e.get("commands_saved") or 0) for e in events)
        total_tokens_saved = sum(int(e.get("estimated_tokens_saved") or 0) for e in events)

        by_command: dict[str, dict[str, int]] = {}
        for e in events:
            name = str(e.get("command") or "unknown")
            bucket = by_command.setdefault(
                name,
                {"calls": 0, "ok": 0, "duration_ms": 0, "commands_saved": 0, "tokens_saved": 0},
            )
            bucket["calls"] += 1
            if e.get("ok"):
                bucket["ok"] += 1
            bucket["duration_ms"] += int(e.get("duration_ms") or 0)
            bucket["commands_saved"] += int(e.get("commands_saved") or 0)
            bucket["tokens_saved"] += int(e.get("estimated_tokens_saved") or 0)

        recent = events[-max(0, int(limit_recent)):] if limit_recent else []
        return {
            "metrics_file": str(self._path),
            "readable": readable,
            "total_calls": total,
            "ok_calls": ok_count,
            "failed_calls": fail_count,
            "success_rate": round((ok_count / total) * 100.0, 1) if total else 0.0,
            "beneficios": {
                "comandos_evitados": total_cmds_saved,
                "tokens_ahorrados_estimados": total_tokens_saved,
                "tokens_netos_ahorrados_estimados": total_tokens_saved - total_tokens_out,
            },
            "costes": {
                "latencia_total_ms": total_ms,
                "latencia_media_ms": round(total_ms / total, 1) if total else 0.0,
                "bytes_salida": total_bytes,
                "tokens_salida_estimados": total_tokens_out,
            },
            "por_comando": by_command,
            "recientes": recent,
            "nota": "Sin secretos ni argumentos. Estimaciones de tokens basadas en ~4 bytes/token y flujos equivalentes.",
        }
