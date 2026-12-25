# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Puente ligero para delegación no bloqueante de operaciones largas a Guarda-Tokens (`gt`).

Soporta descubrimiento dinámico del puerto/URL de `gt` para evitar colisiones
cuando el puerto por defecto está ocupado:
1. Variable de entorno `GT_API_URL`.
2. Archivo de descubrimiento (`GT_PORT_FILE` o rutas estándar de `guarda-tokens`).
3. Sondeo rápido de puertos locales candidatos (`8765`..`8768`).
"""

from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_GT_HOST = "127.0.0.1"
DEFAULT_GT_PORTS: tuple[int, ...] = (8765, 8766, 8767, 8768)
DEFAULT_GT_API_URL = f"http://{DEFAULT_GT_HOST}:{DEFAULT_GT_PORTS[0]}"


def find_free_local_port(host: str = DEFAULT_GT_HOST, preferred_port: int = 0) -> int:
    """Devuelve `preferred_port` si está libre o asigna dinámicamente un puerto efímero."""
    if preferred_port > 0:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind((host, preferred_port))
                return preferred_port
            except OSError:
                pass
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind((host, 0))
        return int(probe.getsockname()[1])


def _port_file_candidates(home: Path | None = None) -> list[Path]:
    candidates: list[Path] = []
    explicit = os.environ.get("GT_PORT_FILE", "").strip()
    if explicit:
        candidates.append(Path(explicit).expanduser())
    root = home or Path.home()
    candidates.extend(
        [
            root / ".local" / "share" / "guarda-tokens" / "api.json",
            root / ".guarda-tokens" / "api.json",
        ]
    )
    if home is None and os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app:
            candidates.append(Path(local_app) / "guarda-tokens" / "api.json")
    return candidates


def _url_from_port_file(path: Path) -> str | None:
    try:
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
        if not isinstance(data, dict):
            return None
        raw_url = str(data.get("url") or data.get("api_url") or "").strip().rstrip("/")
        if raw_url.startswith(("http://127.0.0.1:", "http://localhost:", "https://")):
            return raw_url
        port = data.get("port")
        host = str(data.get("host") or DEFAULT_GT_HOST).strip()
        if isinstance(port, int) and 1 <= port <= 65535 and host in ("127.0.0.1", "localhost"):
            return f"http://{host}:{port}"
    except (OSError, ValueError):
        return None
    return None


def resolve_gt_api_candidates(home: Path | None = None) -> list[str]:
    """Devuelve la lista ordenada de URLs candidatas para conectar dinámicamente con `gt`."""
    candidates: list[str] = []
    env_url = os.environ.get("GT_API_URL", "").strip().rstrip("/")
    if env_url:
        candidates.append(env_url)
    for port_file in _port_file_candidates(home=home):
        discovered = _url_from_port_file(port_file)
        if discovered and discovered not in candidates:
            candidates.append(discovered)
    for port in DEFAULT_GT_PORTS:
        url = f"http://{DEFAULT_GT_HOST}:{port}"
        if url not in candidates:
            candidates.append(url)
    return candidates


def _gt_api_base(home: Path | None = None) -> str:
    return resolve_gt_api_candidates(home=home)[0]


def submit_job_to_gt(
    command: list[str],
    correlation: str,
    cwd: str | None = None,
    timeout: float = 5.0,
    home: Path | None = None,
) -> dict[str, Any]:
    """Envía un trabajo largo a `POST /api/job` de `gt` probando URLs dinámicas.

    Si `gt` acepta el trabajo con HTTP 202 (`FINALIZAR_TURNO`), devuelve el estado
    asíncrono sin realizar polling para que el agente cierre el turno y continúe en paralelo.
    Si ningún puerto responde, devuelve `accepted=False` para permitir fallback local.
    """
    payload = {
        "command": list(command),
        "correlacion": correlation,
        "cwd": cwd,
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    last_reason = "gt_no_disponible"

    for base_url in resolve_gt_api_candidates(home=home):
        api_url = f"{base_url}/api/job"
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
                        "api_url": base_url,
                        "modo": "asincrono_gt",
                        "accion_agente": data.get("accion_agente", "FINALIZAR_TURNO"),
                        "polling_permitido": False,
                        "job_id": data.get("job_id") or data.get("id"),
                        "correlacion": data.get("correlacion") or correlation,
                        "gt_response": data,
                    }
                last_reason = f"gt_respuesta_no_202:{status}"
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            last_reason = f"gt_no_disponible:{type(exc).__name__}"
            continue

    return {
        "accepted": False,
        "status_code": None,
        "reason": last_reason,
    }
