# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Modelos de dominio de GitHub Token Manager.

Esta capa no importa nada del proyecto y no realiza operaciones de
entrada y salida. Solo contiene modelos y reglas puras.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SystemInfo:
    """Información de base del sistema y del intérprete.

    Es un modelo de datos puro; no contiene credenciales ni realiza
    operaciones de entrada y salida.
    """

    os_name: str
    arch: str
    machine: str
    python_version: str
    config_dir: str
    data_dir: str

    @property
    def display_kind(self) -> str:
        """Etiqueta breve para mostrar por consola, sin secretos."""
        return f"{self.os_name}/{self.arch}"