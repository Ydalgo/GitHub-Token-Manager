# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas del firmador de JWT (ADR-0004).

Requiere PyJWT/cryptography; si no están instaladas en el entorno, las
pruebas se omiten con motivo explícito. La verificación de la firma se
hace con aritmética pura (PKCS#1 v1.5), sin fiarse de PyJWT.
"""

from __future__ import annotations

import base64
import hashlib
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

try:
    import jwt  # noqa: F401
    _HAVE_JWT = True
except ImportError:
    _HAVE_JWT = False

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "test_rsa_key.pem"
DIGEST_INFO_SHA256 = bytes.fromhex("3031300d060960864801650304020105000420")


def _b64url_decode(segment: str) -> bytes:
    return base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4))


def _der_integers(data: bytes) -> list[int]:
    """Extrae los INTEGER de nivel superior de una secuencia DER PKCS#1."""

    def read_len(buf: bytes, i: int) -> tuple[int, int]:
        first = buf[i]
        i += 1
        if first & 0x80:
            n = first & 0x7F
            return int.from_bytes(buf[i:i + n], "big"), i + n
        return first, i

    assert data[0] == 0x30
    _, i = read_len(data, 1)
    values: list[int] = []
    while i < len(data):
        tag = data[i]
        i += 1
        length, i = read_len(data, i)
        if tag == 0x02:
            values.append(int.from_bytes(data[i:i + length], "big"))
        i += length
    return values


def _verify_pkcs1_v1_5(token: str, private_pem: bytes, message: bytes) -> None:
    """Verifica la firma con pow y padding PKCS#1 v1.5, sin librerías."""
    der = base64.b64decode(b"".join(
        line for line in private_pem.splitlines() if not line.startswith(b"-----")
    ))
    integers = _der_integers(der)  # [version, n, e, d, ...]
    n, e = integers[1], integers[2]
    signature = _b64url_decode(token.split(".")[2])
    em = pow(int.from_bytes(signature, "big"), e, n).to_bytes((n.bit_length() + 7) // 8, "big")
    expected_t = DIGEST_INFO_SHA256 + hashlib.sha256(message).digest()
    expected = b"\x00\x01" + b"\xff" * (len(em) - len(expected_t) - 3) + b"\x00" + expected_t
    if em != expected:
        raise AssertionError("La firma no supera la verificación PKCS#1 v1.5 independiente")


@unittest.skipUnless(_HAVE_JWT, "PyJWT/cryptography no instalado en este entorno")
class PyJwtSignerTest(unittest.TestCase):
    def setUp(self) -> None:
        from github_token_manager.infrastructure.jwt_signer import PyJwtSigner

        self.signer = PyJwtSigner()
        self.pem = FIXTURE.read_bytes()
        self.now = datetime(2026, 12, 3, 12, 0, 0, tzinfo=timezone.utc)

    def test_firma_y_verificacion_independiente(self) -> None:
        token = self.signer.sign_app_jwt("12345", self.pem, self.now)
        header_b64, payload_b64, _ = token.split(".")
        header = json.loads(_b64url_decode(header_b64))
        payload = json.loads(_b64url_decode(payload_b64))
        self.assertEqual(header["alg"], "RS256")
        self.assertEqual(payload["iss"], "12345")
        self.assertEqual(payload["exp"] - payload["iat"], 600)
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        _verify_pkcs1_v1_5(token, self.pem, signing_input)

    def test_ventana_maxima_de_github(self) -> None:
        token = self.signer.sign_app_jwt("1", self.pem, self.now)
        payload = json.loads(_b64url_decode(token.split(".")[1]))
        self.assertLessEqual(payload["exp"] - payload["iat"], 600)


if __name__ == "__main__":
    unittest.main()