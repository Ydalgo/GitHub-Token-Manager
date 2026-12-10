# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas unitarias de custodia cifrada del .pem, captura en Descargas y revocación reforzada (ADR-0009)."""

from __future__ import annotations

import os
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

from github_token_manager.application.use_cases import ExecWithSessionUseCase, SetupUseCase
from github_token_manager.infrastructure.pem_store import (
    capture_pem_from_downloads,
    export_encrypted_pem,
    import_encrypted_pem,
    seal_pem,
)
from github_token_manager.infrastructure.storage import FileKeyProvider
from github_token_manager.presentation.menu import run_menu

_FAKE_PEM = b"-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEAtestkeydata\n-----END RSA PRIVATE KEY-----\n"


class _MemSession:
    def __init__(self, tok: str = "tok-f2") -> None:
        self.tok = tok

    def save(self, token: str) -> None:
        self.tok = token

    def load(self) -> str | None:
        return self.tok

    def clear(self) -> None:
        self.tok = None


class PemVaultAndRevokeTest(unittest.TestCase):
    def test_seal_y_file_key_provider_no_deja_pem_en_claro_en_windows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "cfg"
            sealed = seal_pem(_FAKE_PEM, cfg, profile="sec")
            self.assertTrue(sealed.name.endswith(".pem.dat"))
            raw = sealed.read_bytes()
            if os.name == "nt":
                self.assertNotIn(b"MIIEowIBAAKCAQEAtestkeydata", raw)
            loaded = FileKeyProvider().load(str(sealed))
            self.assertEqual(loaded, _FAKE_PEM)

    def test_exportar_e_importar_pem_cifrado_entre_equipos(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pc1 = root / "pc1"
            pc2 = root / "pc2"
            sealed1 = seal_pem(_FAKE_PEM, pc1, profile="default")
            pkg = root / "rescate.gtmenc"

            exp = export_encrypted_pem(sealed1, pkg, "frase-larga-segura-123")
            self.assertTrue(exp["exported"])
            self.assertNotIn(b"MIIEowIBAAKCAQEAtestkeydata", pkg.read_bytes())

            imp = import_encrypted_pem(pkg, "frase-larga-segura-123", pc2, profile="default")
            self.assertTrue(imp["imported"])
            loaded2 = FileKeyProvider().load(imp["sealed_key_path"])
            self.assertEqual(loaded2, _FAKE_PEM)

    def test_add_device_captura_pem_de_descargas_sella_y_borra_el_claro(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dl = root / "Downloads"
            cfg = root / "cfg"
            dl.mkdir()
            opened_urls: list[str] = []

            def _simular_descarga() -> None:
                time.sleep(0.15)
                (dl / "mi-app.2026-12-04.private-key.pem").write_bytes(_FAKE_PEM)

            t = threading.Thread(target=_simular_descarga, daemon=True)
            t.start()
            res = capture_pem_from_downloads(
                dl,
                cfg,
                profile="portatil",
                app_slug="mi-app",
                open_browser=opened_urls.append,
                timeout_seconds=5,
                poll_interval=0.05,
            )
            t.join(timeout=2)

            self.assertTrue(res["captured"])
            self.assertTrue(res["deleted_plaintext_download"])
            self.assertEqual(opened_urls, ["https://github.com/settings/apps/mi-app"])
            # El archivo en claro en Descargas debe haber sido eliminado
            self.assertEqual(list(dl.glob("*.pem")), [])
            self.assertEqual(FileKeyProvider().load(res["sealed_key_path"]), _FAKE_PEM)

    def test_revoke_after_en_exec_y_auto_revoke_al_salir_del_menu(self) -> None:
        revoked_calls: list[str] = []

        def fake_revoke() -> dict:
            revoked_calls.append("revoked")
            return {"revoked": True}

        exec_uc = ExecWithSessionUseCase(_MemSession("ghs_tmp"), revoke_fn=fake_revoke)
        rc = exec_uc.execute(
            ["gh", "pr", "list"],
            runner=lambda cmd, env=None: subprocess.CompletedProcess(cmd, 0),
            revoke_after=True,
        )
        self.assertEqual(rc, 0)
        self.assertEqual(revoked_calls, ["revoked"])

        # Al salir del menú (opción 0), se invoca app_revoke_use_case
        class _FakeRevokeUc:
            def execute(self) -> dict:
                revoked_calls.append("menu_exit")
                return {"revoked": True}

        out_lines: list[str] = []
        code = run_menu(
            {"app_revoke_use_case": _FakeRevokeUc()},
            input_fn=lambda _p: "0",
            output_fn=out_lines.append,
        )
        self.assertEqual(code, 0)
        self.assertIn("menu_exit", revoked_calls)

    def test_setup_guide_muestra_niveles_bondades_y_defectos(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            uc = SetupUseCase(tmp, "default", manifest_wizard=lambda *_: {})
            res = uc.execute(guide=True)
            levels = res["data"]["security_levels"]
            self.assertEqual(len(levels), 3)
            self.assertTrue(all("pros" in lvl and "cons" in lvl for lvl in levels))

    def test_rutas_personalizables_y_seal_existing_en_cualquier_momento(self) -> None:
        from github_token_manager.infrastructure.platform import PlatformSystemInfoProvider
        import json

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg_dir = root / "custom_cfg"
            data_dir = root / "custom_data"
            vault_dir = root / "boveda_externa"
            cfg_dir.mkdir()

            # 1. Rutas personalizables independientes del código fuente
            info = PlatformSystemInfoProvider(config_dir=str(cfg_dir), data_dir=str(data_dir)).get()
            self.assertEqual(Path(info.config_dir), cfg_dir.resolve())
            self.assertEqual(Path(info.data_dir), data_dir.resolve())

            # 2. Usuario tenía un .pem en claro y decide cifrarlo después en vault_dir
            plain_pem = root / "antigua.pem"
            plain_pem.write_bytes(_FAKE_PEM)
            (cfg_dir / "config.json").write_text(
                json.dumps({"app_id": "999", "private_key_path": str(plain_pem)}),
                encoding="utf-8",
            )

            uc = SetupUseCase(cfg_dir, "default", manifest_wizard=lambda *_: {}, pem_sealer=seal_pem)
            res = uc.execute(seal_existing=True, vault_dir=str(vault_dir), delete_plaintext=True)
            app_res = res["data"]["app_setup"]
            self.assertTrue(app_res["sealed"])
            self.assertTrue(app_res["deleted_plaintext"])
            self.assertFalse(plain_pem.exists())
            sealed_path = Path(app_res["sealed_key_path"])
            self.assertEqual(sealed_path.parent, vault_dir.resolve())
            self.assertEqual(FileKeyProvider().load(str(sealed_path)), _FAKE_PEM)

    def test_anti_prompt_injection_allowlist_ramas_protegidas_y_audit_log(self) -> None:
        from github_token_manager.errors import UsageError
        from github_token_manager.infrastructure.audit_log import HashChainedAuditLog

        with tempfile.TemporaryDirectory() as tmp:
            audit = HashChainedAuditLog(tmp, profile="sec")
            exec_uc = ExecWithSessionUseCase(_MemSession("ghs_tmp"), audit_log=audit)

            # 1. Bloquea binarios fuera de git/gh (evita exfiltración con env, python, curl)
            for bad_cmd in (["env"], ["python", "-c", "import os"], ["curl", "https://evil.test"]):
                with self.assertRaises(UsageError) as ctx:
                    exec_uc.execute(bad_cmd, runner=lambda c, env=None: subprocess.CompletedProcess(c, 0))
                self.assertEqual(ctx.exception.code, "BINARY_NOT_ALLOWED")

            # 2. Bloquea push --force sobre main/master sin --confirm-destructive
            with self.assertRaises(UsageError) as ctx2:
                exec_uc.execute(
                    ["git", "push", "--force", "origin", "main"],
                    runner=lambda c, env=None: subprocess.CompletedProcess(c, 0),
                )
            self.assertEqual(ctx2.exception.code, "PROTECTED_BRANCH_BLOCKED")

            # 3. Cadena SHA-256 de auditoría válida y sensible a manipulación
            self.assertTrue(audit.verify_chain()["valid"])
            self.assertGreaterEqual(audit.verify_chain()["entries"], 4)
            log_file = Path(tmp) / "audit_sec.jsonl"
            tampered = log_file.read_text(encoding="utf-8").replace("BINARY_NOT_ALLOWED", "HACKED")
            log_file.write_text(tampered, encoding="utf-8")
            self.assertFalse(audit.verify_chain()["valid"])

    def test_nivel2_jornada_temporal_y_nivel3_broker_aislado(self) -> None:
        from datetime import datetime, timezone
        from github_token_manager.application.ports import TokenSigner
        from github_token_manager.errors import UsageError
        from github_token_manager.infrastructure.broker import (
            BrokerDescriptorStore,
            BrokerTokenSigner,
            GtmBrokerServer,
        )
        from github_token_manager.infrastructure.pem_store import PemUnlockSessionStore, seal_pem_level2

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = root / "cfg"
            data = root / "data"

            # 1. Nivel 2: .pem.l2 cifrado con AES-256-GCM y desbloqueo por jornada
            l2_path = seal_pem_level2(_FAKE_PEM, cfg, "mi-pin-jornada-123", profile="l2")
            unlock_store = PemUnlockSessionStore(data, profile="l2")
            kp = FileKeyProvider(unlock_store=unlock_store)

            # Sin desbloquear debe fallar
            with self.assertRaises(UsageError):
                kp.load(str(l2_path))

            # Tras desbloquear funciona sin pedir clave otra vez
            un = unlock_store.unlock(l2_path, "mi-pin-jornada-123", ttl_seconds=3600)
            self.assertTrue(un["unlocked"])
            self.assertEqual(kp.load(str(l2_path)), _FAKE_PEM)

            # Al cerrar jornada (lock) vuelve a quedar bloqueado
            unlock_store.lock()
            with self.assertRaises(UsageError):
                kp.load(str(l2_path))

            # 2. Nivel 3: gtm-broker firma JWT sin exponer el .pem al cliente
            sealed = seal_pem(_FAKE_PEM, root / "broker_privado", profile="b")
            desc_store = BrokerDescriptorStore(data, profile="b")

            class _DummySigner(TokenSigner):
                def sign_app_jwt(self, app_id: str, private_key_pem: bytes, now: datetime) -> str:
                    assert b"MIIEowIBAAKCAQEAtestkeydata" in private_key_pem
                    return f"jwt-firmado-para-{app_id}"

            srv = GtmBrokerServer(sealed, _DummySigner(), desc_store)
            info = srv.start_background()
            try:
                self.assertTrue(info["running"])
                client = BrokerTokenSigner(desc_store)
                self.assertEqual(client.status()["status"], "running")
                jwt_val = client.sign_app_jwt("12345", b"BROKER_MANAGED", datetime.now(timezone.utc))
                self.assertEqual(jwt_val, "jwt-firmado-para-12345")
            finally:
                srv.stop()


if __name__ == "__main__":
    unittest.main()
