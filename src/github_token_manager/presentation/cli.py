# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Interfaz de línea de comandos (ADR-0003, sección 4.5).

Comandos iniciales:
    platform   -> diagnostica el sistema, rutas y versión en JSON.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from github_token_manager import __version__
from github_token_manager.application.use_cases import PlatformInfoUseCase
from github_token_manager.dependencias import detect_ecosystem_pillars
from github_token_manager.domain.github_command import resolve_permission_preset
from github_token_manager.errors import (
    AppError,
    EXIT_INTERNAL,
    EXIT_OK,
    EXIT_USAGE_OR_CONFIG,
    InternalError,
    UsageError,
)

PROG = "gtm"
from github_token_manager.presentation.cli_parser import (
    PROG,
    _GIT_COMMANDS_FOR_HINT,
    _GtmArgumentParser,
    _ParserError,
    _invalid_argument_suggestion,
    build_parser,
)
# Streams de salida y modo de serializacion. Por defecto las salidas del
# proceso; `run()` los sustituye con los que llegan en `deps` para poder
# probar sin redirecciones globales.
_STDOUT = sys.stdout
_STDERR = sys.stderr
_COMPACT = False
_ERRORS_TO_STDOUT = False

_DEFAULT_ERROR_SUGGESTIONS: dict[str, str] = {
    "INVALID_ARGUMENT": "Revisa los flags y argumentos con 'gtm --help' o 'gtm <subcomando> --help'.",
    "CONFIG_ERROR": "Ejecuta 'gtm doctor' o 'gtm inicio' para revisar la configuracion.",
    "AUTH_FAILED": "Verifica tu GitHub App o inicia sesion con 'gtm start'.",
    "NETWORK_ERROR": "Comprueba la conexion a GitHub o el acceso de red fuera del sandbox.",
    "FORBIDDEN": "Solicita permisos minimos adecuados (ej. --write / --pr) o revisa la instalacion de la App.",
    "SECURITY_BLOCKED": "Revisa los archivos señalados en 'git status' antes de continuar.",
}


def _configure_utf8_streams() -> None:
    """Fuerza UTF-8 en stdout/stderr para evitar UnicodeEncodeError en Windows cp1252."""
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


_LAST_OUTPUT_BYTES = 0


def _dump_json(payload: dict) -> str:
    if _COMPACT:
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _emit_json(payload: dict) -> int:
    global _LAST_OUTPUT_BYTES
    text = _dump_json(payload)
    _LAST_OUTPUT_BYTES = len(text.encode("utf-8"))
    print(text, file=_STDOUT)
    return 0


def _emit_error(exc: AppError) -> int:
    err_obj: dict[str, str] = {"code": exc.code, "message": str(exc)}
    suggestion = exc.suggestion or _DEFAULT_ERROR_SUGGESTIONS.get(exc.code)
    if suggestion:
        err_obj["sugerencia"] = suggestion
    payload = {
        "schema": "gtm/v1",
        "ok": False,
        "error": err_obj,
    }
    target_stream = _STDOUT if _ERRORS_TO_STDOUT else _STDERR
    print(_dump_json(payload), file=target_stream)
    return exc.exit_code


def _run_login(args: argparse.Namespace, deps: dict) -> int:
    import os as _os

    if "token_signer" in deps and deps["token_signer"] is None:
        _require_signer(deps)
    client_id = getattr(args, "client_id", None) or _os.environ.get("GHM_OAUTH_CLIENT_ID")
    if not client_id:
        raise UsageError(
            "CONFIG_ERROR",
            "Falta el client_id de la OAuth App. Pásalo con --client-id o define GHM_OAUTH_CLIENT_ID",
        )
    login_use_case = deps["login_use_case"]
    scope = getattr(args, "scope", None) or ""
    token = login_use_case.execute(client_id, scope=scope)
    # El token se expone al agente solo cuando se pide; aquí solo se notifica.
    _emit_json({
        "schema": "gtm/v1",
        "ok": True,
        "data": {
            "logged_in": True,
            "hint": "Sesión guardada de forma segura; ya puedes usar 'gtm whoami' sin pasar --token",
        },
    })
    return 0


def _run_logout(args: argparse.Namespace, deps: dict) -> int:
    del args
    session_store = deps.get("session_store")
    if session_store is not None:
        session_store.clear()
    return _emit_json({"schema": "gtm/v1", "ok": True, "data": {"logged_out": True}})


