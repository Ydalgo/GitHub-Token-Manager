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

    def __init__(self, session_store: SessionStore) -> None:
        self._session_store = session_store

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

    def __init__(self, session_store: SessionStore) -> None:
        self._session_store = session_store

    def build_env(self, base_env: dict[str, str], token: str, is_git: bool = True) -> dict[str, str]:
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
    ) -> int:
        if not command:
            raise UsageError("INVALID_ARGUMENT", "Indica el comando a ejecutar tras 'gtm exec --'")
        resolved = token or self._session_store.load()
        if not resolved:
            raise UsageError("CONFIG_ERROR", "No hay sesión guardada; ejecuta 'gtm login' primero")
        is_git = Path(command[0]).stem.lower() == "git"
        env = self.build_env(dict(base_env if base_env is not None else os.environ), resolved, is_git=is_git)
        completed = runner(command, env=env)
        return int(completed.returncode)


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
            },
        }


class CreateInstallationTokenUseCase:
    """Genera y cachea un token temporal de instalación acotado a repositorios y permisos (F2)."""

    _REFRESH_MARGIN = timedelta(minutes=5)

    def __init__(
        self,
        config_store: ConfigStore,
        key_provider: KeyProvider,
        token_signer: TokenSigner,
        clock: Clock,
        github_api: GitHubApiClient,
        session_store: SessionStore | None = None,
        token_cache: InstallationTokenCache | None = None,
    ) -> None:
        self._config_store = config_store
        self._key_provider = key_provider
        self._token_signer = token_signer
        self._clock = clock
        self._github_api = github_api
        self._session_store = session_store
        self._token_cache = token_cache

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
        installation_id: int,
        repositories: list[str] | None = None,
        permissions: dict[str, str] | None = None,
        config: dict | None = None,
        save_session: bool = False,
        force_refresh: bool = False,
    ) -> dict:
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

        cfg = config or self._config_store.load()
        jwt_token = _app_credentials(
            self._config_store,
            self._key_provider,
            self._token_signer,
            self._clock,
            cfg,
        )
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
            "git": self._detector("git", None),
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