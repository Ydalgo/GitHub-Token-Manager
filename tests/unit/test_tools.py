"""Pruebas de detección de herramientas externas y verificación SHA-256."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import unittest
from pathlib import Path
from uuid import uuid4

from github_token_manager.application.use_cases import ToolsStatusUseCase, VerifyIntegrityUseCase
from github_token_manager.errors import UsageError
from github_token_manager.infrastructure.tools import verify_sha256
from github_token_manager.presentation.cli import run

_TMP_ROOT = Path(__file__).resolve().parents[2] / "tmp_tests"


class ToolsAndIntegrityTest(unittest.TestCase):
    def setUp(self) -> None:
        _TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.dir = _TMP_ROOT / f"tools_{uuid4().hex}"
        self.dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_verify_sha256_valido_y_fallos(self) -> None:
        sample = self.dir / "bin.dat"
        content = b"contenido-binario-de-prueba"
        sample.write_bytes(content)
        expected = hashlib.sha256(content).hexdigest()

        res = verify_sha256(sample, expected.upper())
        self.assertTrue(res["verified"])
        self.assertEqual(res["sha256"], expected)

        with self.assertRaises(UsageError):
            verify_sha256(sample, "0" * 64)

        with self.assertRaises(UsageError):
            verify_sha256(sample, "no-es-hex")

        with self.assertRaises(UsageError):
            verify_sha256(self.dir / "no_existe.bin", expected)

    def test_cli_tools_status_y_verify(self) -> None:
        sample = self.dir / "pkg.zip"
        sample.write_bytes(b"zip")
        expected = hashlib.sha256(b"zip").hexdigest()

        def _fake_detector(name: str, _extra=None) -> dict:
            return {"name": name, "available": name == "git", "path": "/usr/bin/git" if name == "git" else None, "version": "2.40"}

        out_status = io.StringIO()
        deps = {
            "tools_status_use_case": ToolsStatusUseCase(_fake_detector, self.dir),
            "verify_integrity_use_case": VerifyIntegrityUseCase(verify_sha256),
            "stdout": out_status,
            "stderr": io.StringIO(),
        }
        code = run(["tools", "status"], deps=deps)
        self.assertEqual(code, 0)
        payload = json.loads(out_status.getvalue())
        self.assertTrue(payload["data"]["tools"]["git"]["available"])
        self.assertFalse(payload["data"]["tools"]["gh"]["available"])

        out_verify = io.StringIO()
        deps["stdout"] = out_verify
        code_v = run(["tools", "verify", "--file", str(sample), "--sha256", expected], deps=deps)
        self.assertEqual(code_v, 0)
        self.assertTrue(json.loads(out_verify.getvalue())["data"]["verified"])


if __name__ == "__main__":
    unittest.main()
