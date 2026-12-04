"""Pruebas de conformidad de caja negra sobre el contrato JSON `gtm/v1` (ADR-0002).

Ejecuta el programa como subproceso externo para validar que la interfaz CLI,
el esquema JSON y los códigos de salida cumplen el contrato con independencia
de la implementación interna.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

_SRC = str(Path(__file__).resolve().parents[2] / "src")


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = _SRC
    return subprocess.run(
        [sys.executable, "-m", "github_token_manager", *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=15,
    )


class ContractV1ConformityTest(unittest.TestCase):
    def test_platform_cumple_esquema_v1(self) -> None:
        proc = _run_cli("platform")
        self.assertEqual(proc.returncode, 0)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["schema"], "gtm/v1")
        self.assertTrue(payload["ok"])
        self.assertIn("os", payload["data"])
        self.assertIn("python_version", payload["data"])

    def test_tools_status_cumple_esquema_v1(self) -> None:
        proc = _run_cli("tools", "status")
        self.assertEqual(proc.returncode, 0)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["schema"], "gtm/v1")
        self.assertTrue(payload["ok"])
        self.assertIn("tools", payload["data"])

    def test_sin_argumentos_devuelve_codigo_1_e_invalid_argument(self) -> None:
        proc = _run_cli()
        self.assertEqual(proc.returncode, 1)
        json_part = proc.stderr[proc.stderr.index('{\n'):]
        payload = json.loads(json_part)
        self.assertEqual(payload["schema"], "gtm/v1")
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], "INVALID_ARGUMENT")

    def test_tools_verify_hash_invalido_devuelve_codigo_1(self) -> None:
        proc = _run_cli("tools", "verify", "--file", __file__, "--sha256", "0" * 64)
        self.assertEqual(proc.returncode, 1)
        payload = json.loads(proc.stderr)
        self.assertEqual(payload["schema"], "gtm/v1")
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], "CONFIG_ERROR")

    def test_rust_binario_cumple_esquema_v1_si_existe(self) -> None:
        root = Path(__file__).resolve().parents[2]
        exe_name = "gtm.exe" if os.name == "nt" else "gtm"
        rust_bin = root / "src" / "rust" / "target" / "release" / exe_name
        if not rust_bin.is_file():
            self.skipTest(f"Binario Rust no compilado aún en {rust_bin}")

        def _run_rust(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run([str(rust_bin), *args], capture_output=True, text=True, timeout=15)

        p1 = _run_rust("platform")
        self.assertEqual(p1.returncode, 0)
        j1 = json.loads(p1.stdout)
        self.assertEqual(j1["schema"], "gtm/v1")
        self.assertEqual(j1["data"]["runtime"], "rust-native")

        p2 = _run_rust("tools", "status")
        self.assertEqual(p2.returncode, 0)
        self.assertIn("tools", json.loads(p2.stdout)["data"])

        p3 = _run_rust()
        self.assertEqual(p3.returncode, 1)
        self.assertEqual(json.loads(p3.stderr)["error"]["code"], "INVALID_ARGUMENT")

        p4 = _run_rust("tools", "verify", "--file", __file__, "--sha256", "0" * 64)
        self.assertEqual(p4.returncode, 1)
        self.assertEqual(json.loads(p4.stderr)["error"]["code"], "CONFIG_ERROR")


if __name__ == "__main__":
    unittest.main()
