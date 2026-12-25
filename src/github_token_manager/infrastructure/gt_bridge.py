# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Puente ligero para delegación no bloqueante de operaciones largas a Guarda-Tokens (`gt`)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

DEFAULT_GT_API_URL = "http://127.0.0.1:8765"


def _gt_api_base() -> str:
    return os.environ.get("GT_API_URL", DEFAULT_GT_API_URL).strip().rstrip("/")


def submit_job_to_gt(
    command: list[str],
    correlation: str,
    cwd: str | None = None,
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Envía un trabajo largo a `POST /api/job` de `gt` para ejecución no bloqueante.

    Si `gt` acepta el trabajo con HTTP 202 (`FINALIZAR_TURNO`), devuelve el estado
    asíncrono sin realizar polling para que el agente cierre el turno y continúe en paralelo.
    Si el servidor de `gt` no responde, devuelve `accepted=False` para permitir fallback local.
    """
    api_url = f"{_gt_api_base()}/api/job"
    payload = {
        "command": list(command),
        "correlacion": correlation,
        "cwd": cwd,
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        api_url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = int(getattr(resp, "status", 200))
            raw = resp.read().decode("utf-8", errors="replace").strip()
            data = json.loads(raw) if raw else {}
            if status == 202:
                return {
                    "accepted": True,
                    "status_code": 202,
                    "modo": "asincrono_gt",
                    "accion_agente": data.get("accion_agente", "FINALIZAR_TURNO"),
                    "polling_permitido": False,
                    "job_id": data.get("job_id") or data.get("id"),
                    "correlacion": data.get("correlacion") or correlation,
                    "gt_response": data,
                }
            return {
                "accepted": False,
                "status_code": status,
                "reason": "gt_respuesta_no_202",
                "gt_response": data,
            }
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return {
            "accepted": False,
            "status_code": None,
            "reason": f"gt_no_disponible:{type(exc).__name__}",
        }
