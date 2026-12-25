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

_GIT_COMMANDS_FOR_HINT = frozenset({
    "add",
    "branch",
    "checkout",
    "clone",
    "commit",
    "diff",
    "fetch",
    "log",
    "merge",
    "pull",
    "push",
    "rebase",
    "reset",
    "restore",
    "show",
    "stash",
    "status",
    "switch",
    "tag",
})


class _ParserError(Exception):
    """Error interno de argparse sin volcar el bloque 'usage:' completo."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class _GtmArgumentParser(argparse.ArgumentParser):
    """ArgumentParser silencioso en errores para ahorrar tokens en stderr."""

    def error(self, message: str) -> None:
        raise _ParserError(message)


def _invalid_argument_suggestion(argv: list[str], message: str) -> str | None:
    """Devuelve una sugerencia accionable para errores comunes de subcomandos Git."""
    positionals = [tok for tok in argv if not tok.startswith("-")]
    if not positionals:
        return None
    first = positionals[0]
    if first in _GIT_COMMANDS_FOR_HINT and "invalid choice" in message:
        return f"Para ejecutar Git usa 'gtm exec -- git {first} ...' (o 'gtm ship --all -m \"...\"' para commit+push)."
    if first == "git" and len(positionals) >= 2 and positionals[1] == "status" and "unrecognized arguments" in message:
        return "'gtm git status' solo comprueba instalacion e identidad de Git; para estado del repo usa 'gtm status' ('gtm git summary') o 'gtm exec -- git status ...'."
    return None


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


def build_parser() -> argparse.ArgumentParser:
    """Construye el analizador de argumentos de la CLI."""
    parser = _GtmArgumentParser(prog=PROG, description="GitHub Token Manager")
    parser.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--compact", action="store_true", help="Salida JSON en 1 sola linea para ahorro de tokens")
    parser.add_argument("--pretty", action="store_true", help="Desactiva el modo compacto automatico en salidas no-TTY")
    parser.add_argument("--envelope", action="store_true", help="Mantiene el envelope gtm/v1 (activo por defecto)")
    parser.add_argument(
        "--errors-to-stdout",
        action="store_true",
        help="Envia errores JSON a stdout en lugar de stderr (paridad con gt y norma)",
    )
    parser.add_argument("--profile", help="Perfil de configuracion y sesion (o GTM_PROFILE)")
    parser.add_argument("--data-dir", help="Directorio personalizado de datos/respaldos/sesiones (o GTM_DATA_DIR)")
    parser.add_argument("--config-dir", help="Directorio personalizado de configuracion (o GTM_CONFIG_DIR)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_platform = sub.add_parser("platform", help="Diagnostico del sistema")
    p_platform.set_defaults(func=_run_platform)

    p_ver = sub.add_parser("version", help="Muestra la version en ejecucion y el estado de las extensiones")
    p_ver.set_defaults(func=_run_version)

    p_upd = sub.add_parser("update", help="Autoactualiza gtm, el PATH y las extensiones instaladas")
    p_upd.add_argument("--check", action="store_true", help="Solo comprueba si hay actualizaciones o extensiones desfasadas")
    p_upd.add_argument("--no-pull", action="store_true", help="Omite git pull y solo sincroniza PATH y extensiones")
    p_upd.add_argument("--no-reinstall", action="store_true", help="Omite la reinstalacion global del wheel en site-packages")
    p_upd.add_argument("--no-path", action="store_true", help="Omite el registro en PATH de usuario")
    p_upd.add_argument("--no-integrations", action="store_true", help="Omite la actualizacion de extensiones de agentes")
    p_upd.add_argument("--install-missing", action="store_true", help="Clona e instala pilares faltantes del ecosistema (gt, norma)")
    p_upd.add_argument("--sync-ecosystem", action="store_true", help="Actualiza pilares hermanos ya clonados en tools-dir")
    p_upd.add_argument("--tools-dir", help="Carpeta base de pilares del ecosistema (o GT_TOOLS_DIR)")
    p_upd.add_argument(
        "--async",
        dest="run_async",
        action="store_true",
        help="Delega la actualización a gt (POST /api/job) en modo no bloqueante si está disponible",
    )
    p_upd.set_defaults(func=_run_update)

    p_app = sub.add_parser("app", help="Operaciones de la GitHub App")
    app_sub = p_app.add_subparsers(dest="app_command", required=True)

    p_verify = app_sub.add_parser("verify", help="Verifica las credenciales de la app")
    p_verify.add_argument("--config", help="Ruta alternativa del archivo de configuración")
    p_verify.set_defaults(func=_run_app_verify)

    p_inst = app_sub.add_parser("installations", help="Lista las instalaciones accesibles")
    p_inst.add_argument("--config", help="Ruta alternativa del archivo de configuración")
    p_inst.set_defaults(func=_run_app_installations)

    p_tok = app_sub.add_parser("token", help="Solicita un token temporal de instalacion acotado")
    p_tok.add_argument("--installation-id", type=int, default=None, help="ID de instalacion de la GitHub App (opcional si se deduce del repo)")
    p_tok.add_argument("--repo", action="append", default=[], help="Repositorio permitido (opcional si se deduce de origin; repetible)")
    p_tok.add_argument("--perm", action="append", default=[], help="Permiso clave=valor (p. ej. contents=write)")
    p_tok.add_argument("--read", action="store_true", help="Preset de permiso de solo lectura (contents=read)")
    p_tok.add_argument("--write", action="store_true", help="Preset de permiso de escritura (contents=write)")
    p_tok.add_argument("--pr", action="store_true", help="Preset de permiso para PRs (contents=write, pull_requests=write)")
    p_tok.add_argument("--config", help="Ruta alternativa del archivo de configuración")
    p_tok.add_argument("--save-session", action="store_true", help="Guarda el token temporal en SessionStore")
    p_tok.add_argument("--force", action="store_true", help="Ignora la cache y solicita un token nuevo")
    p_tok.set_defaults(func=_run_app_token)

    p_rev = app_sub.add_parser("revoke", help="Revoca el token temporal de instalacion en cache")
    p_rev.set_defaults(func=_run_app_revoke)

    p_unlock = app_sub.add_parser("unlock", help="Desbloquea temporalmente la clave Nivel 2 (.pem.l2) para esta jornada")
    p_unlock.add_argument("--passphrase", required=True, help="Frase o PIN de Nivel 2")
    p_unlock.add_argument("--ttl", type=int, default=7200, help="Duracion de jornada en segundos (por defecto 7200 = 2 h)")
    p_unlock.set_defaults(func=_run_app_unlock)

    p_lock = app_sub.add_parser("lock", help="Cierra la jornada de Nivel 2 bloqueando el acceso al .pem.l2")
    p_lock.set_defaults(func=_run_app_lock)

    p_doctor = sub.add_parser("doctor", help="Diagnostica configuracion, clave y acceso a GitHub")
    p_doctor.add_argument("--config", help="Ruta alternativa del archivo de configuración")
    p_doctor.add_argument("--network", action="store_true", help="Probar tambien contra la API real de GitHub")
    p_doctor.set_defaults(func=_run_doctor)

    p_who = sub.add_parser("whoami", help="Comprueba con GitHub real usando un token personal")
    p_who.add_argument("--token", help="Token personal (o define GTM_TOKEN). Nunca se muestra")
    p_who.set_defaults(func=_run_whoami)

    p_init = sub.add_parser("init", help="Crea un config.json de plantilla")
    p_init.add_argument("--app-id", help="App ID de la GitHub App")
    p_init.add_argument("--key-path", help="Ruta del archivo .pem de la clave privada")
    p_init.add_argument("--dir", help="Directorio destino (por defecto el de configuracion)")
    p_init.add_argument("--force", action="store_true", help="Sobrescribir si ya existe")
    p_init.set_defaults(func=_run_init)

    p_login = sub.add_parser("login", help="Inicia sesion en GitHub con el navegador (device flow)")
    p_login.add_argument("--client-id", help="Client ID de la OAuth App (o GHM_OAUTH_CLIENT_ID)")
    p_login.add_argument("--scope", help="Scopes solicitados (por defecto: minimos)")
    p_login.set_defaults(func=_run_login)

    p_logout = sub.add_parser("logout", help="Cierra la sesion guardada eliminando el token local")
    p_logout.set_defaults(func=_run_logout)

    p_git_cred = sub.add_parser("git-credential", help="Conector credential helper para git")
    p_git_cred.add_argument("action", choices=["get", "store", "erase"], help="Operacion solicitada por git")
    p_git_cred.set_defaults(func=_run_git_credential)

    p_exec = sub.add_parser("exec", help="Ejecuta un comando con la sesion de GitHub inyectada")
    p_exec.add_argument(
        "--confirm-destructive",
        action="store_true",
        help="Confirma explicitamente comandos criticos de cuenta (ej. gh repo delete)",
    )
    p_exec.add_argument(
        "--revoke-after",
        action="store_true",
        help="Revoca el token F2 inmediatamente al finalizar el comando",
    )
    p_exec.add_argument(
        "--allow-any-binary",
        action="store_true",
        help="Permite ejecutar binarios distintos de git/gh bajo confirmacion humana",
    )
    p_exec.add_argument(
        "--auto-app",
        action="store_true",
        help="Fuerza un token efimero de GitHub App en memoria y lo revoca al terminar",
    )
    p_exec.add_argument("--read", action="store_true", help="Preset de permiso de solo lectura para auto-app")
    p_exec.add_argument("--write", action="store_true", help="Preset de permiso de escritura para auto-app")
    p_exec.add_argument("--pr", action="store_true", help="Preset de permiso para PRs en auto-app")
    p_exec.add_argument("--perm", action="append", default=[], help="Permiso clave=valor para auto-app")
    p_exec.add_argument("cmd", nargs=argparse.REMAINDER, help="Comando a ejecutar (p. ej. -- git push origin main)")
    p_exec.set_defaults(func=_run_exec)

    p_ship = sub.add_parser("ship", help="Valida seguridad, replica local, opcionalmente commit (DCO) y push en 1 paso")
    p_ship.add_argument("remote", nargs="?", default="origin", help="Remoto destino (por defecto: origin)")
    p_ship.add_argument("branch", nargs="?", default=None, help="Rama destino (por defecto: rama actual)")
    p_ship.add_argument("--dir", help="Directorio del repositorio (por defecto: actual)")
    p_ship.add_argument("-m", "--message", help="Mensaje de commit (detecta DCO/CLA y hace backup dual antes)")
    p_ship.add_argument("--all", dest="stage_all", action="store_true", help="Ejecuta git add -A antes del commit")
    p_ship.add_argument("--check-only", action="store_true", help="Solo valida git status sin hacer push")
    p_ship.set_defaults(func=_run_ship)

    p_boot = sub.add_parser("bootstrap", help="Comprueba e instala autonomamente PyJWT[crypto] y Git")
    p_boot.add_argument("--check", action="store_true", help="Solo comprueba estado sin instalar")
    p_boot.add_argument("--ecosystem", action="store_true", help="Opcional: incluye gt y norma en la comprobacion/instalacion manual")
    p_boot.set_defaults(func=_run_bootstrap)

    p_start = sub.add_parser("start", help="Prepara y verifica la sesion completa en GitHub")
    p_start.add_argument("--client-id", help="Client ID de la OAuth App (o GHM_OAUTH_CLIENT_ID)")
    p_start.add_argument("--scope", default="repo workflow", help="Scopes solicitados (por defecto: repo workflow)")
    p_start.set_defaults(func=_run_start)

    p_menu = sub.add_parser("menu", help="Abre el menu interactivo con todas las funciones")
    p_menu.set_defaults(func=_run_menu)

    p_inicio = sub.add_parser("inicio", help="Abre la guia web local y la consola informativa paso a paso")
    p_inicio.add_argument("--no-browser", action="store_true", help="No abrir automaticamente el navegador")
    p_inicio.set_defaults(func=_run_inicio)

    p_tools = sub.add_parser("tools", help="Comprueba herramientas externas e integridad SHA-256")
    tools_sub = p_tools.add_subparsers(dest="tools_command", required=True)

    p_tools_status = tools_sub.add_parser("status", help="Lista disponibilidad de git, gh, python y runtime")
    p_tools_status.set_defaults(func=_run_tools_status)

    p_tools_verify = tools_sub.add_parser("verify", help="Verifica el resumen SHA-256 de un archivo")
    p_tools_verify.add_argument("--file", required=True, help="Ruta del archivo a verificar")
    p_tools_verify.add_argument("--sha256", required=True, help="Resumen SHA-256 esperado (64 hex)")
    p_tools_verify.set_defaults(func=_run_tools_verify)

    p_tools_install = tools_sub.add_parser("install", help="Descarga, verifica por SHA-256 e instala un artefacto")
    p_tools_install.add_argument("--url", required=True, help="URL HTTPS de descarga")
    p_tools_install.add_argument("--sha256", required=True, help="Resumen SHA-256 esperado (64 hex)")
    p_tools_install.add_argument("--target", choices=["binarios", "runtime"], default="binarios", help="Destino local")
    p_tools_install.add_argument("--filename", help="Nombre de archivo alternativo")
    p_tools_install.set_defaults(func=_run_tools_install)

    p_bind = sub.add_parser("bind", help="Asocia una carpeta de proyecto a un perfil de gtm")
    p_bind.add_argument("profile_name", help="Nombre del perfil (p. ej. trabajo)")
    p_bind.add_argument("--dir", help="Carpeta del proyecto (por defecto la actual)")
    p_bind.set_defaults(func=_run_bind)

    p_unbind = sub.add_parser("unbind", help="Elimina la asociacion de perfil de una carpeta")
    p_unbind.add_argument("--dir", help="Carpeta del proyecto (por defecto la actual)")
    p_unbind.set_defaults(func=_run_unbind)

    p_bindings = sub.add_parser("bindings", help="Lista las asociaciones carpeta -> perfil")
    p_bindings.set_defaults(func=_run_bindings)

    p_int = sub.add_parser("integrate", help="Detecta e instala el plugin/skill en agentes de IA")
    int_sub = p_int.add_subparsers(dest="integrate_command", required=True)

    p_int_status = int_sub.add_parser("status", help="Muestra agentes detectados y estado del conector")
    p_int_status.set_defaults(func=_run_integrate_status)

    p_int_install = int_sub.add_parser("install", help="Instala el conector en un agente o en todos los detectados")
    p_int_install.add_argument("target", help="Agente (antigravity, claude-code, codex, cursor, opencode, deepseek-harness, all)")
    p_int_install.add_argument("--dir", help="Ruta destino alternativa")
    p_int_install.set_defaults(func=_run_integrate_install)

    p_int_uninstall = int_sub.add_parser("uninstall", help="Desinstala el conector de un agente o de todos")
    p_int_uninstall.add_argument("target", help="Agente o 'all'")
    p_int_uninstall.add_argument("--dir", help="Ruta destino alternativa")
    p_int_uninstall.set_defaults(func=_run_integrate_uninstall)

    p_git = sub.add_parser("git", help="Comprobacion, instalacion opcional y configuracion de Git local")
    git_sub = p_git.add_subparsers(dest="git_command", required=True)

    p_git_status = git_sub.add_parser("status", help="Comprueba instalacion, version e identidad de Git (no estado del repo)")
    p_git_status.set_defaults(func=_run_git_status)

    p_git_install = git_sub.add_parser("install", help="Descarga e instala Git portable verificado por SHA-256")
    p_git_install.add_argument("--url", required=True, help="URL HTTPS del paquete de Git")
    p_git_install.add_argument("--sha256", required=True, help="Resumen SHA-256 esperado (64 hex)")
    p_git_install.add_argument("--filename", help="Nombre de archivo alternativo")
    p_git_install.set_defaults(func=_run_git_install)

    p_git_cfg = git_sub.add_parser("configure", help="Configura user.name y user.email de Git")
    p_git_cfg.add_argument("--name", required=True, help="Nombre de autor para commits")
    p_git_cfg.add_argument("--email", required=True, help="Correo de autor para commits")
    p_git_cfg.add_argument("--scope", choices=["local", "global"], default="local", help="Ambito de configuracion")
    p_git_cfg.add_argument("--dir", help="Carpeta de repositorio (si scope=local)")
    p_git_cfg.add_argument("--signoff", action="store_true", help="Activa format.signoff=true (DCO)")
    p_git_cfg.set_defaults(func=_run_git_configure)

    p_git_contrib = git_sub.add_parser("contrib-check", help="Detecta requisitos de DCO o CLA en un repositorio")
    p_git_contrib.add_argument("--dir", help="Carpeta del repositorio (por defecto la actual)")
    p_git_contrib.set_defaults(func=_run_git_contrib_check)

    p_git_sum = git_sub.add_parser("summary", help="Resumen compacto del repo en 1 llamada (ahorro de tokens)")
    p_git_sum.add_argument("--dir", help="Carpeta del repositorio (por defecto la actual)")
    p_git_sum.add_argument("--remote", default="origin", help="Nombre del remoto (por defecto origin)")
    p_git_sum.set_defaults(func=_run_git_summary)

    p_status = sub.add_parser("status", help="Resumen compacto del repo (alias de 'gtm git summary')")
    p_status.add_argument("--dir", help="Carpeta del repositorio (por defecto la actual)")
    p_status.add_argument("--remote", default="origin", help="Nombre del remoto (por defecto origin)")
    p_status.set_defaults(func=_run_git_summary)

    p_backup = sub.add_parser("backup", help="Copias locales append-only, estadisticas y recuperacion (ADR-0007)")
    bkp_sub = p_backup.add_subparsers(dest="backup_command", required=True)

    p_bkp_status = bkp_sub.add_parser("status", help="Estado y avisos activos de las copias de seguridad")
    p_bkp_status.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_bkp_status.set_defaults(func=_run_backup_status)

    p_bkp_stats = bkp_sub.add_parser("stats", help="Estadisticas de instantaneas y espacio para agentes IA")
    p_bkp_stats.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_bkp_stats.set_defaults(func=_run_backup_stats)

    p_bkp_cfg = bkp_sub.add_parser("config", help="Activa/desactiva copias corta y larga o ajusta caducidad")
    p_bkp_cfg.add_argument("--short", choices=["on", "off"], help="Activar o desactivar copia corta")
    p_bkp_cfg.add_argument("--long", choices=["on", "off"], help="Activar o desactivar copia larga")
    p_bkp_cfg.add_argument("--short-ttl", type=int, help="Dias de retencion de copia corta")
    p_bkp_cfg.add_argument("--long-ttl", type=int, help="Dias de retencion de copia larga")
    p_bkp_cfg.add_argument("--max-mb", type=int, help="Cuota maxima recomendada en MB")
    p_bkp_cfg.set_defaults(func=_run_backup_config)

    p_bkp_snap = bkp_sub.add_parser("snapshot", help="Crea una instantanea manual inmediata")
    p_bkp_snap.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_bkp_snap.set_defaults(func=_run_backup_snapshot)

    p_bkp_ihooks = bkp_sub.add_parser("install-hooks", help="Instala hook pre-push local para respaldo automatico")
    p_bkp_ihooks.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_bkp_ihooks.add_argument("--force", action="store_true", help="Reemplazar hook pre-push existente")
    p_bkp_ihooks.set_defaults(func=_run_backup_install_hooks)

    p_bkp_uhooks = bkp_sub.add_parser("uninstall-hooks", help="Elimina el hook pre-push gestionado por GTM")
    p_bkp_uhooks.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_bkp_uhooks.set_defaults(func=_run_backup_uninstall_hooks)

    p_bkp_list = bkp_sub.add_parser("list", help="Lista las instantaneas disponibles")
    p_bkp_list.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_bkp_list.add_argument("--tier", choices=["short", "long"], help="Filtrar por tipo de copia")
    p_bkp_list.set_defaults(func=_run_backup_list)

    p_bkp_inspect = bkp_sub.add_parser("inspect", help="Inspecciona una instantanea concreta")
    p_bkp_inspect.add_argument("--snapshot", required=True, help="ID de la instantanea")
    p_bkp_inspect.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_bkp_inspect.set_defaults(func=_run_backup_inspect)

    p_bkp_diff = bkp_sub.add_parser("diff", help="Compara una instantanea contra el estado actual")
    p_bkp_diff.add_argument("--snapshot", required=True, help="ID de la instantanea")
    p_bkp_diff.add_argument("--path", help="Filtrar por fichero o carpeta")
    p_bkp_diff.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_bkp_diff.set_defaults(func=_run_backup_diff)

    p_bkp_restore = bkp_sub.add_parser("restore", help="Recupera ficheros, ramas o repositorio desde una instantanea")
    p_bkp_restore.add_argument("--snapshot", required=True, help="ID de la instantanea")
    p_bkp_restore.add_argument("--path", help="Recuperacion parcial de un fichero o carpeta")
    p_bkp_restore.add_argument("--target", help="Directorio destino para restaurar")
    p_bkp_restore.add_argument("--branch", help="Rama concreta a restaurar")
    p_bkp_restore.add_argument("--push-to", help="Remoto destino para restaurar ramas o repositorio completo")
    p_bkp_restore.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_bkp_restore.set_defaults(func=_run_backup_restore)

    p_bkp_cloud = bkp_sub.add_parser("cloud", help="Respaldo remoto cifrado E2EE en la nube (ADR-0008)")
    cloud_sub = p_bkp_cloud.add_subparsers(dest="cloud_command", required=True)

    p_c_key = cloud_sub.add_parser("init-key", help="Genera o guarda la clave maestra de cifrado del perfil")
    p_c_key.add_argument("--passphrase", help="Frase de cifrado opcional (minimo 16 caracteres)")
    p_c_key.set_defaults(func=_run_cloud_init_key)

    p_c_creds = cloud_sub.add_parser("set-credentials", help="Guarda credenciales cifradas para Nextcloud, R2 o S3")
    p_c_creds.add_argument("--username", help="Usuario WebDAV (Nextcloud)")
    p_c_creds.add_argument("--password", help="App-password WebDAV (Nextcloud)")
    p_c_creds.add_argument("--access-key", help="Access Key ID (Cloudflare R2 / AWS S3)")
    p_c_creds.add_argument("--secret-key", help="Secret Access Key (Cloudflare R2 / AWS S3)")
    p_c_creds.set_defaults(func=_run_cloud_set_credentials)

    p_c_cfg = cloud_sub.add_parser("configure", help="Configura proveedor y destino remoto en nube")
    p_c_cfg.add_argument("--provider", required=True, choices=["folder", "gdrive", "onedrive", "s3", "r2", "nextcloud", "rclone"])
    p_c_cfg.add_argument("--target", required=True, help="Carpeta, URL WebDAV Nextcloud o bucket R2/S3")
    p_c_cfg.add_argument("--endpoint", help="Endpoint HTTPS para Cloudflare R2 o S3 compatible")
    p_c_cfg.add_argument("--region", help="Region S3 (por defecto 'auto' para R2)")
    p_c_cfg.add_argument("--auto", choices=["on", "off"], help="Subir automaticamente a la nube ante comandos destructivos")
    p_c_cfg.set_defaults(func=_run_cloud_configure)

    p_c_push = cloud_sub.add_parser("push", help="Empaqueta, cifra (AES-256-GCM) y sube instantanea a la nube")
    p_c_push.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_c_push.set_defaults(func=_run_cloud_push)

    p_c_list = cloud_sub.add_parser("list", help="Lista paquetes cifrados disponibles en la nube")
    p_c_list.add_argument("--prefix", default="", help="Prefijo opcional")
    p_c_list.set_defaults(func=_run_cloud_list)

    p_c_res = cloud_sub.add_parser("restore", help="Descarga, descifra y restaura un paquete desde la nube")
    p_c_res.add_argument("--remote-key", required=True, help="Clave remota del paquete .gtmenc")
    p_c_res.add_argument("--target", required=True, help="Directorio destino limpio donde restaurar")
    p_c_res.set_defaults(func=_run_cloud_restore)

    p_setup = sub.add_parser("setup", help="Asistente guiado de primera configuracion (GitHub App y copias)")
    p_setup.add_argument("--guide", action="store_true", help="Muestra comparativa de niveles de seguridad (bondades y defectos)")
    p_setup.add_argument("--manifest", action="store_true", help="Crea la GitHub App con 1 clic en el navegador")
    p_setup.add_argument("--add-device", action="store_true", help="Añade este ordenador abriendo GitHub y sellando el .pem de Descargas")
    p_setup.add_argument("--downloads-dir", help="Carpeta de Descargas alternativa para --add-device")
    p_setup.add_argument("--slug", help="Slug de la GitHub App existente para --add-device")
    p_setup.add_argument("--export-key", help="Exporta la clave privada cifrada (.gtmenc) para otro equipo")
    p_setup.add_argument("--import-key", help="Importa una clave privada cifrada (.gtmenc) en este equipo")
    p_setup.add_argument("--passphrase", help="Frase para exportar/importar clave cifrada (min. 12 caracteres)")
    p_setup.add_argument("--auto-revoke", choices=["on", "off"], help="Revocar automaticamente token F2 tras cada exec")
    p_setup.add_argument("--security-level", type=int, choices=[1, 2, 3], help="Nivel de custodia elegido (1, 2 o 3)")
    p_setup.add_argument("--vault-dir", help="Ruta personalizada donde sellar y guardar el .pem.dat")
    p_setup.add_argument("--seal-existing", action="store_true", help="Cifra en cualquier momento el .pem actual de config.json")
    p_setup.add_argument("--delete-plaintext", action="store_true", help="Elimina el .pem en claro original tras sellarlo")
    p_setup.add_argument("--name", default="gtm-proyecto", help="Nombre de la GitHub App a crear")
    p_setup.add_argument("--app-id", help="App ID si ya creaste la GitHub App")
    p_setup.add_argument("--key-path", help="Ruta al archivo .pem si ya creaste la GitHub App")
    p_setup.add_argument("--short", choices=["on", "off"], help="Activar o desactivar copia corta")
    p_setup.add_argument("--long", choices=["on", "off"], help="Activar o desactivar copia larga")
    p_setup.add_argument("--project-root", help="Ruta del repositorio origen de GTM para guardar en config.json")
    p_setup.add_argument("--no-install", action="store_true", help="Omite la instalacion global del wheel no-editable")
    p_setup.add_argument("--no-integrations", action="store_true", help="Omite la sincronizacion de complementos en agentes")
    p_setup.set_defaults(func=_run_setup)

    p_uninst = sub.add_parser("uninstall", help="Elimina integraciones, puntero config.json y paquete global")
    p_uninst.add_argument("--dry-run", action="store_true", help="Simula la desinstalacion sin borrar archivos ni ejecutar pip")
    p_uninst.add_argument("--purge", action="store_true", help="Elimina tambien la carpeta de datos/backups/estadisticas")
    p_uninst.add_argument("--keep-package", action="store_true", help="Conserva el paquete pip instalado globalmente")
    p_uninst.set_defaults(func=_run_uninstall)

    p_stats = sub.add_parser("stats", help="Resumen de metricas locales de beneficio y coste de GTM")
    p_stats.add_argument("--limit", type=int, default=10, help="Numero de eventos recientes a incluir")
    p_stats.set_defaults(func=_run_stats)

    p_audit = sub.add_parser("audit", help="Verifica integridad del registro de auditoria encadenado")
    audit_sub = p_audit.add_subparsers(dest="audit_command", required=True)
    p_audit_ver = audit_sub.add_parser("verify", help="Comprueba la cadena SHA-256 de audit.jsonl")
    p_audit_ver.set_defaults(func=_run_audit_verify)

    p_broker = sub.add_parser("broker", help="Servicio aislado Nivel 3 (gtm-broker) para custodia del .pem")
    brk_sub = p_broker.add_subparsers(dest="broker_command", required=True)
    p_brk_start = brk_sub.add_parser("start", help="Inicia el servidor gtm-broker en primer plano")
    p_brk_start.add_argument("--pem-path", required=True, help="Ruta privada del .pem o .pem.dat custodiado por el broker")
    p_brk_start.add_argument("--port", type=int, default=0, help="Puerto loopback opcional")
    p_brk_start.set_defaults(func=_run_broker_start)

    p_brk_status = brk_sub.add_parser("status", help="Comprueba si gtm-broker esta activo")
    p_brk_status.set_defaults(func=_run_broker_status)

    return parser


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