# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Casos de uso de la capa de aplicación.

Coordinan los puertos para cumplir una operación concreta. No conocen
implementaciones concretas ni realizan entrada y salida directamente.
"""

from __future__ import annotations

import base64
import os
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from github_token_manager.application.ports import (
    BackupManager,
    Clock,
    ConfigStore,
    GitHubApiClient,
    InstallationTokenCache,
    KeyProvider,
    OAuthDeviceFlow,
    SessionStore,
    SystemInfoProvider,
    TokenSigner,
)
from github_token_manager.domain.backup_policy import (
    OAUTH_FULL_ACCOUNT_WARNING,
    is_allowed_exec_binary,
    is_destructive_command,
    is_protected_branch_force_push,
    requires_explicit_confirmation,
)
from github_token_manager.domain.github_command import (
    extract_git_workdir,
    find_forbidden_git_status_files,
    infer_permissions_from_command,
    infer_repo_from_command,
    parse_github_repo_slug,
)
from github_token_manager.errors import AuthError, UsageError


class PlatformInfoUseCase:
    """Expone la información de base del sistema.

    Parámetro:
        system_info: proveedor de información del sistema (puerto).
    """

    def __init__(self, system_info: SystemInfoProvider) -> None:
        self._system_info = system_info

    def execute(self) -> dict:
        """Devuelve un dict JSON-serializable con la información."""
        info = self._system_info.get()
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": {
                "os": info.os_name,
                "arch": info.arch,
                "machine": info.machine,
                "python_version": info.python_version,
                "config_dir": info.config_dir,
                "data_dir": info.data_dir,
            },
        }


def _app_credentials(config_store: ConfigStore, key_provider: KeyProvider, token_signer: TokenSigner,
                     clock: Clock, config: dict) -> str:
    """Prepara el JWT de la aplicación a partir de la configuración."""
    pem = key_provider.load(config["private_key_path"])
    return token_signer.sign_app_jwt(config["app_id"], pem, clock.now())


class AppVerifyUseCase:
    """Verifica las credenciales de la app consultando `GET /app`."""

    def __init__(self, config_store: ConfigStore, key_provider: KeyProvider,
                 token_signer: TokenSigner, clock: Clock, github_api: GitHubApiClient) -> None:
        self._config_store = config_store
        self._key_provider = key_provider
        self._token_signer = token_signer
        self._clock = clock
        self._github_api = github_api

    def execute(self, config: dict | None = None) -> dict:
        cfg = config or self._config_store.load()
        jwt_token = _app_credentials(self._config_store, self._key_provider, self._token_signer, self._clock, cfg)
        app = self._github_api.get_app(jwt_token)
        # El payload solo expone campos no sensibles; el JWT nunca se devuelve.
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": {
                "app": {
                    "id": app.get("id"),
                    "slug": app.get("slug"),
                    "name": app.get("name"),
                },
            },
        }


class DoctorUseCase:
    """Diagnostica si el programa puede autenticarse contra GitHub.

    No lanza excepciones: devuelve una lista de comprobaciones con
    estado `ok`, `warn` o `fail`, y una recomendación final. Así el
    usuario ve de un vistazo qué falta, sin buscar entre excepciones.
    """

    def __init__(self, config_store: ConfigStore, key_provider: KeyProvider,
                 token_signer: TokenSigner, clock: Clock, github_api: GitHubApiClient,
                 check_network: bool = False) -> None:
        self._config_store = config_store
        self._key_provider = key_provider
        self._token_signer = token_signer
        self._clock = clock
        self._github_api = github_api
        self._check_network = check_network

    def execute(self, config: dict | None = None, check_network: bool | None = None,
                config_path: str | None = None) -> dict:
        if check_network is not None:
            self._check_network = check_network
        checks: list[dict] = []

        # 1. Configuración
        try:
            if config is None:
                cfg = self._config_store.load(config_path)
            else:
                cfg = config
            checks.append({"name": "configuracion", "status": "ok", "detail": "config.json cargado"})
        except Exception as exc:  # noqa: BLE001 (el doctor no debe romper)
            checks.append({
                "name": "configuracion",
                "status": "fail",
                "detail": f"{type(exc).__name__}: {exc}",
            })
            return self._payload(checks, ok=False,
                                 next_step="Crea config.json con 'app_id' y 'private_key_path' (usa: gtm init)")

        # 2. Clave privada
        try:
            pem = self._key_provider.load(cfg["private_key_path"])
            checks.append({"name": "clave_privada", "status": "ok", "detail": "PEM legible"})
        except Exception as exc:  # noqa: BLE001
            checks.append({"name": "clave_privada", "status": "fail",
                           "detail": f"{type(exc).__name__}: {exc}"})
            return self._payload(checks, ok=False,
                                 next_step="Indica en config.json la ruta de la clave .pem de la GitHub App")

        # 3. Criptografía y JWT
        try:
            if self._token_signer is None:
                raise RuntimeError("PyJWT/cryptography no disponible")
            self._token_signer.sign_app_jwt(cfg["app_id"], pem, self._clock.now())
            checks.append({"name": "firma_jwt", "status": "ok", "detail": "JWT RS256 firmado"})
        except Exception as exc:  # noqa: BLE001
            checks.append({"name": "firma_jwt", "status": "fail",
                           "detail": f"{type(exc).__name__}: {exc}"})
            return self._payload(checks, ok=False,
                                 next_step="Instala la dependencia: pip install PyJWT cryptography")

        if not self._check_network:
            checks.append({"name": "github", "status": "warn",
                           "detail": "Comprobación de red omitida (añade --network para probar contra GitHub)"})
            return self._payload(checks, ok=True, next_step=None)

        # 4. GitHub real
        try:
            jwt_token = self._token_signer.sign_app_jwt(cfg["app_id"], pem, self._clock.now())
            app = self._github_api.get_app(jwt_token)
            checks.append({"name": "github", "status": "ok",
                           "detail": f"App verificada: {app.get('slug') or app.get('name')}"})
            return self._payload(checks, ok=True, next_step=None)
        except Exception as exc:  # noqa: BLE001
            checks.append({"name": "github", "status": "fail",
                           "detail": f"{type(exc).__name__}: {exc}"})
            return self._payload(
                checks, ok=False,
                next_step="Revisa que el App ID y la clave correspondan a la misma GitHub App y que tenga conexión",
            )

    @staticmethod
    def _payload(checks: list[dict], ok: bool, next_step: str | None) -> dict:
        return {
            "schema": "gtm/v1",
            "ok": ok,
            "data": {"checks": checks, "next_step": next_step},
        }


class LoginUseCase:
    """Completa el device flow y obtiene el token de usuario.

    No imprime ni devuelve el token salvo a través del método `token()`.
    La presentación inyecta `notify` (para mostrar el código y la URL) y
    `sleep` (para el sondeo) de modo que el caso de uso se puede probar
    sin red ni demoras reales.
    """

    def __init__(
        self,
        oauth: OAuthDeviceFlow,
        notify=None,
        sleep=time.sleep,
        open_browser=None,
        session_store: SessionStore | None = None,
    ) -> None:
        self._oauth = oauth
        self._notify = notify or (lambda msg: None)
        self._sleep = sleep
        self._open_browser = open_browser
        self._session_store = session_store

    def execute(self, client_id: str, scope: str = "") -> str:
        self._notify(OAUTH_FULL_ACCOUNT_WARNING)
        code_info = self._oauth.request_device_code(client_id, scope)

        required = ("device_code", "user_code", "verification_uri", "expires_in", "interval")
        for field in required:
            if field not in code_info:
                raise AuthError("El servidor de GitHub no devolvió los datos de dispositivo esperados")

        device_code = code_info["device_code"]
        expires_in = int(code_info["expires_in"])
        interval = max(5, int(code_info.get("interval", 5)))

        self._notify(f"Abre: {code_info['verification_uri']}")
        self._notify(f"Código: {code_info['user_code']}")
        if self._open_browser is not None:
            try:
                self._open_browser(code_info["verification_uri"])
            except Exception:
                # Si no hay entorno gráfico o falla el navegador, el usuario ya tiene la URL.
                pass
        self._notify("Esperando tu autorización en el navegador...")

        deadline = time.monotonic() + expires_in
        while True:
            self._sleep(interval)
            if time.monotonic() > deadline:
                raise AuthError("El código de autorización ha caducado; vuelve a ejecutar 'gtm login'")
            try:
                token_info = self._oauth.poll_access_token(client_id, device_code)
            except AuthError:
                # GitHub devuelve error de pendiente (slow_down/authorization_pending)
                # sin resultado; seguimos sondeando hasta caducar.
                continue
            access_token = token_info.get("access_token")
            if access_token:
                if self._session_store is not None:
                    self._session_store.save(access_token)
                return access_token
            # Si hubo un error definitivo (denied) se informa y se detiene.
            if token_info.get("error") in ("access_denied", "expired_token"):
                raise AuthError(f"La autorización no se completó ({token_info['error']})")


class WhoAmIUseCase:
    """Comprueba conectividad real con GitHub usando un token personal.

    El token se recibe por argumento o por variable de entorno y nunca
    se devuelve en la salida.
    """

    def __init__(self, github_api: GitHubApiClient) -> None:
        self._github_api = github_api

    def execute(self, token: str) -> dict:
        user = self._github_api.get_user(token)
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": {"login": user.get("login"), "type": user.get("type")},
        }


class ListInstallationsUseCase:
    """Lista las instalaciones accesibles de la app."""

    def __init__(self, config_store: ConfigStore, key_provider: KeyProvider,
                 token_signer: TokenSigner, clock: Clock, github_api: GitHubApiClient) -> None:
        self._config_store = config_store
        self._key_provider = key_provider
        self._token_signer = token_signer
        self._clock = clock
        self._github_api = github_api

    def execute(self, config: dict | None = None) -> dict:
        cfg = config or self._config_store.load()
        jwt_token = _app_credentials(self._config_store, self._key_provider, self._token_signer, self._clock, cfg)
        raw = self._github_api.get_installations(jwt_token)
        items = raw if isinstance(raw, list) else raw.get("installations", [])
        installations = [
            {
                "id": item.get("id"),
                "account": (item.get("account") or {}).get("login"),
                "app_slug": item.get("app_slug"),
            }
            for item in items
        ]
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": {"installations": installations, "total": len(installations)},
        }


class GitCredentialUseCase:
    """Provee credenciales de GitHub a `git` mediante el protocolo credential helper."""

    def __init__(
        self,
        session_store: SessionStore,
        backup_manager: BackupManager | None = None,
        revoke_fn=None,
        config_store: ConfigStore | None = None,
        audit_log=None,
        cloud_backup_use_case=None,
        auto_app_use_case: CreateInstallationTokenUseCase | None = None,
    ) -> None:
        self._session_store = session_store
        self._backup_manager = backup_manager
        self._revoke_fn = revoke_fn
        self._config_store = config_store
        self._audit_log = audit_log
        self._cloud_backup = cloud_backup_use_case
        self._auto_app_use_case = auto_app_use_case

    def execute(self, action: str, attrs: dict[str, str]) -> dict[str, str] | None:
        if action != "get":
            return None
        if attrs.get("protocol") != "https" or attrs.get("host") != "github.com":
            return None
        token = self._session_store.load()
        if not token:
            return None
        return {
            "protocol": "https",
            "host": "github.com",
            "username": "x-access-token",
            "password": token,
        }


class ExecWithSessionUseCase:
    """Ejecuta un subproceso inyectando el token de sesión en su entorno.

    Evita exponer el token en argumentos de línea de comandos o archivos en
    disco: usa variables de entorno (`GITHUB_TOKEN`, `GH_TOKEN`) y la
    configuración por entorno de Git (`GIT_CONFIG_COUNT`) para autenticar
    `https://github.com` sin invocar `sh -c`.
    """

    def __init__(
        self,
        session_store: SessionStore,
        backup_manager: BackupManager | None = None,
        revoke_fn=None,
        config_store: ConfigStore | None = None,
        audit_log=None,
        cloud_backup_use_case=None,
        auto_app_use_case: CreateInstallationTokenUseCase | None = None,
    ) -> None:
        self._session_store = session_store
        self._backup_manager = backup_manager
        self._revoke_fn = revoke_fn
        self._config_store = config_store
        self._audit_log = audit_log
        self._cloud_backup = cloud_backup_use_case
        self._auto_app_use_case = auto_app_use_case

    def build_env(
        self,
        base_env: dict[str, str],
        token: str,
        is_git: bool = True,
        rewrite_ssh: bool = False,
    ) -> dict[str, str]:
        env = dict(base_env)
        env["GITHUB_TOKEN"] = token
        env["GH_TOKEN"] = token
        if not is_git:
            return env

        env["GIT_TERMINAL_PROMPT"] = "0"
        basic = base64.b64encode(f"x-access-token:{token}".encode("utf-8")).decode("ascii")
        try:
            existing = int(env.get("GIT_CONFIG_COUNT", "0"))
        except ValueError:
            existing = 0

        entries = [
            ("credential.helper", ""),
            ("http.https://github.com/.extraheader", f"AUTHORIZATION: basic {basic}"),
        ]
        if rewrite_ssh:
            entries.extend([
                ("url.https://github.com/.insteadOf", "git@github.com:"),
                ("url.https://github.com/.insteadOf", "ssh://git@github.com/"),
            ])
        for idx, (key, value) in enumerate(entries):
            pos = existing + idx
            env[f"GIT_CONFIG_KEY_{pos}"] = key
            env[f"GIT_CONFIG_VALUE_{pos}"] = value
        env["GIT_CONFIG_COUNT"] = str(existing + len(entries))
        return env

    def execute(
        self,
        command: list[str],
        runner=subprocess.run,
        base_env: dict[str, str] | None = None,
        token: str | None = None,
        repo_dir: str | None = None,
        confirm_destructive: bool = False,
        revoke_after: bool = False,
        allow_any_binary: bool = False,
        auto_app: bool = False,
        permissions: dict[str, str] | None = None,
    ) -> int:
        if not command:
            raise UsageError("INVALID_ARGUMENT", "Indica el comando a ejecutar tras 'gtm exec --'")
        sub = command[1] if len(command) > 1 else ""
        if not allow_any_binary and not is_allowed_exec_binary(command):
            if self._audit_log is not None:
                self._audit_log.record(command[0], sub, "blocked", "BINARY_NOT_ALLOWED")
            raise UsageError(
                "BINARY_NOT_ALLOWED",
                f"Por seguridad ante prompt injection, 'gtm exec' solo permite 'git' y 'gh' "
                f"(recibido: '{Path(command[0]).name}'). Usa --allow-any-binary bajo confirmación humana.",
            )
        prot, prot_reason = is_protected_branch_force_push(command)
        if prot and not confirm_destructive:
            if self._audit_log is not None:
                self._audit_log.record(command[0], sub, "blocked", "PROTECTED_BRANCH_BLOCKED")
            raise UsageError(
                "PROTECTED_BRANCH_BLOCKED",
                f"Operación bloqueada ({prot_reason}): repite con 'gtm exec --confirm-destructive -- ...'",
            )
        critical, crit_reason = requires_explicit_confirmation(command)
        if critical and not confirm_destructive:
            if self._audit_log is not None:
                self._audit_log.record(command[0], sub, "blocked", "CONFIRMATION_REQUIRED")
            raise UsageError(
                "CONFIRMATION_REQUIRED",
                f"Operación crítica de cuenta ({crit_reason}): repite con 'gtm exec --confirm-destructive -- ...'",
            )

        ephemeral_token: str | None = None
        if token:
            resolved = token
        elif auto_app:
            if self._auto_app_use_case is None or not self._auto_app_use_case.is_app_configured():
                raise UsageError("CONFIG_ERROR", "Falta configurar la GitHub App para usar --auto-app")
            ephemeral_token, _ = self._auto_app_use_case.issue_ephemeral_token(
                command,
                repo_dir=repo_dir,
                permissions=permissions,
            )
            resolved = ephemeral_token
        else:
            saved = self._session_store.load()
            app_ready = self._auto_app_use_case is not None and self._auto_app_use_case.is_app_configured()
            if not saved:
                if app_ready:
                    ephemeral_token, _ = self._auto_app_use_case.issue_ephemeral_token(
                        command,
                        repo_dir=repo_dir,
                        permissions=permissions,
                    )
                    resolved = ephemeral_token
                else:
                    raise UsageError("CONFIG_ERROR", "No hay sesión guardada; ejecuta 'gtm login' primero")
            elif app_ready and not self._auto_app_use_case.is_cached_session_sufficient(
                saved,
                command,
                repo_dir=repo_dir,
                permissions=permissions,
            ):
                ephemeral_token, _ = self._auto_app_use_case.issue_ephemeral_token(
                    command,
                    repo_dir=repo_dir,
                    permissions=permissions,
                )
                resolved = ephemeral_token
            else:
                resolved = saved

        is_git = Path(command[0]).stem.lower() == "git"
        rewrite_ssh = (
            is_git
            and self._auto_app_use_case is not None
            and self._auto_app_use_case.uses_ssh_remote(command, repo_dir=repo_dir)
        )
        base = dict(base_env if base_env is not None else os.environ)
        env = self.build_env(base, resolved, is_git=is_git, rewrite_ssh=rewrite_ssh)
        auto_revoke = revoke_after
        if not auto_revoke and self._config_store is not None:
            try:
                cfg = self._config_store.load()
                auto_revoke = bool(cfg.get("auto_revoke_after_exec", False))
            except UsageError:
                pass
        try:
            if self._backup_manager is not None:
                destructive, reason = is_destructive_command(command)
                if destructive:
                    bin_stem = Path(command[0]).stem.lower()
                    require_remote = (bin_stem == "gh") or (bin_stem == "git" and "push" in [c.lower() for c in command[1:]])
                    self._backup_manager.ensure_backup_before_destructive(
                        repo_dir or os.getcwd(),
                        reason or "operación destructiva",
                        env=env,
                        require_remote=require_remote,
                    )
                    if self._cloud_backup is not None and self._cloud_backup.is_auto_cloud_enabled():
                        self._cloud_backup.push_snapshot(repo_dir=repo_dir or os.getcwd())
            completed = runner(command, env=env)
            if (
                int(completed.returncode) != 0
                and ephemeral_token is None
                and token is None
                and self._auto_app_use_case is not None
                and self._auto_app_use_case.is_app_configured()
            ):
                try:
                    ephemeral_token, _ = self._auto_app_use_case.issue_ephemeral_token(
                        command,
                        repo_dir=repo_dir,
                        permissions=permissions,
                    )
                except UsageError:
                    ephemeral_token = None
                if ephemeral_token is not None:
                    retry_env = self.build_env(base, ephemeral_token, is_git=is_git, rewrite_ssh=rewrite_ssh)
                    completed = runner(command, env=retry_env)
            if self._audit_log is not None:
                self._audit_log.record(command[0], sub, f"rc_{completed.returncode}")
            return int(completed.returncode)
        finally:
            if ephemeral_token is not None and self._auto_app_use_case is not None:
                try:
                    self._auto_app_use_case.revoke_ephemeral_token(ephemeral_token)
                except Exception:
                    pass
            elif auto_revoke and token is None and self._revoke_fn is not None:
                try:
                    self._revoke_fn()
                except Exception:
                    pass


class StartSessionUseCase:
    """Flujo completo de inicio: reutiliza sesión válida o inicia login."""

    DEFAULT_CLIENT_ID = "Ov23liDwghbsuBIYPj8B"

    def __init__(
        self,
        session_store: SessionStore,
        login_use_case: LoginUseCase,
        whoami_use_case: WhoAmIUseCase,
        config_store: ConfigStore | None = None,
    ) -> None:
        self._session_store = session_store
        self._login = login_use_case
        self._whoami = whoami_use_case
        self._config_store = config_store

    def _configured_client_id(self) -> str | None:
        if self._config_store is None:
            return None
        try:
            cfg = self._config_store.load()
        except UsageError:
            return None
        value = cfg.get("oauth_client_id")
        return value.strip() if isinstance(value, str) and value.strip() else None

    def execute(self, client_id: str | None = None, scope: str = "repo workflow") -> dict:
        token = self._session_store.load()
        if token:
            try:
                who = self._whoami.execute(token)
                return {
                    "schema": "gtm/v1",
                    "ok": True,
                    "data": {
                        "logged_in": True,
                        "login": who["data"].get("login"),
                        "session": "activa",
                        "warning": OAUTH_FULL_ACCOUNT_WARNING,
                        "recommended_auth": "GitHub App acotada por proyecto (gtm app token --repo <owner/repo>)",
                    },
                }
            except AuthError:
                pass

        resolved_client_id = client_id or self._configured_client_id() or self.DEFAULT_CLIENT_ID
        new_token = self._login.execute(resolved_client_id, scope=scope)
        who = self._whoami.execute(new_token)
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": {
                "logged_in": True,
                "login": who["data"].get("login"),
                "session": "nueva",
                "warning": OAUTH_FULL_ACCOUNT_WARNING,
                "recommended_auth": "GitHub App acotada por proyecto (gtm app token --repo <owner/repo>)",
            },
        }


class CreateInstallationTokenUseCase:
    """Genera y cachea un token temporal de instalación acotado a repositorios y permisos (F2)."""

    _REFRESH_MARGIN = timedelta(minutes=5)

    def __init__(
        self,
        config_store: ConfigStore,
        key_provider: KeyProvider,
        token_signer: TokenSigner | None,
        clock: Clock,
        github_api: GitHubApiClient,
        session_store: SessionStore | None = None,
        token_cache: InstallationTokenCache | None = None,
        remote_url_fn=None,
    ) -> None:
        self._config_store = config_store
        self._key_provider = key_provider
        self._token_signer = token_signer
        self._clock = clock
        self._github_api = github_api
        self._session_store = session_store
        self._token_cache = token_cache
        self._remote_url_fn = remote_url_fn

    def is_app_configured(self, config: dict | None = None) -> bool:
        """Indica si existen credenciales de GitHub App y firmador JWT disponibles."""
        if self._token_signer is None:
            return False
        try:
            cfg = config or self._config_store.load()
        except UsageError:
            return False
        return bool(cfg and cfg.get("app_id") and cfg.get("private_key_path"))

    def uses_ssh_remote(self, command: list[str], repo_dir: str | None = None) -> bool:
        """Indica si el remoto `origin` del repositorio usa URL SSH de GitHub."""
        if self._remote_url_fn is None:
            return False
        effective_dir = extract_git_workdir(command) or repo_dir
        url = self._remote_url_fn(effective_dir) or ""
        lower = url.strip().lower()
        return lower.startswith("git@github.com:") or lower.startswith("ssh://git@github.com/")

    def is_cached_session_sufficient(
        self,
        token: str,
        command: list[str],
        repo_dir: str | None = None,
        permissions: dict[str, str] | None = None,
    ) -> bool:
        """Comprueba si el token guardado cubre sin caducar el repo y permisos del comando."""
        if not token.startswith("ghs_"):
            return True
        if self._token_cache is None:
            return True
        entry = self._token_cache.load_entry()
        if not entry or entry.get("token") != token:
            return False
        raw_exp = entry.get("expires_at")
        if not raw_exp:
            return False
        try:
            expires_at = datetime.fromisoformat(str(raw_exp).replace("Z", "+00:00"))
        except ValueError:
            return False
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= self._clock.now() + timedelta(minutes=1):
            return False
        repos, _ = self._resolve_repo_and_owner(None, repo_dir=repo_dir, command=command)
        cached_repos = entry.get("repositories") or []
        if repos and cached_repos and not set(repos).issubset(set(cached_repos)):
            return False
        needed = dict(permissions) if permissions else infer_permissions_from_command(command)
        granted = entry.get("permissions") or {}
        for key, req_level in needed.items():
            cur_level = granted.get(key)
            if not cur_level:
                return False
            if req_level == "write" and cur_level != "write":
                return False
        return True

    def _resolve_repo_and_owner(
        self,
        repositories: list[str] | None,
        repo_dir: str | None = None,
        command: list[str] | None = None,
    ) -> tuple[list[str] | None, str | None]:
        inferred_owner: str | None = None
        if repositories:
            normalized_repos: list[str] = []
            for raw_repo in repositories:
                parsed = parse_github_repo_slug(raw_repo)
                if parsed is not None:
                    owner, repo_name = parsed
                    if inferred_owner is None:
                        inferred_owner = owner
                    normalized_repos.append(repo_name)
                    continue
                item = raw_repo.strip().rstrip("/").removesuffix(".git")
                if "/" in item:
                    item = item.rsplit("/", 1)[-1]
                if not item:
                    raise UsageError("INVALID_ARGUMENT", f"Nombre de repositorio inválido: '{raw_repo}'")
                normalized_repos.append(item)
            if inferred_owner is None and self._remote_url_fn is not None:
                parsed_remote = parse_github_repo_slug(self._remote_url_fn(repo_dir))
                if parsed_remote is not None:
                    inferred_owner = parsed_remote[0]
            return normalized_repos, inferred_owner

        if command:
            parsed_cmd = infer_repo_from_command(command)
            if parsed_cmd is not None:
                return [parsed_cmd[1]], parsed_cmd[0]

        if self._remote_url_fn is not None:
            effective_dir = (extract_git_workdir(command) if command else None) or repo_dir
            parsed_remote = parse_github_repo_slug(self._remote_url_fn(effective_dir))
            if parsed_remote is not None:
                return [parsed_remote[1]], parsed_remote[0]
        return None, None

    def _resolve_installation_id(
        self,
        installation_id: int | None,
        owner: str | None,
        jwt_token: str,
    ) -> int:
        if installation_id is not None:
            return int(installation_id)
        installations = self._github_api.get_installations(jwt_token)
        if not isinstance(installations, list) or not installations:
            raise UsageError("CONFIG_ERROR", "No hay instalaciones disponibles para la GitHub App")
        if owner:
            matches = [
                inst for inst in installations
                if str((inst.get("account") or {}).get("login") or "").lower() == owner.lower()
            ]
            if len(matches) == 1:
                return int(matches[0]["id"])
            if not matches:
                raise UsageError("CONFIG_ERROR", f"No hay instalación de la GitHub App para '{owner}'")
            raise UsageError(
                "CONFIG_ERROR",
                f"Múltiples instalaciones coinciden con '{owner}'; indica --installation-id",
            )
        if len(installations) == 1:
            return int(installations[0]["id"])
        raise UsageError(
            "CONFIG_ERROR",
            "No se pudo deducir --installation-id; indícalo o ejecuta dentro de un repositorio GitHub",
        )

    def _build_jwt(self, config: dict | None = None) -> tuple[dict, str]:
        if self._token_signer is None:
            raise UsageError(
                "CONFIG_ERROR",
                "Falta la dependencia de firma (PyJWT/cryptography). Instálala con: pip install PyJWT cryptography",
            )
        cfg = config or self._config_store.load()
        if not cfg.get("app_id") or not cfg.get("private_key_path"):
            raise UsageError("CONFIG_ERROR", "La GitHub App no está configurada (faltan app_id/private_key_path)")
        jwt_token = _app_credentials(
            self._config_store,
            self._key_provider,
            self._token_signer,
            self._clock,
            cfg,
        )
        return cfg, jwt_token

    def _valid_cached(
        self,
        installation_id: int,
        repositories: list[str] | None,
        permissions: dict[str, str] | None,
    ) -> dict | None:
        if self._token_cache is None:
            return None
        entry = self._token_cache.load_entry()
        if not entry or not entry.get("token") or not entry.get("expires_at"):
            return None
        if int(entry.get("installation_id", -1)) != int(installation_id):
            return None
        if sorted(entry.get("repositories") or []) != sorted(repositories or []):
            return None
        if (entry.get("permissions") or {}) != (permissions or {}):
            return None
        try:
            expires_at = datetime.fromisoformat(str(entry["expires_at"]).replace("Z", "+00:00"))
        except ValueError:
            return None
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= self._clock.now() + self._REFRESH_MARGIN:
            return None
        return entry

    def execute(
        self,
        installation_id: int | None = None,
        repositories: list[str] | None = None,
        permissions: dict[str, str] | None = None,
        config: dict | None = None,
        save_session: bool = False,
        force_refresh: bool = False,
        repo_dir: str | None = None,
    ) -> dict:
        repositories, inferred_owner = self._resolve_repo_and_owner(repositories, repo_dir=repo_dir)

        jwt_token: str | None = None
        if installation_id is None:
            _, jwt_token = self._build_jwt(config)
            installation_id = self._resolve_installation_id(None, inferred_owner, jwt_token)

        if not force_refresh:
            cached_entry = self._valid_cached(installation_id, repositories, permissions)
            if cached_entry is not None:
                if save_session and self._session_store is not None:
                    self._session_store.save(cached_entry["token"])
                return {
                    "schema": "gtm/v1",
                    "ok": True,
                    "data": {
                        "installation_id": installation_id,
                        "expires_at": cached_entry.get("expires_at"),
                        "permissions": cached_entry.get("permissions", {}),
                        "repositories": cached_entry.get("repositories", []),
                        "saved_to_session": bool(save_session and self._session_store is not None),
                        "cached": True,
                    },
                }

        if jwt_token is None:
            _, jwt_token = self._build_jwt(config)
        raw = self._github_api.create_installation_token(
            jwt_token,
            installation_id=installation_id,
            repositories=repositories,
            permissions=permissions,
        )
        token = raw.get("token")
        if not token:
            raise AuthError("GitHub no devolvió un token de instalación válido")
        repos_out = [r.get("name") for r in raw.get("repositories", []) if isinstance(r, dict) and r.get("name")]
        final_repos = repos_out or list(repositories or [])
        final_perms = raw.get("permissions", {})
        if self._token_cache is not None:
            self._token_cache.save_entry({
                "installation_id": installation_id,
                "token": token,
                "expires_at": raw.get("expires_at"),
                "repositories": final_repos,
                "permissions": final_perms,
            })
        if save_session and self._session_store is not None:
            self._session_store.save(token)
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": {
                "installation_id": installation_id,
                "expires_at": raw.get("expires_at"),
                "permissions": final_perms,
                "repositories": final_repos,
                "saved_to_session": bool(save_session and self._session_store is not None),
                "cached": False,
            },
        }

    def issue_ephemeral_token(
        self,
        command: list[str],
        repo_dir: str | None = None,
        permissions: dict[str, str] | None = None,
        config: dict | None = None,
    ) -> tuple[str, dict]:
        """Genera un token efímero en memoria sin persistir en disco ni sobrescribir la sesión."""
        repositories, inferred_owner = self._resolve_repo_and_owner(
            None,
            repo_dir=repo_dir,
            command=command,
        )
        if not repositories or not inferred_owner:
            raise UsageError(
                "CONFIG_ERROR",
                "No se pudo deducir el repositorio GitHub desde 'origin' o los argumentos del comando",
            )
        effective_perms = dict(permissions) if permissions else infer_permissions_from_command(command)
        _, jwt_token = self._build_jwt(config)
        installation_id = self._resolve_installation_id(None, inferred_owner, jwt_token)
        raw = self._github_api.create_installation_token(
            jwt_token,
            installation_id=installation_id,
            repositories=repositories,
            permissions=effective_perms,
        )
        token = raw.get("token")
        if not token:
            raise AuthError("GitHub no devolvió un token de instalación válido")
        return token, {
            "installation_id": installation_id,
            "repositories": repositories,
            "permissions": raw.get("permissions", effective_perms),
        }

    def revoke_ephemeral_token(self, token: str) -> None:
        """Revoca en GitHub un token efímero en memoria sin alterar caché ni sesión en disco."""
        if token:
            self._github_api.revoke_installation_token(token)


class RevokeInstallationTokenUseCase:
    """Revoca el token temporal de instalación en GitHub y limpia la caché local."""

    def __init__(
        self,
        github_api: GitHubApiClient,
        token_cache: InstallationTokenCache,
        session_store: SessionStore | None = None,
    ) -> None:
        self._github_api = github_api
        self._token_cache = token_cache
        self._session_store = session_store

    def execute(self) -> dict:
        entry = self._token_cache.load_entry()
        token = entry.get("token") if entry else None
        if not token and self._session_store is not None:
            candidate = self._session_store.load()
            if candidate and candidate.startswith("ghs_"):
                token = candidate
        if not token:
            raise UsageError("CONFIG_ERROR", "No hay ningún token de instalación activo para revocar")
        self._github_api.revoke_installation_token(token)
        self._token_cache.clear()
        if self._session_store is not None and self._session_store.load() == token:
            self._session_store.clear()
        return {"schema": "gtm/v1", "ok": True, "data": {"revoked": True}}


class ToolsStatusUseCase:
    """Informa sobre la disponibilidad de herramientas externas y runtime local."""

    def __init__(self, detector, project_root: Path) -> None:
        self._detector = detector
        self._root = project_root

    def execute(self) -> dict:
        runtime_dir = self._root / "runtime"
        binarios_dir = self._root / "binarios"
        tools = {
            "git": self._detector(
                "git",
                [
                    binarios_dir / "cmd" / "git.exe",
                    binarios_dir / "git" / "cmd" / "git.exe",
                    binarios_dir / "bin" / "git",
                    Path("C:/Program Files/Git/cmd/git.exe"),
                    Path("C:/Program Files (x86)/Git/cmd/git.exe"),
                ],
            ),
            "gh": self._detector("gh", [binarios_dir / "gh.exe", binarios_dir / "gh"]),
            "python": self._detector("python", [runtime_dir / "python" / "python.exe", runtime_dir / "python" / "bin" / "python3"]),
        }
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": {
                "tools": tools,
                "runtime_present": runtime_dir.is_dir(),
                "binarios_present": binarios_dir.is_dir(),
            },
        }


class VerifyIntegrityUseCase:
    """Verifica la integridad SHA-256 de un binario o paquete descargado."""

    def __init__(self, verifier) -> None:
        self._verifier = verifier

    def execute(self, file_path: str, expected_sha256: str) -> dict:
        result = self._verifier(file_path, expected_sha256)
        return {"schema": "gtm/v1", "ok": True, "data": result}


class ProvisionToolUseCase:
    """Descarga, verifica por SHA-256 e instala en `binarios/` o `runtime/`."""

    def __init__(self, installer, project_root: Path) -> None:
        self._installer = installer
        self._root = project_root

    def execute(self, url: str, expected_sha256: str, target: str = "binarios", filename: str | None = None) -> dict:
        result = self._installer(
            url=url,
            expected_sha256=expected_sha256,
            project_root=self._root,
            target=target,
            filename=filename,
        )
        return {"schema": "gtm/v1", "ok": True, "data": result}


class AgentIntegrationUseCase:
    """Detecta e instala el conector en agentes de IA compatibles."""

    def __init__(self, detector, installer, uninstaller, project_root: Path) -> None:
        self._detector = detector
        self._installer = installer
        self._uninstaller = uninstaller
        self._root = project_root

    def status(self) -> dict:
        return {"schema": "gtm/v1", "ok": True, "data": {"agents": self._detector()}}

    def install(self, target: str, custom_dir: str | None = None) -> dict:
        if target == "all":
            if custom_dir:
                raise UsageError("INVALID_ARGUMENT", "No se puede combinar 'all' con --dir")
            detected = [a["agent"] for a in self._detector() if a["detected"]]
            results = [self._installer(agent, self._root) for agent in detected]
            return {"schema": "gtm/v1", "ok": True, "data": {"installed": results, "total": len(results)}}
        res = self._installer(target, self._root, custom_dir=custom_dir)
        return {"schema": "gtm/v1", "ok": True, "data": res}

    def uninstall(self, target: str, custom_dir: str | None = None) -> dict:
        if target == "all":
            if custom_dir:
                raise UsageError("INVALID_ARGUMENT", "No se puede combinar 'all' con --dir")
            all_agents = [a["agent"] for a in self._detector()]
            results = [self._uninstaller(agent) for agent in all_agents]
            return {"schema": "gtm/v1", "ok": True, "data": {"uninstalled": results}}
        res = self._uninstaller(target, custom_dir=custom_dir)
        return {"schema": "gtm/v1", "ok": True, "data": res}


class LocalGitUseCase:
    """Comprobación, descarga/instalación opcional, DCO/CLA y configuración de Git local."""

    def __init__(self, checker, installer, configurator, project_root: Path, contrib_checker=None) -> None:
        self._checker = checker
        self._installer = installer
        self._configurator = configurator
        self._root = project_root
        self._contrib_checker = contrib_checker

    def status(self) -> dict:
        return {"schema": "gtm/v1", "ok": True, "data": self._checker(self._root)}

    def install(self, url: str, expected_sha256: str, filename: str | None = None) -> dict:
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": self._installer(url, expected_sha256, self._root, filename=filename),
        }

    def configure(
        self,
        name: str,
        email: str,
        scope: str = "local",
        repo_dir: str | None = None,
        signoff: bool | None = None,
    ) -> dict:
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": self._configurator(name, email, scope=scope, repo_dir=repo_dir, signoff=signoff),
        }

    def contrib_check(self, repo_dir: str | None = None) -> dict:
        if self._contrib_checker is None:
            raise UsageError("INTERNAL_ERROR", "Comprobador DCO/CLA no disponible")
        return {"schema": "gtm/v1", "ok": True, "data": self._contrib_checker(repo_dir)}


class BackupUseCase:
    """Gestiona copias locales append-only, estadísticas y recuperación para IA (ADR-0007)."""

    def __init__(self, backup_manager: BackupManager, session_store: SessionStore | None = None) -> None:
        self._backup = backup_manager
        self._session_store = session_store

    def status(self, repo_dir: str | None = None) -> dict:
        data = self._backup.status(repo_dir=repo_dir)
        if self._session_store is not None and self._session_store.load():
            warnings = list(data.get("warnings", []))
            warnings.append({"code": "SESSION_ACTIVE_CHECK", "message": OAUTH_FULL_ACCOUNT_WARNING})
            data["warnings"] = warnings
        return {"schema": "gtm/v1", "ok": True, "data": data}

    def stats(self, repo_dir: str | None = None) -> dict:
        return {"schema": "gtm/v1", "ok": True, "data": self._backup.stats(repo_dir=repo_dir)}

    def configure(
        self,
        short_enabled: bool | None = None,
        long_enabled: bool | None = None,
        short_ttl_days: int | None = None,
        long_ttl_days: int | None = None,
        max_size_mb: int | None = None,
    ) -> dict:
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": self._backup.configure(
                short_enabled=short_enabled,
                long_enabled=long_enabled,
                short_ttl_days=short_ttl_days,
                long_ttl_days=long_ttl_days,
                max_size_mb=max_size_mb,
            ),
        }

    def snapshot(self, repo_dir: str | None = None, reason: str = "manual") -> dict:
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": self._backup.ensure_backup_before_destructive(
                repo_dir or os.getcwd(), reason, require_remote=False
            ),
        }

    def install_hooks(self, repo_dir: str | None = None, force: bool = False) -> dict:
        return {"schema": "gtm/v1", "ok": True, "data": self._backup.install_hooks(repo_dir=repo_dir, force=force)}

    def uninstall_hooks(self, repo_dir: str | None = None) -> dict:
        return {"schema": "gtm/v1", "ok": True, "data": self._backup.uninstall_hooks(repo_dir=repo_dir)}

    def list_snapshots(self, repo_dir: str | None = None, tier: str | None = None) -> dict:
        return {"schema": "gtm/v1", "ok": True, "data": self._backup.list_snapshots(repo_dir=repo_dir, tier=tier)}

    def inspect_snapshot(self, snapshot_id: str, repo_dir: str | None = None) -> dict:
        return {"schema": "gtm/v1", "ok": True, "data": self._backup.inspect_snapshot(snapshot_id, repo_dir=repo_dir)}

    def diff_snapshot(self, snapshot_id: str, path: str | None = None, repo_dir: str | None = None) -> dict:
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": self._backup.diff_snapshot(snapshot_id, path=path, repo_dir=repo_dir),
        }

    def restore_snapshot(
        self,
        snapshot_id: str,
        target_dir: str | None = None,
        path: str | None = None,
        branch: str | None = None,
        push_to: str | None = None,
        repo_dir: str | None = None,
    ) -> dict:
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": self._backup.restore_snapshot(
                snapshot_id=snapshot_id,
                target_dir=target_dir,
                path=path,
                branch=branch,
                push_to=push_to,
                repo_dir=repo_dir,
            ),
        }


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


class CloudBackupUseCase:
    """Orquesta copias remotas cifradas en la nube E2EE (ADR-0008 + ADR-0010)."""

    def __init__(
        self,
        key_store,
        config_store,
        provider_factory,
        encrypt_fn,
        decrypt_fn,
        git_bin: str = "git",
        credential_store=None,
    ) -> None:
        self._key_store = key_store
        self._config_store = config_store
        self._provider_factory = provider_factory
        self._encrypt = encrypt_fn
        self._decrypt = decrypt_fn
        self._git_bin = git_bin
        self._cred_store = credential_store

    def is_auto_cloud_enabled(self) -> bool:
        cfg = self._config_store.load()
        return bool(cfg and cfg.get("auto_cloud", False))

    def init_key(self, passphrase: str | None = None) -> dict:
        if passphrase is not None:
            data = self._key_store.save_secret(passphrase.encode("utf-8"))
        else:
            data = self._key_store.generate_if_missing()
        return {"schema": "gtm/v1", "ok": True, "data": data}

    def set_credentials(
        self,
        username: str | None = None,
        password: str | None = None,
        access_key: str | None = None,
        secret_key: str | None = None,
    ) -> dict:
        if self._cred_store is None:
            raise UsageError("INTERNAL_ERROR", "Almacén de credenciales cloud no disponible")
        creds = {
            "username": username or "",
            "password": password or "",
            "access_key_id": access_key or "",
            "secret_access_key": secret_key or "",
        }
        return {"schema": "gtm/v1", "ok": True, "data": self._cred_store.save_credentials(creds)}

    def configure(
        self,
        provider: str,
        target: str,
        endpoint: str | None = None,
        region: str | None = None,
        auto_cloud: bool | None = None,
    ) -> dict:
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": self._config_store.save(
                provider, target, endpoint=endpoint, region=region, auto_cloud=auto_cloud
            ),
        }

    def _active_provider(self):
        cfg = self._config_store.load()
        if not cfg:
            raise UsageError("CONFIG_ERROR", "Configura primero el destino cloud con 'gtm backup cloud configure'")
        return self._provider_factory(cfg["provider"], cfg["target"], cfg)

    def _active_secret(self) -> bytes:
        secret = self._key_store.load_secret()
        if not secret:
            raise UsageError("CONFIG_ERROR", "Falta la clave de cifrado cloud; ejecuta 'gtm backup cloud init-key'")
        return secret

    def push_snapshot(self, repo_dir: str | None = None) -> dict:
        import tempfile

        secret = self._active_secret()
        provider = self._active_provider()
        repo = Path(repo_dir or os.getcwd()).resolve()
        top = subprocess.run([self._git_bin, "rev-parse", "--show-toplevel"], cwd=repo, capture_output=True, text=True)
        if top.returncode == 0 and top.stdout.strip():
            repo = Path(top.stdout.strip()).resolve()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        remote_key = f"{repo.name}/{stamp}.gtmenc"

        with tempfile.TemporaryDirectory(prefix="gtm_cloud_") as tmp:
            bnd = Path(tmp) / "repo.bundle"
            enc = Path(tmp) / "repo.gtmenc"
            p = subprocess.run(
                [self._git_bin, "bundle", "create", str(bnd), "--all"],
                cwd=repo,
                capture_output=True,
                text=True,
            )
            if p.returncode != 0:
                raise UsageError("CONFIG_ERROR", f"No se pudo empaquetar el repositorio '{repo}': {p.stderr.strip()}")
            enc_info = self._encrypt(bnd, enc, secret)
            up_info = provider.upload_encrypted_bundle(str(enc), remote_key)
            return {
                "schema": "gtm/v1",
                "ok": True,
                "data": {**up_info, "encrypted_sha256": enc_info["sha256"]},
            }

    def list_remote(self, prefix: str = "") -> dict:
        provider = self._active_provider()
        items = provider.list_remote_bundles(prefix=prefix)
        return {
            "schema": "gtm/v1",
            "ok": True,
            "data": {"provider": provider.provider_name(), "bundles": items, "count": len(items)},
        }

    def restore_remote(self, remote_key: str, target_dir: str) -> dict:
        import tempfile

        secret = self._active_secret()
        provider = self._active_provider()
        dest = Path(target_dir).resolve()
        if dest.exists() and any(dest.iterdir()):
            raise UsageError("INVALID_ARGUMENT", f"El directorio destino '{dest}' ya existe y no está vacío")
        with tempfile.TemporaryDirectory(prefix="gtm_cloud_res_") as tmp:
            enc = Path(tmp) / "dl.gtmenc"
            bnd = Path(tmp) / "dl.bundle"
            provider.download_encrypted_bundle(remote_key, str(enc))
            self._decrypt(enc, bnd, secret)
            dest.mkdir(parents=True, exist_ok=True)
            p = subprocess.run([self._git_bin, "clone", str(bnd), str(dest)], capture_output=True, text=True)
            if p.returncode != 0:
                raise UsageError("CONFIG_ERROR", f"No se pudo restaurar el bundle descifrado: {p.stderr.strip()}")
            return {
                "schema": "gtm/v1",
                "ok": True,
                "data": {"restored": True, "remote_key": remote_key, "target_dir": str(dest)},
            }


class SelfUpdateUseCase:
    """Consulta la versión en ejecución y ejecuta la autoactualización de gtm e integraciones."""

    def __init__(self, version_fn, update_fn, detect_integrations_fn, project_root: Path) -> None:
        self._version_fn = version_fn
        self._update_fn = update_fn
        self._detect_integrations_fn = detect_integrations_fn
        self._project_root = project_root

    def version_status(self) -> dict:
        """Devuelve la versión actual y el estado/desfase de las extensiones instaladas."""
        info = dict(self._version_fn(self._project_root))
        targets = list(self._detect_integrations_fn())
        installed = [t for t in targets if t.get("installed")]
        outdated = [t["agent"] for t in installed if not t.get("up_to_date")]
        info["integrations"] = installed
        info["outdated_integrations"] = outdated
        info["all_integrations_up_to_date"] = len(outdated) == 0
        return {"schema": "gtm/v1", "ok": True, "data": info}

    def update(
        self,
        check_only: bool = False,
        pull: bool = True,
        update_path: bool = True,
        update_integrations: bool = True,
        install_missing: bool = False,
        sync_ecosystem: bool = False,
        tools_dir: str | None = None,
        run_async: bool = False,
    ) -> dict:
        """Actualiza código, backup local dual, PATH, extensiones y pilares del ecosistema."""
        res = self._update_fn(
            self._project_root,
            check_only=check_only,
            pull=pull,
            update_path=update_path,
            update_integrations=update_integrations,
            install_missing=install_missing,
            sync_ecosystem=sync_ecosystem,
            tools_dir=tools_dir,
            run_async=run_async,
        )
        return {"schema": "gtm/v1", "ok": True, "data": res}


class ShipUseCase:
    """Valida que no haya archivos locales/sensibles sin ignorar y realiza push autenticado."""

    def __init__(self, exec_use_case: ExecWithSessionUseCase, status_fn, branch_fn=None) -> None:
        self._exec_use_case = exec_use_case
        self._status_fn = status_fn
        self._branch_fn = branch_fn

    def execute(
        self,
        remote: str = "origin",
        branch: str | None = None,
        repo_dir: str | None = None,
        check_only: bool = False,
        extra_args: list[str] | None = None,
    ) -> int | dict:
        porcelain = self._status_fn(repo_dir)
        forbidden = find_forbidden_git_status_files(porcelain)
        if forbidden:
            raise UsageError(
                "SECURITY_BLOCKED",
                f"Archivos sensibles o locales sin ignorar en git status: {', '.join(forbidden)}",
            )
        if check_only:
            return {
                "schema": "gtm/v1",
                "ok": True,
                "data": {"clean_for_ship": True, "forbidden_files": []},
            }
        target_branch = branch or (self._branch_fn(repo_dir) if self._branch_fn else None)
        cmd = ["git", "push", remote]
        if target_branch:
            cmd.append(target_branch)
        if extra_args:
            cmd.extend(extra_args)
        return self._exec_use_case.execute(cmd, repo_dir=repo_dir)
