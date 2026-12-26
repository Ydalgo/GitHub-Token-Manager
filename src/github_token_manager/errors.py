# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Errores tipados y códigos de salida de GitHub Token Manager.

Define la correspondencia entre situaciones y códigos de salida según
el ADR-0003, sección 4.5 y 5.3. Los mensajes nunca deben incluir
tokens, claves privadas ni cabeceras de autorización.
"""

from __future__ import annotations

# Códigos de salida estables (ADR-0003).
EXIT_OK = 0
EXIT_USAGE_OR_CONFIG = 1
EXIT_AUTH_FAILED = 2
EXIT_NETWORK = 3
EXIT_FORBIDDEN = 4
EXIT_INTEGRITY = 5
EXIT_TOKEN_INVALID = 6
EXIT_INTERNAL = 7
EXIT_CANCELLED = 8


class AppError(Exception):
    """Error del dominio o de la aplicación con código de salida y clave.

    Atributos:
        exit_code: código de salida asociado.
        code: identificador estable del error, sin secretos.
    """

    exit_code: int
    code: str
    suggestion: str | None

    def __init__(self, code: str, message: str, exit_code: int, suggestion: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.exit_code = exit_code
        self.suggestion = suggestion


class UsageError(AppError):
    """Argumentos inválidos o configuración ausente o ilegible."""

    def __init__(self, code: str, message: str, suggestion: str | None = None) -> None:
        super().__init__(code, message, EXIT_USAGE_OR_CONFIG, suggestion=suggestion)


class InternalError(AppError):
    """Error interno no clasificado."""

    def __init__(self, message: str, suggestion: str | None = None) -> None:
        super().__init__("INTERNAL_ERROR", message, EXIT_INTERNAL, suggestion=suggestion)


class AuthError(AppError):
    """Credenciales de aplicación rechazadas por GitHub."""

    def __init__(self, message: str) -> None:
        super().__init__("AUTH_FAILED", message, EXIT_AUTH_FAILED)


class NetworkError(AppError):
    """Fallo de red o tiempo de espera al contactar con GitHub."""

    def __init__(self, message: str) -> None:
        super().__init__("NETWORK_ERROR", message, EXIT_NETWORK)


class ForbiddenError(AppError):
    """Permisos insuficientes o límite de peticiones alcanzado."""

    def __init__(self, message: str) -> None:
        super().__init__("FORBIDDEN", message, EXIT_FORBIDDEN)