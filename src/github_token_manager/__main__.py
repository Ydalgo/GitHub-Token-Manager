"""Raíz de composición de GitHub Token Manager.

Es el único lugar que conoce implementaciones concretas y las inyecta
en los casos de uso (ADR-0003, sección 4.1). `python -m
github_token_manager` ejecuta este módulo.
"""

from __future__ import annotations

import sys
import webbrowser

from github_token_manager.application.use_cases import (
    AppVerifyUseCase,
    CreateInstallationTokenUseCase,
    DoctorUseCase,
    ExecWithSessionUseCase,
    GitCredentialUseCase,
    ListInstallationsUseCase,
    LoginUseCase,
    PlatformInfoUseCase,
    StartSessionUseCase,
    WhoAmIUseCase,
)
from github_token_manager.infrastructure.oauth import GitHubOAuthDeviceFlow
from github_token_manager.infrastructure.clock import SystemClock
from github_token_manager.infrastructure.github_api import UrllibGitHubApiClient
from github_token_manager.infrastructure.platform import PlatformSystemInfoProvider
from github_token_manager.infrastructure.session_store import FileSessionStore
from github_token_manager.infrastructure.storage import FileKeyProvider, JsonFileConfigStore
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


def main(argv: list[str] | None = None) -> int:
    """Cablea las dependencias y ejecuta la CLI."""
    system_info_provider = PlatformSystemInfoProvider()
    info = system_info_provider.get()
    token_signer = _build_token_signer()
    session_store = FileSessionStore(info.data_dir)

    whoami_use_case = WhoAmIUseCase(github_api=UrllibGitHubApiClient())
    login_use_case = LoginUseCase(
        oauth=GitHubOAuthDeviceFlow(),
        notify=lambda msg: print(msg, file=sys.stderr, flush=True),
        open_browser=webbrowser.open,
        session_store=session_store,
    )

    deps: dict = {
        "platform_use_case": PlatformInfoUseCase(system_info_provider),
        "config_store": JsonFileConfigStore(info.config_dir),
        "key_provider": FileKeyProvider(),
        "token_signer": token_signer,
        "clock": SystemClock(),
        "github_api": UrllibGitHubApiClient(),
        "app_verify_use_case": AppVerifyUseCase(
            config_store=JsonFileConfigStore(info.config_dir),
            key_provider=FileKeyProvider(),
            token_signer=token_signer,
            clock=SystemClock(),
            github_api=UrllibGitHubApiClient(),
        ),
        "app_installations_use_case": ListInstallationsUseCase(
            config_store=JsonFileConfigStore(info.config_dir),
            key_provider=FileKeyProvider(),
            token_signer=token_signer,
            clock=SystemClock(),
            github_api=UrllibGitHubApiClient(),
        ),
        "app_token_use_case": CreateInstallationTokenUseCase(
            config_store=JsonFileConfigStore(info.config_dir),
            key_provider=FileKeyProvider(),
            token_signer=token_signer,
            clock=SystemClock(),
            github_api=UrllibGitHubApiClient(),
            session_store=session_store,
        ),
        "doctor_use_case": DoctorUseCase(
            config_store=JsonFileConfigStore(info.config_dir),
            key_provider=FileKeyProvider(),
            token_signer=token_signer,
            clock=SystemClock(),
            github_api=UrllibGitHubApiClient(),
        ),
        "whoami_use_case": whoami_use_case,
        "session_store": session_store,
        "git_credential_use_case": GitCredentialUseCase(session_store),
        "exec_use_case": ExecWithSessionUseCase(session_store),
        "login_use_case": login_use_case,
        "start_use_case": StartSessionUseCase(
            session_store,
            login_use_case,
            whoami_use_case,
            config_store=JsonFileConfigStore(info.config_dir),
        ),
        "config_dir": info.config_dir,
    }
    return run(argv, deps=deps)


if __name__ == "__main__":
    sys.exit(main())