# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas de detección de herramientas externas y verificación SHA-256."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

from github_token_manager.application.use_cases import (
    ProvisionToolUseCase,
    ToolsStatusUseCase,
    VerifyIntegrityUseCase,
)
from github_token_manager.errors import UsageError
from github_token_manager.infrastructure.tools import download_and_install, verify_sha256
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

    def test_download_and_install_zip_sha256_y_zipslip(self) -> None:
        good_zip = self.dir / "good.zip"
        with zipfile.ZipFile(good_zip, "w") as zf:
            zf.writestr("gh.txt", "binario-simulado")
        good_bytes = good_zip.read_bytes()
        good_hash = hashlib.sha256(good_bytes).hexdigest()

        evil_zip = self.dir / "evil.zip"
        with zipfile.ZipFile(evil_zip, "w") as zf:
            zf.writestr("../evil.txt", "malicioso")
        evil_bytes = evil_zip.read_bytes()
        evil_hash = hashlib.sha256(evil_bytes).hexdigest()

        class _Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                data = evil_bytes if "evil" in self.path else good_bytes
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args) -> None:
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            root = self.dir / "proj"
            root.mkdir()

            # 1. Hash incorrecto -> falla y no instala.
            with self.assertRaises(UsageError):
                download_and_install(f"http://127.0.0.1:{port}/good.zip", "0" * 64, root, target="binarios")
            self.assertFalse((root / "binarios" / "gh.txt").exists())

            # 2. ZipSlip -> rechazado antes de extraer.
            with self.assertRaises(UsageError):
                download_and_install(f"http://127.0.0.1:{port}/evil.zip", evil_hash, root, target="binarios")
            self.assertFalse((root / "evil.txt").exists())

            # 3. Hash válido -> descarga, verifica y extrae en binarios/.
            out = io.StringIO()
            uc = ProvisionToolUseCase(download_and_install, root)
            code = run(
                [
                    "tools",
                    "install",
                    "--url",
                    f"http://127.0.0.1:{port}/good.zip",
                    "--sha256",
                    good_hash,
                    "--target",
                    "binarios",
                ],
                deps={"provision_tool_use_case": uc, "stdout": out, "stderr": io.StringIO()},
            )
            self.assertEqual(code, 0)
            self.assertTrue((root / "binarios" / "gh.txt").is_file())
            self.assertTrue(json.loads(out.getvalue())["data"]["verified"])
        finally:
            server.shutdown()
            server.server_close()

    def test_empaquetar_crea_zip_y_sha256_sin_datos_ni_pycache(self) -> None:
        import importlib.util

        script = Path(__file__).resolve().parents[2] / "herramientas" / "empaquetar.py"
        spec = importlib.util.spec_from_file_location("empaquetar", script)
        mod = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(mod)

        proj = self.dir / "repo"
        (proj / "src" / "pkg").mkdir(parents=True)
        (proj / "src" / "pkg" / "__init__.py").write_text("", encoding="utf-8")
        (proj / "src" / "pkg" / "__pycache__").mkdir()
        (proj / "src" / "pkg" / "__pycache__" / "a.pyc").write_bytes(b"pyc")
        (proj / "datos").mkdir()
        (proj / "datos" / "secret.db").write_bytes(b"db")
        (proj / "lanzador.cmd").write_text("@echo off\n", encoding="utf-8")

        zip_path, sha = mod.build_release_zip(proj, version="0.1.0")
        self.assertTrue(zip_path.is_file())
        self.assertEqual(len(sha), 64)
        self.assertTrue((proj / "compilaciones" / f"{zip_path.name}.sha256").is_file())
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = zf.namelist()
        self.assertIn("lanzador.cmd", names)
        self.assertIn("src/pkg/__init__.py", names)
        self.assertFalse(any("__pycache__" in n or "datos/" in n for n in names))

    def test_benchmark_tokens_produce_ahorro_real(self) -> None:
        import importlib.util

        repo_root = Path(__file__).resolve().parents[2]
        script = repo_root / "herramientas" / "benchmark_tokens.py"
        spec = importlib.util.spec_from_file_location("benchmark_tokens", script)
        mod = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(mod)

        report = mod.run_benchmark(repo_root)
        self.assertEqual(report["schema"], "gtm/benchmark-v1")
        self.assertGreater(report["summary"]["total_tokens_saved"], 0)
        self.assertGreater(report["summary"]["total_savings_pct"], 50.0)
        md = mod.format_markdown(report)
        self.assertIn("Benchmark de ahorro de tokens", md)


if __name__ == "__main__":
    unittest.main()
