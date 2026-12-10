# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas unitarias y de ciclo completo E2EE del respaldo remoto en nube (ADR-0008)."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from github_token_manager.application.use_cases import CloudBackupUseCase
from github_token_manager.errors import UsageError
from github_token_manager.infrastructure.cloud_crypto import (
    CloudCredentialStore,
    CloudKeyStore,
    decrypt_file,
    encrypt_file,
)
from github_token_manager.infrastructure.cloud_providers import (
    CloudConfigStore,
    LocalSyncFolderCloudProvider,
    NextcloudWebDavCloudProvider,
    S3CompatibleCloudProvider,
)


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
                provider_factory=lambda prov, tgt, _cfg=None: LocalSyncFolderCloudProvider(tgt, label=prov),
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

    def test_nextcloud_webdav_cloudflare_r2_sigv4_y_credenciales_cifradas(self) -> None:
        import http.server
        import threading

        stored_objects: dict[str, bytes] = {}
        auth_headers: list[str] = []

        class _MockHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002
                return

            def do_MKCOL(self):  # noqa: N802
                self.send_response(201)
                self.end_headers()

            def do_PUT(self):  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                stored_objects[self.path] = self.rfile.read(length)
                auth_headers.append(self.headers.get("Authorization", ""))
                self.send_response(200)
                self.end_headers()

            def do_PROPFIND(self):  # noqa: N802
                items = "".join(
                    f"<d:response><d:href>{path}</d:href></d:response>"
                    for path in stored_objects
                    if path.endswith(".gtmenc")
                )
                xml = f'<?xml version="1.0"?><d:multistatus xmlns:d="DAV:">{items}</d:multistatus>'.encode("utf-8")
                self.send_response(207)
                self.send_header("Content-Length", str(len(xml)))
                self.end_headers()
                self.wfile.write(xml)

            def do_GET(self):  # noqa: N802
                if "list-type=2" in self.path:
                    contents = "".join(
                        f"<Contents><Key>{p.split('/', 2)[-1]}</Key><Size>{len(b)}</Size></Contents>"
                        for p, b in stored_objects.items()
                        if p.endswith(".gtmenc")
                    )
                    xml = f'<?xml version="1.0"?><ListBucketResult>{contents}</ListBucketResult>'.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(xml)))
                    self.end_headers()
                    self.wfile.write(xml)
                    return
                body = stored_objects.get(self.path.split("?")[0])
                if body is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = http.server.HTTPServer(("127.0.0.1", 0), _MockHandler)
        port = server.server_port
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                pkg = root / "test.gtmenc"
                pkg.write_bytes(b"GTMENC1_PAYLOAD_OK")

                # 1. Credenciales cifradas en disco
                cstore = CloudCredentialStore(root / "data", profile="nube")
                cstore.save_credentials({"username": "u", "password": "secret-app-password"})
                if os.name == "nt":
                    self.assertNotIn(b"secret-app-password", (root / "data" / "cloud_creds_nube.dat").read_bytes())

                # 2. Nextcloud WebDAV
                nc = NextcloudWebDavCloudProvider(f"http://127.0.0.1:{port}/remote.php/dav/files/u/gtm", "u", "p")
                up_nc = nc.upload_encrypted_bundle(str(pkg), "repo/s1.gtmenc")
                self.assertTrue(up_nc["uploaded"])
                self.assertEqual(len(nc.list_remote_bundles()), 1)
                dl_nc = nc.download_encrypted_bundle("repo/s1.gtmenc", str(root / "dl_nc.gtmenc"))
                self.assertEqual(Path(dl_nc["local_path"]).read_bytes(), b"GTMENC1_PAYLOAD_OK")

                # 3. Cloudflare R2 (SigV4)
                r2 = S3CompatibleCloudProvider(
                    endpoint_url=f"http://127.0.0.1:{port}",
                    bucket="mi-bucket-r2",
                    access_key_id="AKIA_TEST",
                    secret_access_key="SECRET_TEST",
                    region="auto",
                    label="r2",
                )
                up_r2 = r2.upload_encrypted_bundle(str(pkg), "repo/s2.gtmenc")
                self.assertTrue(up_r2["uploaded"])
                self.assertTrue(any(h.startswith("AWS4-HMAC-SHA256 ") for h in auth_headers))
                self.assertGreaterEqual(len(r2.list_remote_bundles()), 1)
                dl_r2 = r2.download_encrypted_bundle("repo/s2.gtmenc", str(root / "dl_r2.gtmenc"))
                self.assertEqual(Path(dl_r2["local_path"]).read_bytes(), b"GTMENC1_PAYLOAD_OK")

                # 4. Rechaza URL HTTP no local
                with self.assertRaises(UsageError):
                    NextcloudWebDavCloudProvider("http://mi-nube-insegura.example.com/dav", "u", "p")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
