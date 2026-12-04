"""Pruebas unitarias y de ciclo completo E2EE del respaldo remoto en nube (ADR-0008)."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from github_token_manager.application.use_cases import CloudBackupUseCase
from github_token_manager.errors import UsageError
from github_token_manager.infrastructure.cloud_crypto import CloudKeyStore, decrypt_file, encrypt_file
from github_token_manager.infrastructure.cloud_providers import CloudConfigStore, LocalSyncFolderCloudProvider


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, check=True)


class CloudBackupE2EETest(unittest.TestCase):
    def test_ciclo_completo_cifrado_subida_listado_y_restauracion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "proyecto"
            repo.mkdir()
            _git(repo, "init", "-b", "main")
            _git(repo, "config", "user.name", "CloudTester")
            _git(repo, "config", "user.email", "cloud@example.com")
            (repo / "secreto.txt").write_text("CODIGO_PRIVADO_CONFIDENCIAL_123\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")

            sync_folder = root / "gdrive_sync"
            key_store = CloudKeyStore(root / "data", profile="cloud")
            cfg_store = CloudConfigStore(root / "cfg", profile="cloud")

            uc = CloudBackupUseCase(
                key_store=key_store,
                config_store=cfg_store,
                provider_factory=lambda prov, tgt: LocalSyncFolderCloudProvider(tgt, label=prov),
                encrypt_fn=encrypt_file,
                decrypt_fn=decrypt_file,
            )

            key_res = uc.init_key()
            self.assertTrue(key_res["data"]["configured"])
            self.assertIn("key_fingerprint", key_res["data"])

            cfg_res = uc.configure("gdrive", str(sync_folder))
            self.assertEqual(cfg_res["data"]["provider"], "gdrive")

            up_res = uc.push_snapshot(str(repo))
            self.assertTrue(up_res["data"]["uploaded"])
            remote_key = up_res["data"]["remote_key"]

            # El archivo en la carpeta cloud debe estar cifrado y nunca contener el código en claro
            enc_file = sync_folder / remote_key
            raw_cloud = enc_file.read_bytes()
            self.assertTrue(raw_cloud.startswith(b"GTMENC1"))
            self.assertNotIn(b"CODIGO_PRIVADO_CONFIDENCIAL_123", raw_cloud)

            listed = uc.list_remote()
            self.assertEqual(listed["data"]["count"], 1)

            # Restaurar en un directorio nuevo limpio
            restore_dir = root / "restaurado"
            res = uc.restore_remote(remote_key, str(restore_dir))
            self.assertTrue(res["data"]["restored"])
            self.assertEqual(
                (restore_dir / "secreto.txt").read_text(encoding="utf-8"),
                "CODIGO_PRIVADO_CONFIDENCIAL_123\n",
            )

    def test_rechaza_clave_incorrecta_y_corrupcion_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "plain.bin"
            enc = root / "out.gtmenc"
            dec = root / "dec.bin"
            src.write_bytes(b"datos-importantes")
            encrypt_file(src, enc, b"clave-maestra-correcta-32bytes!!")

            with self.assertRaises(UsageError):
                decrypt_file(enc, dec, b"clave-maestra-incorrecta-32by!!")

            provider = LocalSyncFolderCloudProvider(root / "cloud")
            up = provider.upload_encrypted_bundle(str(enc), "repo/snap1.gtmenc")
            self.assertTrue(up["uploaded"])

            # Manipular el archivo en la nube debe disparar fallo de integridad SHA-256
            cloud_blob = root / "cloud" / "repo" / "snap1.gtmenc"
            cloud_blob.write_bytes(b"TAMPERED")
            with self.assertRaises(UsageError):
                provider.download_encrypted_bundle("repo/snap1.gtmenc", str(root / "dl.gtmenc"))

            # En Windows, CloudKeyStore no guarda la clave en texto plano
            ks = CloudKeyStore(root / "data", profile="audit")
            ks.save_secret(b"clave-secreta-super-larga-123456")
            if os.name == "nt":
                stored = (root / "data" / "cloud_key_audit.dat").read_bytes()
                self.assertNotIn(b"clave-secreta-super-larga-123456", stored)


if __name__ == "__main__":
    unittest.main()
