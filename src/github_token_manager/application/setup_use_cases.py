# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Caso de uso de configuracion guiada y creacion de GitHub App por manifest."""

from __future__ import annotations

import os
from pathlib import Path

from github_token_manager.application.ports import BackupManager, ConfigStore
from github_token_manager.domain.backup_policy import OAUTH_FULL_ACCOUNT_WARNING
from github_token_manager.errors import UsageError


class SetupUseCase:
    """Asistente de primera configuración sin fricción (IDEA-001 + ADR-0007 + ADR-0009)."""

    SECURITY_LEVELS_GUIDE = [
        {
            "level": 1,
            "name": "Portable Estándar (recomendado por defecto)",
            "requirements": "Sin permisos de Administrador · Sin PIN diario",
            "pros": "Cifra el .pem con Windows DPAPI (o 0600 en Linux); 100 % transparente para agentes; protege frente a robo de disco y otros usuarios.",
            "cons": "Un proceso malicioso bajo tu misma sesión de Windows podría invocar DPAPI.",
        },
        {
            "level": 2,
            "name": "Portable Reforzado por Jornada (opcional)",
            "requirements": "Sin Admin · Desbloqueo manual al iniciar jornada (1-2 h)",
            "pros": "Bloquea el uso silencioso cuando la jornada está cerrada sin frenar cada git push.",
            "cons": "Requiere interacción humana al iniciar jornada; no apto para agentes 24/7 sin supervisión.",
        },
        {
            "level": 3,
            "name": "Servicio Aislado gtm-broker (opcional avanzado)",
            "requirements": "Requiere permisos de Administrador 1 vez al instalar · Sin PIN diario",
            "pros": "Ni tu usuario ni los agentes tienen acceso de lectura al .pem.",
            "cons": "Requiere privilegios de Administrador durante el alta inicial en el equipo.",
        },
    ]

    def __init__(
        self,
        config_dir: str | Path,
        profile: str,
        manifest_wizard,
        backup_manager: BackupManager | None = None,
        pem_sealer=None,
        pem_exporter=None,
        pem_importer=None,
        device_capturer=None,
    ) -> None:
        self._config_dir = Path(config_dir)
        self._profile = profile
        self._manifest_wizard = manifest_wizard
        self._backup = backup_manager
        self._pem_sealer = pem_sealer
        self._pem_exporter = pem_exporter
        self._pem_importer = pem_importer
        self._device_capturer = device_capturer

    def _cfg_path(self) -> Path:
        cfg_name = f"config_{self._profile}.json" if self._profile != "default" else "config.json"
        return self._config_dir / cfg_name

    def _update_cfg_fields(self, updates: dict) -> Path:
        import json as _json

        self._config_dir.mkdir(parents=True, exist_ok=True)
        cfg_path = self._cfg_path()
        data: dict = {}
        if cfg_path.is_file():
            try:
                data = _json.loads(cfg_path.read_text(encoding="utf-8"))
            except (OSError, _json.JSONDecodeError):
                data = {}
        data.update(updates)
        cfg_path.write_text(_json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return cfg_path

    def execute(
        self,
        manifest: bool = False,
        app_name: str = "gtm-proyecto",
        app_id: str | None = None,
        key_path: str | None = None,
        short_enabled: bool | None = None,
        long_enabled: bool | None = None,
        add_device: bool = False,
        downloads_dir: str | None = None,
        app_slug: str | None = None,
        export_key_path: str | None = None,
        import_key_path: str | None = None,
        passphrase: str | None = None,
        auto_revoke: bool | None = None,
        security_level: int | None = None,
        guide: bool = False,
        vault_dir: str | None = None,
        seal_existing: bool = False,
        delete_plaintext: bool = False,
    ) -> dict:
        if guide:
            return {
                "schema": "gtm/v1",
                "ok": True,
                "data": {
                    "profile": self._profile,
                    "security_levels": self.SECURITY_LEVELS_GUIDE,
                    "auto_revoke_note": "Opcional: revoca el token F2 inmediatamente al terminar cada comando (--revoke-after / auto_revoke_after_exec).",
                },
            }

        target_vault = Path(vault_dir).resolve() if vault_dir else self._config_dir
        app_result: dict | None = None
        if manifest:
            app_result = self._manifest_wizard(app_name, target_vault, self._profile)
        elif add_device:
            if self._device_capturer is None:
                raise UsageError("INTERNAL_ERROR", "Captura de dispositivo no disponible")
            dl = Path(downloads_dir) if downloads_dir else (Path.home() / "Downloads")
            slug = app_slug
            if not slug and self._cfg_path().is_file():
                import json as _json

                try:
                    slug = _json.loads(self._cfg_path().read_text(encoding="utf-8")).get("app_slug")
                except (OSError, _json.JSONDecodeError):
                    slug = None
            app_result = self._device_capturer(dl, target_vault, self._profile, app_slug=slug)
        elif import_key_path:
            if self._pem_importer is None:
                raise UsageError("INTERNAL_ERROR", "Importador de clave cifrada no disponible")
            if not passphrase:
                raise UsageError("INVALID_ARGUMENT", "Debes indicar --passphrase para importar la clave cifrada")
            app_result = self._pem_importer(import_key_path, passphrase, target_vault, profile=self._profile)
        elif seal_existing:
            if self._pem_sealer is None:
                raise UsageError("INTERNAL_ERROR", "Sellador de clave no disponible")
            import json as _json

            if not self._cfg_path().is_file():
                raise UsageError("CONFIG_ERROR", "No hay config.json existente para sellar")
            cur_key = _json.loads(self._cfg_path().read_text(encoding="utf-8")).get("private_key_path")
            if not cur_key:
                raise UsageError("CONFIG_ERROR", "Falta private_key_path en config.json")
            src_pem = Path(os.path.expanduser(cur_key))
            if not src_pem.is_file():
                raise UsageError("CONFIG_ERROR", f"No se encuentra la clave privada en: {src_pem}")
            from github_token_manager.errors import AppError as _AppError  # noqa: F401

            sealed = self._pem_sealer(src_pem.read_bytes(), target_vault, profile=self._profile)
            deleted = False
            if delete_plaintext and src_pem.resolve() != sealed.resolve() and src_pem.suffix.lower() == ".pem":
                src_pem.unlink(missing_ok=True)
                deleted = True
            cfg_path = self._update_cfg_fields({"private_key_path": str(sealed)})
            app_result = {
                "sealed": True,
                "sealed_key_path": str(sealed),
                "config_path": str(cfg_path),
                "deleted_plaintext": deleted,
            }
        elif app_id and key_path:
            final_key_path = key_path.strip()
            if self._pem_sealer is not None:
                src_pem = Path(os.path.expanduser(final_key_path))
                if not src_pem.is_file():
                    raise UsageError("CONFIG_ERROR", f"No se encuentra la clave privada en: {src_pem}")
                sealed = self._pem_sealer(src_pem.read_bytes(), target_vault, profile=self._profile)
                if delete_plaintext and src_pem.resolve() != sealed.resolve() and src_pem.suffix.lower() == ".pem":
                    src_pem.unlink(missing_ok=True)
                final_key_path = str(sealed)
            cfg_path = self._update_cfg_fields({"app_id": app_id.strip(), "private_key_path": final_key_path})
            app_result = {
                "configured": True,
                "app_id": app_id.strip(),
                "config_path": str(cfg_path),
                "private_key_path": final_key_path,
                "sealed": self._pem_sealer is not None,
            }

        export_result: dict | None = None
        if export_key_path:
            if self._pem_exporter is None:
                raise UsageError("INTERNAL_ERROR", "Exportador de clave cifrada no disponible")
            if not passphrase:
                raise UsageError("INVALID_ARGUMENT", "Debes indicar --passphrase (min. 12 caracteres) para exportar")
            import json as _json

            if not self._cfg_path().is_file():
                raise UsageError("CONFIG_ERROR", "No hay configuración de GitHub App para exportar")
            cur_key = _json.loads(self._cfg_path().read_text(encoding="utf-8")).get("private_key_path")
            if not cur_key:
                raise UsageError("CONFIG_ERROR", "Falta private_key_path en config.json")
            export_result = self._pem_exporter(cur_key, export_key_path, passphrase)

        policy_updates: dict = {}
        if auto_revoke is not None:
            policy_updates["auto_revoke_after_exec"] = auto_revoke
        if security_level is not None:
            if security_level not in (1, 2, 3):
                raise UsageError("INVALID_ARGUMENT", "security_level debe ser 1, 2 o 3")
            policy_updates["pem_security_level"] = security_level
        if policy_updates:
            self._update_cfg_fields(policy_updates)

        backup_result: dict | None = None
        if self._backup is not None:
            if short_enabled is not None or long_enabled is not None:
                backup_result = self._backup.configure(short_enabled=short_enabled, long_enabled=long_enabled)
            else:
                backup_result = self._backup.get_config()

        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": {
                "profile": self._profile,
                "recommended_auth": "GitHub App acotada por proyecto",
                "oauth_warning": OAUTH_FULL_ACCOUNT_WARNING,
                "security_levels": self.SECURITY_LEVELS_GUIDE,
                "app_setup": app_result,
                "export_result": export_result,
                "policy_updates": policy_updates or None,
                "backup_config": backup_result,
            },
        }

