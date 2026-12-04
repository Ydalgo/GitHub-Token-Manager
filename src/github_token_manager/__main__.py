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
    SetupUseCase,
    StartSessionUseCase,
    ToolsStatusUseCase,
    VerifyIntegrityUseCase,
    WhoAmIUseCase,
)
from github_token_manager.infrastructure.agent_integrator import (
    detect_agent_targets,
    install_agent_integration,
    uninstall_agent_integration,
)
from github_token_manager.infrastructure.app_manifest import run_manifest_wizard
from github_token_manager.infrastructure.backup_store import GitBackupManager
from github_token_manager.infrastructure.cloud_crypto import CloudKeyStore, decrypt_file, encrypt_file
from github_token_manager.infrastructure.cloud_providers import (
    CloudConfigStore,
    LocalSyncFolderCloudProvider,
    RcloneCloudProvider,
)
from github_token_manager.infrastructure.oauth import GitHubOAuthDeviceFlow
from github_token_manager.infrastructure.clock import SystemClock
from github_token_manager.infrastructure.github_api import UrllibGitHubApiClient
from github_token_manager.infrastructure.git_local import (
    check_contribution_policy,
    check_git_installation,
    configure_git_identity,
    install_git_optional,
)
from github_token_manager.infrastructure.platform import PlatformSystemInfoProvider
from github_token_manager.infrastructure.session_store import (
    FileInstallationTokenCache,
    FileSessionStore,
    ProjectBindingStore,
)
from github_token_manager.infrastructure.storage import FileKeyProvider, JsonFileConfigStore
from github_token_manager.infrastructure.tools import detect_tool, download_and_install, verify_sha256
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


def _extract_profile(argv: list[str] | None, binding_store: ProjectBindingStore | None = None) -> str:
    args = argv if argv is not None else sys.argv[1:]
    for idx, item in enumerate(args):
        if item == "--profile" and idx + 1 < len(args):
            return args[idx + 1]
        if item.startswith("--profile="):
            return item.split("=", 1)[1]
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
    system_info_provider = PlatformSystemInfoProvider()
    info = system_info_provider.get()
    binding_store = ProjectBindingStore(info.data_dir)
    profile = _extract_profile(argv, binding_store=binding_store)
    token_signer = _build_token_signer()
    config_store = JsonFileConfigStore(info.config_dir, profile=profile)
    session_store = FileSessionStore(info.data_dir, profile=profile)
    token_cache = FileInstallationTokenCache(info.data_dir, profile=profile)
    project_root = Path(__file__).resolve().parents[2]
    git_info = check_git_installation(project_root)
    git_bin = git_info.get("path") or "git"
    backup_manager = GitBackupManager(
        data_dir=info.data_dir,
        config_dir=info.config_dir,
        profile=profile,
        git_bin=git_bin,
    )

    def _cloud_provider_factory(provider: str, target: str):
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
    )

    whoami_use_case = WhoAmIUseCase(github_api=UrllibGitHubApiClient())
    login_use_case = LoginUseCase(
        oauth=GitHubOAuthDeviceFlow(),
        notify=lambda msg: print(msg, file=sys.stderr, flush=True),
        open_browser=webbrowser.open,
        session_store=session_store,
    )

    deps: dict = {
        "platform_use_case": PlatformInfoUseCase(system_info_provider),
        "config_store": config_store,
        "key_provider": FileKeyProvider(),
        "token_signer": token_signer,
        "clock": SystemClock(),
        "github_api": UrllibGitHubApiClient(),
        "app_verify_use_case": AppVerifyUseCase(
            config_store=config_store,
            key_provider=FileKeyProvider(),
            token_signer=token_signer,
            clock=SystemClock(),
            github_api=UrllibGitHubApiClient(),
        ),
        "app_installations_use_case": ListInstallationsUseCase(
            config_store=config_store,
            key_provider=FileKeyProvider(),
            token_signer=token_signer,
            clock=SystemClock(),
            github_api=UrllibGitHubApiClient(),
        ),
        "app_token_use_case": CreateInstallationTokenUseCase(
            config_store=config_store,
            key_provider=FileKeyProvider(),
            token_signer=token_signer,
            clock=SystemClock(),
            github_api=UrllibGitHubApiClient(),
            session_store=session_store,
            token_cache=token_cache,
        ),
        "app_revoke_use_case": RevokeInstallationTokenUseCase(
            github_api=UrllibGitHubApiClient(),
            token_cache=token_cache,
            session_store=session_store,
        ),
        "doctor_use_case": DoctorUseCase(
            config_store=config_store,
            key_provider=FileKeyProvider(),
            token_signer=token_signer,
            clock=SystemClock(),
            github_api=UrllibGitHubApiClient(),
        ),
        "whoami_use_case": whoami_use_case,
        "session_store": session_store,
        "binding_store": binding_store,
        "git_credential_use_case": GitCredentialUseCase(session_store),
        "exec_use_case": ExecWithSessionUseCase(session_store, backup_manager=backup_manager),
        "backup_use_case": BackupUseCase(backup_manager, session_store=session_store),
        "cloud_backup_use_case": cloud_backup_uc,
        "setup_use_case": SetupUseCase(
            config_dir=info.config_dir,
            profile=profile,
            manifest_wizard=lambda name, cdir, prof: run_manifest_wizard(
                name, cdir, profile=prof, notify=lambda msg: print(msg, file=sys.stderr, flush=True)
            ),
            backup_manager=backup_manager,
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
            Path(__file__).resolve().parents[2],
        ),
        "verify_integrity_use_case": VerifyIntegrityUseCase(verify_sha256),
        "provision_tool_use_case": ProvisionToolUseCase(
            download_and_install,
            Path(__file__).resolve().parents[2],
        ),
        "agent_integration_use_case": AgentIntegrationUseCase(
            detect_agent_targets,
            install_agent_integration,
            uninstall_agent_integration,
            Path(__file__).resolve().parents[2],
        ),
        "local_git_use_case": LocalGitUseCase(
            check_git_installation,
            install_git_optional,
            configure_git_identity,
            Path(__file__).resolve().parents[2],
            contrib_checker=check_contribution_policy,
        ),
        "config_dir": info.config_dir,
    }
    return run(argv, deps=deps)


if __name__ == "__main__":
    sys.exit(main())