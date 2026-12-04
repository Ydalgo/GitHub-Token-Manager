"""Reloj del sistema para la capa de infraestructura."""

from __future__ import annotations

from datetime import datetime, timezone

from github_token_manager.application.ports import Clock


class SystemClock(Clock):
    """Devuelve la hora actual del sistema en UTC."""

    def now(self) -> datetime:
        return datetime.now(timezone.utc)