def _run_git_credential(args: argparse.Namespace, deps: dict) -> int:
    stdin = deps.get("stdin", sys.stdin)
    attrs: dict[str, str] = {}
    for line in stdin:
        stripped = line.rstrip("\r\n")
        if not stripped:
            break
        if "=" in stripped:
            key, value = stripped.split("=", 1)
            attrs[key] = value
    result = deps["git_credential_use_case"].execute(args.action, attrs)
    if result:
        for key, value in result.items():
            _STDOUT.write(f"{key}={value}\n")
        _STDOUT.write("\n")
        _STDOUT.flush()
    return EXIT_OK


def _parse_permissions(args: argparse.Namespace) -> dict[str, str]:
    permissions: dict[str, str] = {}
    for preset in ("read", "write", "pr"):
        if getattr(args, preset, False):
            permissions.update(resolve_permission_preset(preset))
    for item in getattr(args, "perm", []) or []:
        if "=" not in item:
            raise UsageError("INVALID_ARGUMENT", f"Permiso inválido '{item}'. Usa formato clave=valor")
        key, value = item.split("=", 1)
        permissions[key.strip()] = value.strip()
    return permissions


def _run_exec(args: argparse.Namespace, deps: dict) -> int:
    cmd = list(getattr(args, "cmd", []) or [])
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    token = os.environ.get("GTM_TOKEN")
    permissions = _parse_permissions(args)
    return deps["exec_use_case"].execute(
        cmd,
        token=token,
        confirm_destructive=bool(getattr(args, "confirm_destructive", False)),
        revoke_after=bool(getattr(args, "revoke_after", False)),
        allow_any_binary=bool(getattr(args, "allow_any_binary", False)),
        auto_app=bool(getattr(args, "auto_app", False)),
        permissions=permissions or None,
    )


def _run_bootstrap(args: argparse.Namespace, deps: dict) -> int:
    res = deps["bootstrap_use_case"].execute(
        check_only=bool(getattr(args, "check", False)),
        ecosystem=bool(getattr(args, "ecosystem", False)),
    )
    _emit_json(res)
    return 0 if res.get("ok") else EXIT_USAGE_OR_CONFIG


def _run_ship(args: argparse.Namespace, deps: dict) -> int:
    res = deps["ship_use_case"].execute(
        remote=getattr(args, "remote", "origin") or "origin",
        branch=getattr(args, "branch", None),
        repo_dir=getattr(args, "dir", None),
        check_only=bool(getattr(args, "check_only", False)),
        commit_message=getattr(args, "message", None),
        stage_all=bool(getattr(args, "stage_all", False)),
        add_paths=list(getattr(args, "add_paths", None) or []),
        excludes=list(getattr(args, "excludes", None) or []),
        skip_forbidden=bool(getattr(args, "skip_forbidden", False)),
    )
    if isinstance(res, dict):
        return _emit_json(res)
    return int(res)


def _run_start(args: argparse.Namespace, deps: dict) -> int:
    client_id = getattr(args, "client_id", None) or os.environ.get("GHM_OAUTH_CLIENT_ID")
    scope = getattr(args, "scope", None) or "repo workflow"
    return _emit_json(deps["start_use_case"].execute(client_id=client_id, scope=scope))


def _run_menu(args: argparse.Namespace, deps: dict) -> int:
    del args
    from github_token_manager.presentation.menu import run_menu

    return run_menu(deps)


def _run_inicio(args: argparse.Namespace, deps: dict) -> int:
    from github_token_manager.presentation.inicio import run_inicio

    return run_inicio(deps, no_browser=bool(getattr(args, "no_browser", False)))


def _run_tools_status(args: argparse.Namespace, deps: dict) -> int:
    del args
    return _emit_json(deps["tools_status_use_case"].execute())


