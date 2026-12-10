# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas de configuración JSON y carga de la clave privada."""

from __future__ import annotations

import json
import shutil
import unittest
import uuid
from pathlib import Path

from github_token_manager.errors import UsageError
from github_token_manager.infrastructure.storage import FileKeyProvider, JsonFileConfigStore

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "test_rsa_key.pem"

# Directorio temporal dentro del proyecto: algunos entornos restringen
# el directorio temporal del sistema y las operaciones de chmod que
# tempfile realiza. Está excluido en .gitignore.
_TMP_ROOT = Path(__file__).resolve().parents[2] / "tmp_tests"


class _WorkspaceTempDir:
    """Directorio temporal simple, sin chmod, compatible con sandboxes."""

    def __init__(self) -> None:
        _TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.path = _TMP_ROOT / f"case-{uuid.uuid4().hex[:12]}"
        self.path.mkdir()

    def cleanup(self) -> None:
        shutil.rmtree(self.path, ignore_errors=True)


class JsonFileConfigStoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = _WorkspaceTempDir()
        self.dir = self._tmp.path
        self.store = JsonFileConfigStore(str(self.dir))

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write(self, data: dict, name: str = "config.json") -> None:
        (self.dir / name).write_text(json.dumps(data), encoding="utf-8")

    def test_configuracion_valida(self) -> None:
        self._write({"app_id": "12345", "private_key_path": "C:/claves/app.pem"})
        cfg = self.store.load()
        self.assertEqual(cfg["app_id"], "12345")
        self.assertEqual(cfg["private_key_path"], "C:/claves/app.pem")

    def test_ruta_alternativa(self) -> None:
        self._write({"app_id": "1", "private_key_path": "k.pem"}, name="otro.json")
        cfg = self.store.load(str(self.dir / "otro.json"))
        self.assertEqual(cfg["app_id"], "1")

    def test_archivo_ausente(self) -> None:
        with self.assertRaises(UsageError) as ctx:
            self.store.load()
        self.assertEqual(ctx.exception.code, "CONFIG_ERROR")

    def test_app_id_no_numerico(self) -> None:
        self._write({"app_id": "mi-app", "private_key_path": "k.pem"})
        with self.assertRaises(UsageError):
            self.store.load()

    def test_campo_de_clave_ausente(self) -> None:
        self._write({"app_id": "1"})
        with self.assertRaises(UsageError):
            self.store.load()

    def test_json_invalido(self) -> None:
        (self.dir / "config.json").write_text("{ no valido", encoding="utf-8")
        with self.assertRaises(UsageError):
            self.store.load()


class FileKeyProviderTest(unittest.TestCase):
    def setUp(self) -> None:
        self.provider = FileKeyProvider()
        self._tmp = _WorkspaceTempDir()
        self.dir = self._tmp.path

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_carga_pem_valido(self) -> None:
        data = self.provider.load(str(FIXTURE))
        self.assertTrue(data.startswith(b"-----BEGIN RSA PRIVATE KEY-----"))

    def test_archivo_ausente(self) -> None:
        with self.assertRaises(UsageError):
            self.provider.load(str(self.dir / "no-existe.pem"))

    def test_contenido_no_pem_sin_filtrar_contenido(self) -> None:
        target = self.dir / "falso.pem"
        target.write_text("ESTO-NO-ES-UNA-CLAVE", encoding="utf-8")
        with self.assertRaises(UsageError) as ctx:
            self.provider.load(str(target))
        # El mensaje de error no debe reproducir el contenido del archivo.
        self.assertNotIn("ESTO-NO-ES-UNA-CLAVE", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()