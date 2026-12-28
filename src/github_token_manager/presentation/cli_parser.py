# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Definicion de argumentos y parser compacto de la CLI (ADR-0003)."""

from __future__ import annotations

import argparse

from github_token_manager import __version__

PROG = "gtm"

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


def build_parser() -> argparse.ArgumentParser:
    from github_token_manager.presentation import cli as _h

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
    p_platform.set_defaults(func=_h._run_platform)

    p_ver = sub.add_parser("version", help="Muestra la version en ejecucion y el estado de las extensiones")
    p_ver.set_defaults(func=_h._run_version)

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
    p_upd.set_defaults(func=_h._run_update)

    p_app = sub.add_parser("app", help="Operaciones de la GitHub App")
    app_sub = p_app.add_subparsers(dest="app_command", required=True)

    p_verify = app_sub.add_parser("verify", help="Verifica las credenciales de la app")
    p_verify.add_argument("--config", help="Ruta alternativa del archivo de configuración")
    p_verify.set_defaults(func=_h._run_app_verify)

    p_inst = app_sub.add_parser("installations", help="Lista las instalaciones accesibles")
    p_inst.add_argument("--config", help="Ruta alternativa del archivo de configuración")
    p_inst.set_defaults(func=_h._run_app_installations)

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
    p_tok.set_defaults(func=_h._run_app_token)

    p_rev = app_sub.add_parser("revoke", help="Revoca el token temporal de instalacion en cache")
    p_rev.set_defaults(func=_h._run_app_revoke)

    p_unlock = app_sub.add_parser("unlock", help="Desbloquea temporalmente la clave Nivel 2 (.pem.l2) para esta jornada")
    p_unlock.add_argument("--passphrase", required=True, help="Frase o PIN de Nivel 2")
    p_unlock.add_argument("--ttl", type=int, default=7200, help="Duracion de jornada en segundos (por defecto 7200 = 2 h)")
    p_unlock.set_defaults(func=_h._run_app_unlock)

    p_lock = app_sub.add_parser("lock", help="Cierra la jornada de Nivel 2 bloqueando el acceso al .pem.l2")
    p_lock.set_defaults(func=_h._run_app_lock)

    p_doctor = sub.add_parser("doctor", help="Diagnostica configuracion, clave y acceso a GitHub")
    p_doctor.add_argument("--config", help="Ruta alternativa del archivo de configuración")
    p_doctor.add_argument("--network", action="store_true", help="Probar tambien contra la API real de GitHub")
    p_doctor.set_defaults(func=_h._run_doctor)

    p_who = sub.add_parser("whoami", help="Comprueba la identidad activa en GitHub (token personal o GitHub App)")
    p_who.add_argument("--token", help="Token personal (o define GTM_TOKEN). Nunca se muestra")
    p_who.set_defaults(func=_h._run_whoami)

    p_init = sub.add_parser("init", help="Crea un config.json de plantilla")
    p_init.add_argument("--app-id", help="App ID de la GitHub App")
    p_init.add_argument("--key-path", help="Ruta del archivo .pem de la clave privada")
    p_init.add_argument("--dir", help="Directorio destino (por defecto el de configuracion)")
    p_init.add_argument("--force", action="store_true", help="Sobrescribir si ya existe")
    p_init.set_defaults(func=_h._run_init)

    p_login = sub.add_parser("login", help="Inicia sesion en GitHub con el navegador (device flow)")
    p_login.add_argument("--client-id", help="Client ID de la OAuth App (o GHM_OAUTH_CLIENT_ID)")
    p_login.add_argument("--scope", help="Scopes solicitados (por defecto: minimos)")
    p_login.set_defaults(func=_h._run_login)

    p_logout = sub.add_parser("logout", help="Cierra la sesion guardada eliminando el token local")
    p_logout.set_defaults(func=_h._run_logout)

    p_git_cred = sub.add_parser("git-credential", help="Conector credential helper para git")
    p_git_cred.add_argument("action", choices=["get", "store", "erase"], help="Operacion solicitada por git")
    p_git_cred.set_defaults(func=_h._run_git_credential)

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
    p_exec.set_defaults(func=_h._run_exec)

    p_ship = sub.add_parser("ship", help="Valida seguridad, replica local, opcionalmente commit (DCO) y push en 1 paso")
    p_ship.add_argument("remote", nargs="?", default="origin", help="Remoto destino (por defecto: origin)")
    p_ship.add_argument("branch", nargs="?", default=None, help="Rama destino (por defecto: rama actual)")
    p_ship.add_argument("--dir", help="Directorio del repositorio (por defecto: actual)")
    p_ship.add_argument("-m", "--message", help="Mensaje de commit (detecta DCO/CLA y hace backup dual antes)")
    p_ship.add_argument("--all", dest="stage_all", action="store_true", help="Ejecuta git add de los cambios seguros antes del commit")
    p_ship.add_argument("--add", "--file", dest="add_paths", action="append", default=[], help="Ruta o patron a incluir en staging (repetible)")
    p_ship.add_argument("-x", "--exclude", dest="excludes", action="append", default=[], help="Ruta o patron a excluir del staging (repetible)")
    p_ship.add_argument("--skip-forbidden", dest="skip_forbidden", action="store_true", help="Con --all, omite archivos locales/sensibles en lugar de bloquear")
    p_ship.add_argument("--check-only", action="store_true", help="Solo valida git status sin hacer push")
    p_ship.set_defaults(func=_h._run_ship)

    p_boot = sub.add_parser("bootstrap", help="Comprueba e instala autonomamente PyJWT[crypto] y Git")
    p_boot.add_argument("--check", action="store_true", help="Solo comprueba estado sin instalar")
    p_boot.add_argument("--ecosystem", action="store_true", help="Opcional: incluye gt y norma en la comprobacion/instalacion manual")
    p_boot.set_defaults(func=_h._run_bootstrap)

    p_start = sub.add_parser("start", help="Prepara y verifica la sesion completa en GitHub")
    p_start.add_argument("--client-id", help="Client ID de la OAuth App (o GHM_OAUTH_CLIENT_ID)")
    p_start.add_argument("--scope", default="repo workflow", help="Scopes solicitados (por defecto: repo workflow)")
    p_start.set_defaults(func=_h._run_start)

    p_menu = sub.add_parser("menu", help="Abre el menu interactivo con todas las funciones")
    p_menu.set_defaults(func=_h._run_menu)

    p_inicio = sub.add_parser("inicio", help="Abre la guia web local y la consola informativa paso a paso")
    p_inicio.add_argument("--no-browser", action="store_true", help="No abrir automaticamente el navegador")
    p_inicio.set_defaults(func=_h._run_inicio)

    p_tools = sub.add_parser("tools", help="Comprueba herramientas externas e integridad SHA-256")
    tools_sub = p_tools.add_subparsers(dest="tools_command", required=True)

    p_tools_status = tools_sub.add_parser("status", help="Lista disponibilidad de git, gh, python y runtime")
    p_tools_status.set_defaults(func=_h._run_tools_status)

    p_tools_verify = tools_sub.add_parser("verify", help="Verifica el resumen SHA-256 de un archivo")
    p_tools_verify.add_argument("--file", required=True, help="Ruta del archivo a verificar")
    p_tools_verify.add_argument("--sha256", required=True, help="Resumen SHA-256 esperado (64 hex)")
    p_tools_verify.set_defaults(func=_h._run_tools_verify)

    p_tools_install = tools_sub.add_parser("install", help="Descarga, verifica por SHA-256 e instala un artefacto")
    p_tools_install.add_argument("--url", required=True, help="URL HTTPS de descarga")
    p_tools_install.add_argument("--sha256", required=True, help="Resumen SHA-256 esperado (64 hex)")
    p_tools_install.add_argument("--target", choices=["binarios", "runtime"], default="binarios", help="Destino local")
    p_tools_install.add_argument("--filename", help="Nombre de archivo alternativo")
    p_tools_install.set_defaults(func=_h._run_tools_install)

    p_bind = sub.add_parser("bind", help="Asocia una carpeta de proyecto a un perfil de gtm")
    p_bind.add_argument("profile_name", help="Nombre del perfil (p. ej. trabajo)")
    p_bind.add_argument("--dir", help="Carpeta del proyecto (por defecto la actual)")
    p_bind.set_defaults(func=_h._run_bind)

    p_unbind = sub.add_parser("unbind", help="Elimina la asociacion de perfil de una carpeta")
    p_unbind.add_argument("--dir", help="Carpeta del proyecto (por defecto la actual)")
    p_unbind.set_defaults(func=_h._run_unbind)

    p_bindings = sub.add_parser("bindings", help="Lista las asociaciones carpeta -> perfil")
    p_bindings.set_defaults(func=_h._run_bindings)

    p_int = sub.add_parser("integrate", help="Detecta e instala el plugin/skill en agentes de IA")
    int_sub = p_int.add_subparsers(dest="integrate_command", required=True)

    p_int_status = int_sub.add_parser("status", help="Muestra agentes detectados y estado del conector")
    p_int_status.set_defaults(func=_h._run_integrate_status)

    p_int_install = int_sub.add_parser("install", help="Instala el conector en un agente o en todos los detectados")
    p_int_install.add_argument("target", help="Agente (antigravity, claude-code, codex, cursor, opencode, deepseek-harness, all)")
    p_int_install.add_argument("--dir", help="Ruta destino alternativa")
    p_int_install.set_defaults(func=_h._run_integrate_install)

    p_int_uninstall = int_sub.add_parser("uninstall", help="Desinstala el conector de un agente o de todos")
    p_int_uninstall.add_argument("target", help="Agente o 'all'")
    p_int_uninstall.add_argument("--dir", help="Ruta destino alternativa")
    p_int_uninstall.set_defaults(func=_h._run_integrate_uninstall)

    p_git = sub.add_parser("git", help="Comprobacion, instalacion opcional y configuracion de Git local")
    git_sub = p_git.add_subparsers(dest="git_command", required=True)

    p_git_status = git_sub.add_parser("status", help="Comprueba instalacion, version e identidad de Git (no estado del repo)")
    p_git_status.set_defaults(func=_h._run_git_status)

    p_git_install = git_sub.add_parser("install", help="Descarga e instala Git portable verificado por SHA-256")
    p_git_install.add_argument("--url", required=True, help="URL HTTPS del paquete de Git")
    p_git_install.add_argument("--sha256", required=True, help="Resumen SHA-256 esperado (64 hex)")
    p_git_install.add_argument("--filename", help="Nombre de archivo alternativo")
    p_git_install.set_defaults(func=_h._run_git_install)

    p_git_cfg = git_sub.add_parser("configure", help="Configura user.name y user.email de Git")
    p_git_cfg.add_argument("--name", required=True, help="Nombre de autor para commits")
    p_git_cfg.add_argument("--email", required=True, help="Correo de autor para commits")
    p_git_cfg.add_argument("--scope", choices=["local", "global"], default="local", help="Ambito de configuracion")
    p_git_cfg.add_argument("--dir", help="Carpeta de repositorio (si scope=local)")
    p_git_cfg.add_argument("--signoff", action="store_true", help="Activa format.signoff=true (DCO)")
    p_git_cfg.set_defaults(func=_h._run_git_configure)

    p_git_contrib = git_sub.add_parser("contrib-check", help="Detecta requisitos de DCO o CLA en un repositorio")
    p_git_contrib.add_argument("--dir", help="Carpeta del repositorio (por defecto la actual)")
    p_git_contrib.set_defaults(func=_h._run_git_contrib_check)

    p_git_sum = git_sub.add_parser("summary", help="Resumen compacto del repo en 1 llamada (ahorro de tokens)")
    p_git_sum.add_argument("--dir", help="Carpeta del repositorio (por defecto la actual)")
    p_git_sum.add_argument("--remote", default="origin", help="Nombre del remoto (por defecto origin)")
    p_git_sum.set_defaults(func=_h._run_git_summary)

    p_status = sub.add_parser("status", help="Resumen compacto del repo (alias de 'gtm git summary')")
    p_status.add_argument("--dir", help="Carpeta del repositorio (por defecto la actual)")
    p_status.add_argument("--remote", default="origin", help="Nombre del remoto (por defecto origin)")
    p_status.set_defaults(func=_h._run_git_summary)

    p_backup = sub.add_parser("backup", help="Copias locales append-only, estadisticas y recuperacion (ADR-0007)")
    bkp_sub = p_backup.add_subparsers(dest="backup_command", required=True)

    p_bkp_status = bkp_sub.add_parser("status", help="Estado y avisos activos de las copias de seguridad")
    p_bkp_status.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_bkp_status.set_defaults(func=_h._run_backup_status)

    p_bkp_stats = bkp_sub.add_parser("stats", help="Estadisticas de instantaneas y espacio para agentes IA")
    p_bkp_stats.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_bkp_stats.set_defaults(func=_h._run_backup_stats)

    p_bkp_cfg = bkp_sub.add_parser("config", help="Activa/desactiva copias corta y larga o ajusta caducidad")
    p_bkp_cfg.add_argument("--short", choices=["on", "off"], help="Activar o desactivar copia corta")
    p_bkp_cfg.add_argument("--long", choices=["on", "off"], help="Activar o desactivar copia larga")
    p_bkp_cfg.add_argument("--short-ttl", type=int, help="Dias de retencion de copia corta")
    p_bkp_cfg.add_argument("--long-ttl", type=int, help="Dias de retencion de copia larga")
    p_bkp_cfg.add_argument("--max-mb", type=int, help="Cuota maxima recomendada en MB")
    p_bkp_cfg.set_defaults(func=_h._run_backup_config)

    p_bkp_snap = bkp_sub.add_parser("snapshot", help="Crea una instantanea manual inmediata")
    p_bkp_snap.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_bkp_snap.set_defaults(func=_h._run_backup_snapshot)

    p_bkp_ihooks = bkp_sub.add_parser("install-hooks", help="Instala hook pre-push local para respaldo automatico")
    p_bkp_ihooks.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_bkp_ihooks.add_argument("--force", action="store_true", help="Reemplazar hook pre-push existente")
    p_bkp_ihooks.set_defaults(func=_h._run_backup_install_hooks)

    p_bkp_uhooks = bkp_sub.add_parser("uninstall-hooks", help="Elimina el hook pre-push gestionado por GTM")
    p_bkp_uhooks.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_bkp_uhooks.set_defaults(func=_h._run_backup_uninstall_hooks)

    p_bkp_list = bkp_sub.add_parser("list", help="Lista las instantaneas disponibles")
    p_bkp_list.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_bkp_list.add_argument("--tier", choices=["short", "long"], help="Filtrar por tipo de copia")
    p_bkp_list.set_defaults(func=_h._run_backup_list)

    p_bkp_inspect = bkp_sub.add_parser("inspect", help="Inspecciona una instantanea concreta")
    p_bkp_inspect.add_argument("--snapshot", required=True, help="ID de la instantanea")
    p_bkp_inspect.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_bkp_inspect.set_defaults(func=_h._run_backup_inspect)

    p_bkp_diff = bkp_sub.add_parser("diff", help="Compara una instantanea contra el estado actual")
    p_bkp_diff.add_argument("--snapshot", required=True, help="ID de la instantanea")
    p_bkp_diff.add_argument("--path", help="Filtrar por fichero o carpeta")
    p_bkp_diff.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_bkp_diff.set_defaults(func=_h._run_backup_diff)

    p_bkp_restore = bkp_sub.add_parser("restore", help="Recupera ficheros, ramas o repositorio desde una instantanea")
    p_bkp_restore.add_argument("--snapshot", required=True, help="ID de la instantanea")
    p_bkp_restore.add_argument("--path", help="Recuperacion parcial de un fichero o carpeta")
    p_bkp_restore.add_argument("--target", help="Directorio destino para restaurar")
    p_bkp_restore.add_argument("--branch", help="Rama concreta a restaurar")
    p_bkp_restore.add_argument("--push-to", help="Remoto destino para restaurar ramas o repositorio completo")
    p_bkp_restore.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_bkp_restore.set_defaults(func=_h._run_backup_restore)

    p_bkp_cloud = bkp_sub.add_parser("cloud", help="Respaldo remoto cifrado E2EE en la nube (ADR-0008)")
    cloud_sub = p_bkp_cloud.add_subparsers(dest="cloud_command", required=True)

    p_c_key = cloud_sub.add_parser("init-key", help="Genera o guarda la clave maestra de cifrado del perfil")
    p_c_key.add_argument("--passphrase", help="Frase de cifrado opcional (minimo 16 caracteres)")
    p_c_key.set_defaults(func=_h._run_cloud_init_key)

    p_c_creds = cloud_sub.add_parser("set-credentials", help="Guarda credenciales cifradas para Nextcloud, R2 o S3")
    p_c_creds.add_argument("--username", help="Usuario WebDAV (Nextcloud)")
    p_c_creds.add_argument("--password", help="App-password WebDAV (Nextcloud)")
    p_c_creds.add_argument("--access-key", help="Access Key ID (Cloudflare R2 / AWS S3)")
    p_c_creds.add_argument("--secret-key", help="Secret Access Key (Cloudflare R2 / AWS S3)")
    p_c_creds.set_defaults(func=_h._run_cloud_set_credentials)

    p_c_cfg = cloud_sub.add_parser("configure", help="Configura proveedor y destino remoto en nube")
    p_c_cfg.add_argument("--provider", required=True, choices=["folder", "gdrive", "onedrive", "s3", "r2", "nextcloud", "rclone"])
    p_c_cfg.add_argument("--target", required=True, help="Carpeta, URL WebDAV Nextcloud o bucket R2/S3")
    p_c_cfg.add_argument("--endpoint", help="Endpoint HTTPS para Cloudflare R2 o S3 compatible")
    p_c_cfg.add_argument("--region", help="Region S3 (por defecto 'auto' para R2)")
    p_c_cfg.add_argument("--auto", choices=["on", "off"], help="Subir automaticamente a la nube ante comandos destructivos")
    p_c_cfg.set_defaults(func=_h._run_cloud_configure)

    p_c_push = cloud_sub.add_parser("push", help="Empaqueta, cifra (AES-256-GCM) y sube instantanea a la nube")
    p_c_push.add_argument("--repo-dir", help="Carpeta del repositorio (por defecto la actual)")
    p_c_push.set_defaults(func=_h._run_cloud_push)

    p_c_list = cloud_sub.add_parser("list", help="Lista paquetes cifrados disponibles en la nube")
    p_c_list.add_argument("--prefix", default="", help="Prefijo opcional")
    p_c_list.set_defaults(func=_h._run_cloud_list)

    p_c_res = cloud_sub.add_parser("restore", help="Descarga, descifra y restaura un paquete desde la nube")
    p_c_res.add_argument("--remote-key", required=True, help="Clave remota del paquete .gtmenc")
    p_c_res.add_argument("--target", required=True, help="Directorio destino limpio donde restaurar")
    p_c_res.set_defaults(func=_h._run_cloud_restore)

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
    p_setup.set_defaults(func=_h._run_setup)

    p_uninst = sub.add_parser("uninstall", help="Elimina integraciones, puntero config.json y paquete global")
    p_uninst.add_argument("--dry-run", action="store_true", help="Simula la desinstalacion sin borrar archivos ni ejecutar pip")
    p_uninst.add_argument("--purge", action="store_true", help="Elimina tambien la carpeta de datos/backups/estadisticas")
    p_uninst.add_argument("--keep-package", action="store_true", help="Conserva el paquete pip instalado globalmente")
    p_uninst.set_defaults(func=_h._run_uninstall)

    p_stats = sub.add_parser("stats", help="Resumen de metricas locales de beneficio y coste de GTM")
    p_stats.add_argument("--limit", type=int, default=10, help="Numero de eventos recientes a incluir")
    p_stats.set_defaults(func=_h._run_stats)

    p_audit = sub.add_parser("audit", help="Verifica integridad del registro de auditoria encadenado")
    audit_sub = p_audit.add_subparsers(dest="audit_command", required=True)
    p_audit_ver = audit_sub.add_parser("verify", help="Comprueba la cadena SHA-256 de audit.jsonl")
    p_audit_ver.set_defaults(func=_h._run_audit_verify)

    p_broker = sub.add_parser("broker", help="Servicio aislado Nivel 3 (gtm-broker) para custodia del .pem")
    brk_sub = p_broker.add_subparsers(dest="broker_command", required=True)
    p_brk_start = brk_sub.add_parser("start", help="Inicia el servidor gtm-broker en primer plano")
    p_brk_start.add_argument("--pem-path", required=True, help="Ruta privada del .pem o .pem.dat custodiado por el broker")
    p_brk_start.add_argument("--port", type=int, default=0, help="Puerto loopback opcional")
    p_brk_start.set_defaults(func=_h._run_broker_start)

    p_brk_status = brk_sub.add_parser("status", help="Comprueba si gtm-broker esta activo")
    p_brk_status.set_defaults(func=_h._run_broker_status)

    return parser