def _run_tools_verify(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(deps["verify_integrity_use_case"].execute(args.file, args.sha256))


def _run_tools_install(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(
        deps["provision_tool_use_case"].execute(
            url=args.url,
            expected_sha256=args.sha256,
            target=args.target,
            filename=getattr(args, "filename", None),
        )
    )


def _run_bind(args: argparse.Namespace, deps: dict) -> int:
    target_dir = getattr(args, "dir", None) or os.getcwd()
    res = deps["binding_store"].bind(target_dir, args.profile_name)
    return _emit_json({"schema": "gtm/v1", "ok": True, "data": res})


def _run_unbind(args: argparse.Namespace, deps: dict) -> int:
    target_dir = getattr(args, "dir", None) or os.getcwd()
    removed = deps["binding_store"].unbind(target_dir)
    return _emit_json({"schema": "gtm/v1", "ok": True, "data": {"unbound": removed, "path": str(Path(target_dir).resolve())}})


def _run_bindings(args: argparse.Namespace, deps: dict) -> int:
    del args
    return _emit_json({"schema": "gtm/v1", "ok": True, "data": {"bindings": deps["binding_store"].list_bindings()}})


def _run_integrate_status(args: argparse.Namespace, deps: dict) -> int:
    del args
    return _emit_json(deps["agent_integration_use_case"].status())


def _run_integrate_install(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(deps["agent_integration_use_case"].install(args.target, custom_dir=getattr(args, "dir", None)))


def _run_integrate_uninstall(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(deps["agent_integration_use_case"].uninstall(args.target, custom_dir=getattr(args, "dir", None)))


def _run_git_status(args: argparse.Namespace, deps: dict) -> int:
    del args
    return _emit_json(deps["local_git_use_case"].status())


def _run_git_install(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(
        deps["local_git_use_case"].install(
            url=args.url,
            expected_sha256=args.sha256,
            filename=getattr(args, "filename", None),
        )
    )


def _run_git_configure(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(
        deps["local_git_use_case"].configure(
            name=args.name,
            email=args.email,
            scope=args.scope,
            repo_dir=getattr(args, "dir", None),
            signoff=True if getattr(args, "signoff", False) else None,
        )
    )


def _run_git_summary(args: argparse.Namespace, deps: dict) -> int:
    summary_fn = deps.get("git_summary_fn")
    if not callable(summary_fn):
        raise UsageError("CONFIG_ERROR", "Resumen Git no disponible en este entorno")
    data = summary_fn(getattr(args, "dir", None), getattr(args, "remote", "origin"))
    return _emit_json({"schema": "gtm/v1", "ok": True, "data": data})


def _run_git_contrib_check(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(deps["local_git_use_case"].contrib_check(repo_dir=getattr(args, "dir", None)))


def _run_platform(args: argparse.Namespace, deps: dict) -> int:
    del args
    use_case = deps["platform_use_case"]
    return _emit_json(use_case.execute())


def _run_version(args: argparse.Namespace, deps: dict) -> int:
    del args
    return _emit_json(deps["self_update_use_case"].version_status())


def _run_update(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(
        deps["self_update_use_case"].update(
            check_only=bool(getattr(args, "check", False)),
            pull=not bool(getattr(args, "no_pull", False)),
            update_path=not bool(getattr(args, "no_path", False)),
            update_integrations=not bool(getattr(args, "no_integrations", False)),
            install_missing=bool(getattr(args, "install_missing", False)),
            sync_ecosystem=bool(getattr(args, "sync_ecosystem", False)),
            tools_dir=getattr(args, "tools_dir", None),
            run_async=bool(getattr(args, "run_async", False)),
            reinstall=not bool(getattr(args, "no_reinstall", False)),
        )
    )


def _require_signer(deps: dict) -> None:
    """Falla con error de configuración si falta la dependencia de firma."""
    if deps.get("token_signer") is None:
        raise UsageError(
            "CONFIG_ERROR",
            "Falta la dependencia de firma (PyJWT/cryptography). Instálala con: pip install PyJWT cryptography",
        )


def _load_config(args: argparse.Namespace, deps: dict) -> dict:
    return deps["config_store"].load(getattr(args, "config", None))


def _run_app_verify(args: argparse.Namespace, deps: dict) -> int:
    _require_signer(deps)
    return _emit_json(deps["app_verify_use_case"].execute(_load_config(args, deps)))


def _run_app_installations(args: argparse.Namespace, deps: dict) -> int:
    _require_signer(deps)
    return _emit_json(deps["app_installations_use_case"].execute(_load_config(args, deps)))


def _run_app_token(args: argparse.Namespace, deps: dict) -> int:
    _require_signer(deps)
    cfg = _load_config(args, deps)
    permissions = _parse_permissions(args)
    return _emit_json(
        deps["app_token_use_case"].execute(
            installation_id=getattr(args, "installation_id", None),
            repositories=list(getattr(args, "repo", []) or []) or None,
            permissions=permissions or None,
            config=cfg,
            save_session=bool(getattr(args, "save_session", False)),
            force_refresh=bool(getattr(args, "force", False)),
        )
    )


def _run_app_revoke(args: argparse.Namespace, deps: dict) -> int:
    del args
    return _emit_json(deps["app_revoke_use_case"].execute())


def _run_doctor(args: argparse.Namespace, deps: dict) -> int:
    # El doctor captura sus propios fallos: nunca debe lanzar una traza.
    # Le pasamos la ruta de configuración; él se encarga de cargarla o de
    # cargar la de por defecto, y de reportar el fallo sin romper.
    payload = deps["doctor_use_case"].execute(
        config=None,
        check_network=bool(getattr(args, "network", False)),
        config_path=getattr(args, "config", None),
    )
    if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
        pillars = detect_ecosystem_pillars()
        payload["data"].setdefault("ecosystem", pillars)
        inst_fn = deps.get("installation_info_fn")
        if callable(inst_fn):
            try:
                payload["data"]["instalacion"] = inst_fn()
            except Exception:
                pass
        data_dir_val = deps.get("data_dir")
        if data_dir_val:
            data_path = Path(data_dir_val)
            payload["data"]["rutas"] = {
                "datos": str(data_path),
                "existe": data_path.exists(),
                "escribible": os.access(str(data_path if data_path.exists() else data_path.parent), os.W_OK),
            }
        auto_sync_fn = deps.get("auto_sync_integrations_fn")
        if callable(auto_sync_fn):
            try:
                sync_res = auto_sync_fn()
                if isinstance(sync_res, dict):
                    payload["data"]["integraciones"] = sync_res.get("integraciones", [])
                    payload["data"]["integraciones_actualizadas"] = sync_res.get("integraciones_actualizadas", [])
            except Exception:
                payload["data"].setdefault("integraciones", [])
                payload["data"].setdefault("integraciones_actualizadas", [])
    _emit_json(payload)
    return 0 if payload.get("ok") else EXIT_USAGE_OR_CONFIG


def _run_whoami(args: argparse.Namespace, deps: dict) -> int:
    token = getattr(args, "token", None) or os.environ.get("GTM_TOKEN")
    if not token and deps.get("session_store") is not None:
        token = deps["session_store"].load()
    if not token:
        app_uc = deps.get("app_token_use_case")
        if app_uc is not None and app_uc.is_app_configured():
            app_id = None
            cfg_store = deps.get("config_store")
            if cfg_store is not None:
                try:
                    app_id = cfg_store.load().get("app_id")
                except UsageError:
                    app_id = None
            app_inst_uc = deps.get("app_installations_use_case")
            if app_inst_uc is not None:
                inst_payload = app_inst_uc.execute()
                installations = (inst_payload.get("data") or {}).get("installations") or []
                logins = [
                    str(item.get("account"))
                    for item in installations
                    if isinstance(item, dict) and item.get("account")
                ]
                return _emit_json({
                    "schema": "gtm/v1",
                    "ok": True,
                    "data": {
                        "auth_mode": "github_app",
                        "type": "GitHubApp",
                        "login": logins[0] if len(logins) == 1 else None,
                        "app_id": app_id,
                        "installations": installations,
                        "hint": "Autenticado mediante GitHub App (sin token personal).",
                    },
                })
            return _emit_json({
                "schema": "gtm/v1",
                "ok": True,
                "data": {
                    "auth_mode": "github_app",
                    "type": "GitHubApp",
                    "configured": True,
                    "app_id": app_id,
                    "hint": (
                        "GitHub App configurada (sin token personal). "
                        "Usa 'gtm doctor --network' o 'gtm app installations' para verificar la conexión."
                    ),
                },
            })
        raise UsageError(
            "CONFIG_ERROR",
            "Falta el token personal. Usa --token, define GTM_TOKEN o ejecuta 'gtm login'",
        )
    return _emit_json(deps["whoami_use_case"].execute(token))


def _run_init(args: argparse.Namespace, deps: dict) -> int:
    target_dir = Path(getattr(args, "dir", None)) if getattr(args, "dir", None) else Path(deps["config_dir"])
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / "config.json"
    if target.exists() and not getattr(args, "force", False):
        raise UsageError("CONFIG_ERROR", f"Ya existe {target}. Usa --force para sobrescribirlo")
    app_id = getattr(args, "app_id", None) or "<APP_ID>"
    key_path = getattr(args, "key_path", None) or "<RUTA_A_LA_CLAVE.pem>"
    target.write_text(
        json.dumps({"app_id": app_id, "private_key_path": key_path}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return _emit_json({
        "schema": "gtm/v1",
        "ok": True,
        "data": {"config_path": str(target),
                 "next_step": "Edita el archivo con tu App ID y la ruta del .pem; después: gtm doctor --network"},
    })


def _run_backup_status(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(deps["backup_use_case"].status(repo_dir=getattr(args, "repo_dir", None)))


def _run_backup_stats(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(deps["backup_use_case"].stats(repo_dir=getattr(args, "repo_dir", None)))


def _run_backup_config(args: argparse.Namespace, deps: dict) -> int:
    short_arg = getattr(args, "short", None)
    long_arg = getattr(args, "long", None)
    return _emit_json(
        deps["backup_use_case"].configure(
            short_enabled=None if short_arg is None else (short_arg == "on"),
            long_enabled=None if long_arg is None else (long_arg == "on"),
            short_ttl_days=getattr(args, "short_ttl", None),
            long_ttl_days=getattr(args, "long_ttl", None),
            max_size_mb=getattr(args, "max_mb", None),
        )
    )


def _run_backup_snapshot(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(deps["backup_use_case"].snapshot(repo_dir=getattr(args, "repo_dir", None)))


def _run_backup_install_hooks(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(
        deps["backup_use_case"].install_hooks(
            repo_dir=getattr(args, "repo_dir", None),
            force=bool(getattr(args, "force", False)),
        )
    )


def _run_backup_uninstall_hooks(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(deps["backup_use_case"].uninstall_hooks(repo_dir=getattr(args, "repo_dir", None)))


def _run_cloud_init_key(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(deps["cloud_backup_use_case"].init_key(passphrase=getattr(args, "passphrase", None)))


def _run_cloud_set_credentials(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(
        deps["cloud_backup_use_case"].set_credentials(
            username=getattr(args, "username", None),
            password=getattr(args, "password", None),
            access_key=getattr(args, "access_key", None),
            secret_key=getattr(args, "secret_key", None),
        )
    )


def _run_cloud_configure(args: argparse.Namespace, deps: dict) -> int:
    auto_arg = getattr(args, "auto", None)
    return _emit_json(
        deps["cloud_backup_use_case"].configure(
            args.provider,
            args.target,
            endpoint=getattr(args, "endpoint", None),
            region=getattr(args, "region", None),
            auto_cloud=None if auto_arg is None else (auto_arg == "on"),
        )
    )


def _run_cloud_push(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(deps["cloud_backup_use_case"].push_snapshot(repo_dir=getattr(args, "repo_dir", None)))


def _run_cloud_list(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(deps["cloud_backup_use_case"].list_remote(prefix=getattr(args, "prefix", "")))


def _run_cloud_restore(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(deps["cloud_backup_use_case"].restore_remote(args.remote_key, args.target))


def _run_backup_list(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(
        deps["backup_use_case"].list_snapshots(
            repo_dir=getattr(args, "repo_dir", None),
            tier=getattr(args, "tier", None),
        )
    )


def _run_backup_inspect(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(
        deps["backup_use_case"].inspect_snapshot(
            args.snapshot,
            repo_dir=getattr(args, "repo_dir", None),
        )
    )


def _run_backup_diff(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(
        deps["backup_use_case"].diff_snapshot(
            args.snapshot,
            path=getattr(args, "path", None),
            repo_dir=getattr(args, "repo_dir", None),
        )
    )


def _run_backup_restore(args: argparse.Namespace, deps: dict) -> int:
    return _emit_json(
        deps["backup_use_case"].restore_snapshot(
            args.snapshot,
            target_dir=getattr(args, "target", None),
            path=getattr(args, "path", None),
            branch=getattr(args, "branch", None),
            push_to=getattr(args, "push_to", None),
            repo_dir=getattr(args, "repo_dir", None),
        )
    )


def _run_setup(args: argparse.Namespace, deps: dict) -> int:
    proj_root_arg = getattr(args, "project_root", None)
    no_install = bool(getattr(args, "no_install", False))
    no_integrations = bool(getattr(args, "no_integrations", False))
    lifecycle_fn = deps.get("lifecycle_setup_fn")
    if (proj_root_arg or no_install or no_integrations) and callable(lifecycle_fn):
        target_root = Path(proj_root_arg) if proj_root_arg else Path(deps.get("project_root", Path.cwd()))
        return _emit_json({
            "schema": "gtm/v1",
            "ok": True,
            "data": lifecycle_fn(
                target_root,
                install_package=not no_install,
                update_integrations=not no_integrations,
            ),
        })

    short_arg = getattr(args, "short", None)
    long_arg = getattr(args, "long", None)
    auto_rev_arg = getattr(args, "auto_revoke", None)
    return _emit_json(
        deps["setup_use_case"].execute(
            manifest=bool(getattr(args, "manifest", False)),
            app_name=getattr(args, "name", "gtm-proyecto"),
            app_id=getattr(args, "app_id", None),
            key_path=getattr(args, "key_path", None),
            short_enabled=None if short_arg is None else (short_arg == "on"),
            long_enabled=None if long_arg is None else (long_arg == "on"),
            add_device=bool(getattr(args, "add_device", False)),
            downloads_dir=getattr(args, "downloads_dir", None),
            app_slug=getattr(args, "slug", None),
            export_key_path=getattr(args, "export_key", None),
            import_key_path=getattr(args, "import_key", None),
            passphrase=getattr(args, "passphrase", None),
            auto_revoke=None if auto_rev_arg is None else (auto_rev_arg == "on"),
            security_level=getattr(args, "security_level", None),
            guide=bool(getattr(args, "guide", False)),
            vault_dir=getattr(args, "vault_dir", None),
            seal_existing=bool(getattr(args, "seal_existing", False)),
            delete_plaintext=bool(getattr(args, "delete_plaintext", False)),
        )
    )


def _run_uninstall(args: argparse.Namespace, deps: dict) -> int:
    uninst_fn = deps.get("uninstall_fn")
    if not callable(uninst_fn):
        raise UsageError("CONFIG_ERROR", "Desinstalacion no disponible en este entorno")
    res = uninst_fn(
        dry_run=bool(getattr(args, "dry_run", False)),
        purge=bool(getattr(args, "purge", False)),
        keep_package=bool(getattr(args, "keep_package", False)),
    )
    return _emit_json({"schema": "gtm/v1", "ok": True, "data": res})


def _run_stats(args: argparse.Namespace, deps: dict) -> int:
    store = deps.get("metrics_store")
    if store is None:
        raise UsageError("CONFIG_ERROR", "Almacen de metricas no disponible en este entorno")
    data = store.summary(limit_recent=int(getattr(args, "limit", 10)))
    return _emit_json({"schema": "gtm/v1", "ok": True, "data": data})


def _run_audit_verify(args: argparse.Namespace, deps: dict) -> int:
    del args
    return _emit_json({"schema": "gtm/v1", "ok": True, "data": deps["audit_log"].verify_chain()})


def _run_app_unlock(args: argparse.Namespace, deps: dict) -> int:
    cfg = deps["config_store"].load()
    res = deps["unlock_store"].unlock(cfg["private_key_path"], args.passphrase, ttl_seconds=args.ttl)
    return _emit_json({"schema": "gtm/v1", "ok": True, "data": res})


def _run_app_lock(args: argparse.Namespace, deps: dict) -> int:
    del args
    return _emit_json({"schema": "gtm/v1", "ok": True, "data": deps["unlock_store"].lock()})


def _run_broker_status(args: argparse.Namespace, deps: dict) -> int:
    del args
    return _emit_json({"schema": "gtm/v1", "ok": True, "data": deps["broker_status_fn"]()})


def _run_broker_start(args: argparse.Namespace, deps: dict) -> int:
    import time as _time

    srv = deps["broker_factory"](args.pem_path, port=args.port)
    info = srv.start_background()
    _emit_json({"schema": "gtm/v1", "ok": True, "data": info})
    try:
        while True:
            _time.sleep(1)
    except KeyboardInterrupt:
        srv.stop()
    return 0


def run(argv: list[str] | None = None, deps: dict | None = None) -> int:
    """Punto de entrada de la CLI.

    Parámetros:
        argv: argumentos de línea de comandos. Debe dejar sin consumir
            la subida de los subcomandos.
        deps: dependencias inyectadas (usados por la raíz de composición).
    """
    if deps is None:
        raise InternalError("Dependencias de la CLI no inyectadas")

    global _STDOUT, _STDERR, _COMPACT, _ERRORS_TO_STDOUT, _LAST_OUTPUT_BYTES
    _configure_utf8_streams()
    _STDOUT = deps.get("stdout", sys.stdout)
    _STDERR = deps.get("stderr", sys.stderr)
    _COMPACT = False
    _ERRORS_TO_STDOUT = False
    _LAST_OUTPUT_BYTES = 0

    argv = argv if argv is not None else sys.argv[1:]
    # Pre-detectar flags de formato antes de parse_args para que tambien
    # apliquen si argparse falla con codigo 2 (INVALID_ARGUMENT).
    env_pretty = os.environ.get("GTM_PRETTY", "").strip().lower() in ("1", "true", "yes", "on")
    want_pretty = "--pretty" in argv or env_pretty
    if "--compact" in argv:
        _COMPACT = True
    elif not want_pretty and hasattr(_STDOUT, "isatty"):
        try:
            _COMPACT = not bool(_STDOUT.isatty())
        except Exception:
            _COMPACT = False
    if "--errors-to-stdout" in argv:
        _ERRORS_TO_STDOUT = True
    parser = build_parser()

    try:
        args = parser.parse_args(argv)
    except _ParserError as exc:
        return _emit_error(
            UsageError(
                "INVALID_ARGUMENT",
                exc.message,
                suggestion=_invalid_argument_suggestion(argv, exc.message),
            )
        )
    except SystemExit as exc:
        # argparse finaliza con código 2 ante errores de argumentos y con
        # 0 ante petición de ayuda. Normalizamos el primero a EXIT_USAGE_OR_CONFIG.
        if exc.code == 2:
            return _emit_error(UsageError("INVALID_ARGUMENT", "Argumentos inválidos"))
        if exc.code == 0:
            return EXIT_OK
        return EXIT_INTERNAL

    if getattr(args, "pretty", False) or env_pretty:
        _COMPACT = False
    elif getattr(args, "compact", False):
        _COMPACT = True
    _ERRORS_TO_STDOUT = bool(getattr(args, "errors_to_stdout", False))

    # Autoactualización silenciosa de integraciones locales (sin red),
    # omitiendo `version`, `doctor` (ya la invoca y reporta) y `update`
    # (gestiona explícitamente --check y --no-integrations).
    cmd = getattr(args, "command", None)
    if cmd not in ("version", "doctor", "update", "uninstall", "stats"):
        auto_sync_fn = deps.get("auto_sync_integrations_fn")
        if callable(auto_sync_fn) and not os.environ.get("GTM_UPDATE_RESYNC_CHILD"):
            try:
                auto_sync_fn()
            except Exception:
                pass
        auto_upd_fn = deps.get("auto_update_if_due_fn")
        if callable(auto_upd_fn) and cmd not in ("setup",) and not os.environ.get("GTM_UPDATE_RESYNC_CHILD"):
            try:
                auto_upd_fn()
            except Exception:
                pass

    import time as _time

    _t0 = _time.monotonic()
    rc = 0
    try:
        rc = int(args.func(args, deps))
        return rc
    except AppError as exc:
        rc = _emit_error(exc)
        return rc
    except PermissionError:
        rc = _emit_error(
            InternalError(
                "Permiso denegado al acceder a rutas del usuario o del repositorio",
                suggestion=(
                    "Habitual dentro de un sandbox al leer ~/.config, ~/.gemini o AppData. "
                    "Reintenta fuera del sandbox o usa git local nativo si solo es lectura."
                ),
            )
        )
        return rc
    except Exception as exc:  # pragma: no cover
        # No exponer detalles internos ni secretos.
        rc = _emit_error(InternalError(f"Error interno: {type(exc).__name__}"))
        return rc
    finally:
        metrics_store = deps.get("metrics_store")
        if metrics_store is not None and cmd not in ("stats",):
            elapsed_ms = int((_time.monotonic() - _t0) * 1000)
            sub_cmd = getattr(args, "git_command", None) or getattr(args, "backup_command", None)
            metric_key = f"{cmd}.{sub_cmd}" if sub_cmd else str(cmd or "unknown")
            try:
                metrics_store.record(
                    command=metric_key,
                    ok=(rc == 0),
                    duration_ms=elapsed_ms,
                    output_bytes=_LAST_OUTPUT_BYTES,
                )
            except Exception:
                pass