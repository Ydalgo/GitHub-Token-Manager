# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Raíz de composición de GitHub Token Manager.

Es el único lugar que conoce implementaciones concretas y las inyecta
en los casos de uso (ADR-0003, sección 4.1). `python -m
github_token_manager` ejecuta este módulo.
"""

from __future__ import annotations

import os
import sys
import webbrowser
from pathlib import Path

from github_token_manager.application.use_cases import (
    AgentIntegrationUseCase,
    AppVerifyUseCase,
    BackupUseCase,
    BootstrapUseCase,
    CloudBackupUseCase,
    CreateInstallationTokenUseCase,
    DoctorUseCase,
    ExecWithSessionUseCase,
    GitCredentialUseCase,
    ListInstallationsUseCase,
    LocalGitUseCase,
    LoginUseCase,
    PlatformInfoUseCase,
    ProvisionToolUseCase,
    RevokeInstallationTokenUseCase,
    SelfUpdateUseCase,
    SetupUseCase,
    ShipUseCase,
    StartSessionUseCase,
    ToolsStatusUseCase,
    VerifyIntegrityUseCase,
    WhoAmIUseCase,
)
from github_token_manager.infrastructure.agent_integrator import (
    auto_sincronizar_integraciones_si_desactualizadas,
    detect_agent_targets,
    install_agent_integration,
    uninstall_agent_integration,
)
from github_token_manager.infrastructure.app_manifest import run_manifest_wizard, start_manifest_wizard_session
from github_token_manager.infrastructure.audit_log import HashChainedAuditLog
from github_token_manager.infrastructure.metrics_store import MetricsStore
from github_token_manager.infrastructure.broker import BrokerDescriptorStore, BrokerTokenSigner, GtmBrokerServer
from github_token_manager.infrastructure.backup_store import GitBackupManager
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
    RcloneCloudProvider,
    S3CompatibleCloudProvider,
)
from github_token_manager.infrastructure.pem_store import (
    PemUnlockSessionStore,
    capture_pem_from_downloads,
    export_encrypted_pem,
    import_encrypted_pem,
    seal_pem,
)
from github_token_manager.infrastructure.oauth import GitHubOAuthDeviceFlow
from github_token_manager.infrastructure.clock import SystemClock
from github_token_manager.infrastructure.github_api import UrllibGitHubApiClient
from github_token_manager.infrastructure.git_local import (
    auto_install_git_windows,
    check_contribution_policy,
    check_git_installation,
    configure_git_identity,
    get_git_current_branch,
    get_git_remote_url,
    get_git_status_porcelain,
    get_git_summary,
    install_git_optional,
)
from github_token_manager.infrastructure.platform import PlatformSystemInfoProvider, resolve_project_root
from github_token_manager.infrastructure.session_store import (
    FileInstallationTokenCache,
    FileSessionStore,
    ProjectBindingStore,
)
from github_token_manager.infrastructure.storage import FileKeyProvider, JsonFileConfigStore
from github_token_manager.infrastructure.tools import detect_tool, download_and_install, verify_sha256
from github_token_manager.infrastructure.updater import (
    auto_update_if_due,
    get_installation_info,
    get_version_info,
    run_lifecycle_setup,
    run_self_update,
    run_uninstall,
)
from github_token_manager.infrastructure.web_guide import WebGuideServer, collect_environment_status
from github_token_manager.presentation.cli import run


def _build_token_signer():
    """Importa el firmador solo si PyJWT está disponible (ADR-0004).

    Devuelve None si falta la dependencia; los comandos que la
    necesitan fallan entonces con un error de configuración claro.
    """
    try:
        from github_token_manager.infrastructure.jwt_signer import PyJwtSigner

        return PyJwtSigner()
    except ImportError:
        return None


def _extract_flag(argv: list[str] | None, flag: str) -> str | None:
    args = argv if argv is not None else sys.argv[1:]
    for idx, item in enumerate(args):
        if item == flag and idx + 1 < len(args):
            return args[idx + 1]
        if item.startswith(f"{flag}="):
            return item.split("=", 1)[1]
    return None


def _extract_profile(argv: list[str] | None, binding_store: ProjectBindingStore | None = None) -> str:
    cli_val = _extract_flag(argv, "--profile")
    if cli_val:
        return cli_val
    env_profile = os.environ.get("GTM_PROFILE")
    if env_profile:
        return env_profile
    if binding_store is not None:
        bound = binding_store.resolve_profile(Path.cwd())
        if bound:
            return bound
    return "default"


def main(argv: list[str] | None = None) -> int:
    """Cablea las dependencias y ejecuta la CLI."""
    explicit_cfg_dir = _extract_flag(argv, "--config-dir")
    project_root = resolve_project_root(config_dir=explicit_cfg_dir, fallback_file=__file__)
    if not explicit_cfg_dir and not os.environ.get("GTM_CONFIG_DIR"):
        cfg_override_file = project_root / "datos" / "config_dir.txt"
        if cfg_override_file.is_file():
            try:
                saved_cfg = cfg_override_file.read_text(encoding="utf-8").strip()
                if saved_cfg:
                    explicit_cfg_dir = saved_cfg
            except OSError:
                pass
    system_info_provider = PlatformSystemInfoProvider(
        config_dir=explicit_cfg_dir,
        data_dir=_extract_flag(argv, "--data-dir"),
    )
    info = system_info_provider.get()
    binding_store = ProjectBindingStore(info.data_dir)
    profile = _extract_profile(argv, binding_store=binding_store)
    token_signer = _build_token_signer()
    config_store = JsonFileConfigStore(info.config_dir, profile=profile)
    session_store = FileSessionStore(info.data_dir, profile=profile)
    token_cache = FileInstallationTokenCache(info.data_dir, profile=profile)
    git_info = check_git_installation(project_root)
    git_bin = git_info.get("path") or "git"
    backup_manager = GitBackupManager(
        data_dir=info.data_dir,
        config_dir=info.config_dir,
        profile=profile,
        git_bin=git_bin,
    )

    cloud_cred_store = CloudCredentialStore(info.data_dir, profile=profile)

    def _cloud_provider_factory(provider: str, target: str, cfg: dict | None = None):
        cfg = cfg or {}
        if provider == "nextcloud":
            creds = cloud_cred_store.load_credentials() or {}
            if not creds.get("username") or not creds.get("password"):
                raise UsageError("CONFIG_ERROR", "Faltan credenciales de Nextcloud; usa 'gtm backup cloud set-credentials'")
            return NextcloudWebDavCloudProvider(target, creds["username"], creds["password"])
        if provider in ("r2", "s3"):
            creds = cloud_cred_store.load_credentials() or {}
            if not creds.get("access_key_id") or not creds.get("secret_access_key"):
                raise UsageError("CONFIG_ERROR", f"Faltan claves de {provider.upper()}; usa 'gtm backup cloud set-credentials'")
            endpoint = cfg.get("endpoint")
            if not endpoint:
                raise UsageError("CONFIG_ERROR", f"Falta --endpoint para {provider.upper()}")
            return S3CompatibleCloudProvider(
                endpoint_url=endpoint,
                bucket=target,
                access_key_id=creds["access_key_id"],
                secret_access_key=creds["secret_access_key"],
                region=cfg.get("region", "auto" if provider == "r2" else "us-east-1"),
                label=provider,
            )
        if provider == "folder" or Path(target).exists() or (len(target) > 1 and target[1] == ":"):
            return LocalSyncFolderCloudProvider(target, label=provider)
        rclone_info = detect_tool("rclone", [project_root / "binarios" / "rclone.exe", project_root / "binarios" / "rclone"])
        rclone_bin = rclone_info.get("path") or "rclone"
        return RcloneCloudProvider(target, rclone_bin=rclone_bin, label=provider)

    cloud_backup_uc = CloudBackupUseCase(
        key_store=CloudKeyStore(info.data_dir, profile=profile),
        config_store=CloudConfigStore(info.config_dir, profile=profile),
        provider_factory=_cloud_provider_factory,
        encrypt_fn=encrypt_file,
        decrypt_fn=decrypt_file,
        git_bin=git_bin,
        credential_store=cloud_cred_store,
    )

    whoami_use_case = WhoAmIUseCase(github_api=UrllibGitHubApiClient())
    login_use_case = LoginUseCase(
        oauth=GitHubOAuthDeviceFlow(),
        notify=lambda msg: print(msg, file=sys.stderr, flush=True),
        open_browser=webbrowser.open,
        session_store=session_store,
    )

    app_revoke_uc = RevokeInstallationTokenUseCase(
        github_api=UrllibGitHubApiClient(),
        token_cache=token_cache,
        session_store=session_store,
    )

    unlock_store = PemUnlockSessionStore(info.data_dir, profile=profile)
    key_provider = FileKeyProvider(unlock_store=unlock_store)
    broker_desc_store = BrokerDescriptorStore(info.data_dir, profile=profile)
    effective_signer = token_signer
    try:
        loaded_cfg = config_store.load()
        if loaded_cfg.get("pem_security_level") == 3 and (argv or sys.argv[1:])[:1] != ["broker"]:
            effective_signer = BrokerTokenSigner(broker_desc_store)
    except Exception:
        pass

    app_token_uc = CreateInstallationTokenUseCase(
        config_store=config_store,
        key_provider=key_provider,
        token_signer=effective_signer,
        clock=SystemClock(),
        github_api=UrllibGitHubApiClient(),
        session_store=session_store,
        token_cache=token_cache,
        remote_url_fn=lambda repo_dir=None: get_git_remote_url(repo_dir=repo_dir, git_bin=git_bin),
    )

    exec_uc = ExecWithSessionUseCase(
        session_store,
        backup_manager=backup_manager,
        revoke_fn=app_revoke_uc.execute,
        config_store=config_store,
        audit_log=HashChainedAuditLog(info.data_dir, profile=profile),
        cloud_backup_use_case=cloud_backup_uc,
        auto_app_use_case=app_token_uc,
    )

    deps: dict = {
        "platform_use_case": PlatformInfoUseCase(system_info_provider),
        "config_store": config_store,
        "key_provider": key_provider,
        "unlock_store": unlock_store,
        "broker_desc_store": broker_desc_store,
        "raw_token_signer": token_signer,
        "token_signer": effective_signer,
        "clock": SystemClock(),
        "github_api": UrllibGitHubApiClient(),
        "app_verify_use_case": AppVerifyUseCase(
            config_store=config_store,
            key_provider=key_provider,
            token_signer=effective_signer,
            clock=SystemClock(),
            github_api=UrllibGitHubApiClient(),
        ),
        "app_installations_use_case": ListInstallationsUseCase(
            config_store=config_store,
            key_provider=key_provider,
            token_signer=effective_signer,
            clock=SystemClock(),
            github_api=UrllibGitHubApiClient(),
        ),
        "app_token_use_case": app_token_uc,
        "app_revoke_use_case": app_revoke_uc,
        "doctor_use_case": DoctorUseCase(
            config_store=config_store,
            key_provider=key_provider,
            token_signer=effective_signer,
            clock=SystemClock(),
            github_api=UrllibGitHubApiClient(),
        ),
        "whoami_use_case": whoami_use_case,
        "session_store": session_store,
        "binding_store": binding_store,
        "git_credential_use_case": GitCredentialUseCase(session_store),
        "exec_use_case": exec_uc,
        "ship_use_case": ShipUseCase(
            exec_uc,
            status_fn=lambda repo_dir=None: get_git_status_porcelain(repo_dir=repo_dir, git_bin=git_bin),
            branch_fn=lambda repo_dir=None: get_git_current_branch(repo_dir=repo_dir, git_bin=git_bin),
            contrib_checker=lambda repo_dir=None: check_contribution_policy(repo_dir=repo_dir, git_bin=git_bin),
            backup_fn=backup_manager.ensure_backup_before_destructive,
            git_bin=git_bin,
        ),
        "bootstrap_use_case": BootstrapUseCase(
            project_root=project_root,
            check_git_fn=check_git_installation,
            auto_install_git_fn=lambda: auto_install_git_windows(project_root),
            update_fn=lambda root, **kw: run_self_update(
                root,
                git_bin=git_bin,
                backup_fn=backup_manager.ensure_backup_before_destructive,
                **kw,
            ),
        ),
        "audit_log": HashChainedAuditLog(info.data_dir, profile=profile),
        "metrics_store": MetricsStore(info.data_dir, profile=profile),
        "broker_factory": lambda pem_path, port=0: GtmBrokerServer(
            pem_path=pem_path, signer=token_signer, descriptor_store=broker_desc_store, port=port
        ),
        "broker_status_fn": lambda: BrokerTokenSigner(broker_desc_store).status(),
        "backup_use_case": BackupUseCase(backup_manager, session_store=session_store),
        "cloud_backup_use_case": cloud_backup_uc,
        "setup_use_case": SetupUseCase(
            config_dir=info.config_dir,
            profile=profile,
            manifest_wizard=lambda name, cdir, prof: run_manifest_wizard(
                name, cdir, profile=prof, notify=lambda msg: print(msg, file=sys.stderr, flush=True)
            ),
            backup_manager=backup_manager,
            pem_sealer=seal_pem,
            pem_exporter=export_encrypted_pem,
            pem_importer=import_encrypted_pem,
            device_capturer=lambda dl, cdir, prof, app_slug=None: capture_pem_from_downloads(
                dl, cdir, profile=prof, app_slug=app_slug, notify=lambda msg: print(msg, file=sys.stderr, flush=True)
            ),
        ),
        "login_use_case": login_use_case,
        "start_use_case": StartSessionUseCase(
            session_store,
            login_use_case,
            whoami_use_case,
            config_store=config_store,
        ),
        "tools_status_use_case": ToolsStatusUseCase(
            detect_tool,
            project_root,
        ),
        "verify_integrity_use_case": VerifyIntegrityUseCase(verify_sha256),
        "provision_tool_use_case": ProvisionToolUseCase(
            download_and_install,
            project_root,
        ),
        "agent_integration_use_case": AgentIntegrationUseCase(
            detect_agent_targets,
            install_agent_integration,
            uninstall_agent_integration,
            project_root,
        ),
        "self_update_use_case": SelfUpdateUseCase(
            version_fn=lambda root: get_version_info(root, git_bin=git_bin),
            update_fn=lambda root, **kw: run_self_update(
                root,
                git_bin=git_bin,
                backup_fn=backup_manager.ensure_backup_before_destructive,
                **kw,
            ),
            detect_integrations_fn=lambda: detect_agent_targets(project_root=project_root),
            project_root=project_root,
        ),
        "auto_sync_integrations_fn": lambda: auto_sincronizar_integraciones_si_desactualizadas(project_root),
        "installation_info_fn": lambda: get_installation_info(project_root, config_dir=Path(info.config_dir)),
        "lifecycle_setup_fn": lambda root, install_package=True, update_integrations=True: run_lifecycle_setup(
            Path(root),
            config_dir=Path(info.config_dir),
            install_package=install_package,
            update_integrations=update_integrations,
        ),
        "uninstall_fn": lambda dry_run=False, purge=False, keep_package=False: run_uninstall(
            config_dir=Path(info.config_dir),
            data_dir=Path(info.data_dir),
            dry_run=dry_run,
            purge=purge,
            keep_package=keep_package,
        ),
        "auto_update_if_due_fn": lambda: auto_update_if_due(
            project_root,
            config_dir=Path(info.config_dir),
            git_bin=git_bin,
        ),
        "data_dir": info.data_dir,
        "git_summary_fn": lambda repo_dir=None, remote="origin": get_git_summary(
            repo_dir=repo_dir, remote=remote, git_bin=git_bin
        ),
        "local_git_use_case": LocalGitUseCase(
            check_git_installation,
            install_git_optional,
            configure_git_identity,
            project_root,
            contrib_checker=check_contribution_policy,
        ),
        "config_dir": info.config_dir,
        "profile": profile,
        "project_root": project_root,
        "auto_install_git_fn": lambda: auto_install_git_windows(project_root),
        "manifest_session_factory": lambda app_name, cfg_dir, prof: start_manifest_wizard_session(
            app_name, cfg_dir, profile=prof
        ),
    }
    deps["environment_status_fn"] = lambda: collect_environment_status(deps)
    deps["web_guide_factory"] = lambda: WebGuideServer(deps)
    return run(argv, deps=deps)


if __name__ == "__main__":
    sys.exit(main())