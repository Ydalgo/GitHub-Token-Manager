# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Firmador de JWT de la aplicación GitHub.

Decisión aprobada en el ADR-0004: PyJWT con `cryptography` detrás del
puerto `TokenSigner`. La clave privada solo se usa en memoria para
firmar; nunca se registra ni se incluye en errores.

Ventana de validez del JWT: `iat` = ahora - 60 s y `exp` = ahora + 540 s,
de modo que la diferencia total es de 600 s, el máximo que acepta
GitHub para JWT de aplicaciones.
"""

from __future__ import annotations

from datetime import datetime

import jwt

from github_token_manager.application.ports import TokenSigner

_ALGORITHM = "RS256"


class PyJwtSigner(TokenSigner):
    """Firma el JWT de la aplicación con RS256 mediante PyJWT."""

    IAT_BACKDATE_SECONDS = 60
    EXP_OFFSET_SECONDS = 540

    def sign_app_jwt(self, app_id: str, private_key_pem: bytes, now: datetime) -> str:
        """Firma el JWT con `iss`, `iat` y `exp` según el ADR-0004."""
        now_ts = int(now.timestamp())
        payload = {
            "iss": app_id,
            "iat": now_ts - self.IAT_BACKDATE_SECONDS,
            "exp": now_ts + self.EXP_OFFSET_SECONDS,
        }
        return jwt.encode(payload, private_key_pem, algorithm=_ALGORITHM)