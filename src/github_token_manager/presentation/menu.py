# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Menú interactivo en español para operar GitHub Token Manager sin usar comandos."""

from __future__ import annotations

import json
import os
import subprocess
from typing import Callable

from github_token_manager.errors import AppError


def _print_result(output_fn: Callable[[str], None], payload: dict) -> None:
    output_fn(json.dumps(payload, ensure_ascii=False, indent=2))


def run_menu(
    deps: dict,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> int:
    """Muestra el menú interactivo con todas las funciones habilitadas."""
    while True:
        output_fn("")
        output_fn("=== GitHub Token Manager ===")
        output_fn("1. Iniciar o comprobar sesion en GitHub")
        output_fn("2. Ver usuario conectado (whoami)")
        output_fn("3. Subir repositorio a GitHub (git push)")
        output_fn("4. Cerrar sesion guardada (logout)")
        output_fn("5. Diagnostico del entorno (doctor)")
        output_fn("6. Verificar GitHub App e instalaciones")
        output_fn("7. Crear plantilla de configuracion (init)")
        output_fn("8. Informacion de plataforma (platform)")
        output_fn("9. Token temporal de instalacion (F2)")
        output_fn("10. Estado de herramientas y runtime (tools)")
        output_fn("11. Instalar conector en agentes IA (Antigravity, Claude, Codex, Cursor, OpenCode, DSH)")
        output_fn("12. Compatibilidad con Git local (comprobar / instalar / configurar)")
        output_fn("13. Copias de seguridad y recuperacion (backup)")
        output_fn("14. Asistente inicial guiado (crear GitHub App con 1 clic y copias)")
        output_fn("0. Salir")

        try:
            choice = input_fn("\nElige una opcion: ").strip()
        except (EOFError, KeyboardInterrupt):
            _auto_revoke_on_exit(deps)
            return 0

        if choice == "0":
            _auto_revoke_on_exit(deps)
            return 0

        try:
            if choice == "1":
                output_fn("AVISO: OAuth completo afecta a TODA tu cuenta. Se recomienda GitHub App por proyecto (opcion 9).")
                _print_result(output_fn, deps["start_use_case"].execute(scope="repo workflow"))
            elif choice == "2":
                store = deps.get("session_store")
                token = store.load() if store is not None else None
                if not token:
                    output_fn("No hay sesion guardada. Usa la opcion 1 primero.")
                else:
                    _print_result(output_fn, deps["whoami_use_case"].execute(token))
            elif choice == "3":
                _handle_git_push(deps, input_fn, output_fn)
            elif choice == "4":
                store = deps.get("session_store")
                if store is not None:
                    store.clear()
                _print_result(output_fn, {"schema": "gtm/v1", "ok": True, "data": {"logged_out": True}})
            elif choice == "5":
                net = input_fn("Comprobar red contra GitHub? (s/N): ").strip().lower() == "s"
                _print_result(output_fn, deps["doctor_use_case"].execute(check_network=net))
            elif choice == "6":
                _print_result(output_fn, deps["app_verify_use_case"].execute())
                _print_result(output_fn, deps["app_installations_use_case"].execute())
            elif choice == "7":
                from github_token_manager.presentation.cli import _run_init
                import argparse

                _run_init(argparse.Namespace(dir=None, force=False, app_id=None, key_path=None), deps)
            elif choice == "8":
                _print_result(output_fn, deps["platform_use_case"].execute())
            elif choice == "9":
                inst_raw = input_fn("ID de instalacion (vacio para revocar actual): ").strip()
                if not inst_raw:
                    _print_result(output_fn, deps["app_revoke_use_case"].execute())
                elif inst_raw.isdigit():
                    repo = input_fn("Repositorio concreto (vacio = todos): ").strip()
                    repos = [repo] if repo else None
                    _print_result(
                        output_fn,
                        deps["app_token_use_case"].execute(
                            installation_id=int(inst_raw),
                            repositories=repos,
                            save_session=True,
                        ),
                    )
                else:
                    output_fn("El ID de instalacion debe ser numerico.")
            elif choice == "10":
                _print_result(output_fn, deps["tools_status_use_case"].execute())
            elif choice == "11":
                _handle_agent_integration(deps, input_fn, output_fn)
            elif choice == "12":
                _handle_local_git(deps, input_fn, output_fn)
            elif choice == "13":
                _handle_backup(deps, input_fn, output_fn)
            elif choice == "14":
                _handle_setup(deps, input_fn, output_fn)
            else:
                output_fn("Opcion no valida. Elige un numero del 0 al 14.")
        except AppError as exc:
            output_fn(f"Error ({exc.code}): {exc.message}")


def _ensure_git_identity(input_fn: Callable[[str], str], output_fn: Callable[[str], None]) -> None:
    name = subprocess.run(["git", "config", "user.name"], capture_output=True, text=True).stdout.strip()
    email = subprocess.run(["git", "config", "user.email"], capture_output=True, text=True).stdout.strip()
    if name and email:
        return
    output_fn("Git necesita un nombre y correo para firmar los commits.")
    if not name:
        default_name = os.environ.get("USERNAME") or os.environ.get("USER") or "usuario"
        name = input_fn(f"Nombre de autor para git [{default_name}]: ").strip() or default_name
        subprocess.run(["git", "config", "--local", "user.name", name], check=False)
    if not email:
        default_email = f"{name}@users.noreply.github.com"
        email = input_fn(f"Correo para git [{default_email}]: ").strip() or default_email
        subprocess.run(["git", "config", "--local", "user.email", email], check=False)


def _handle_git_push(
    deps: dict,
    input_fn: Callable[[str], str],
    output_fn: Callable[[str], None],
) -> None:
    status = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True)
    if status.returncode == 0 and status.stdout.strip():
        output_fn("Hay cambios locales sin confirmar:")
        output_fn(status.stdout.rstrip())
        if input_fn("Confirmar cambios antes de subir? (S/n): ").strip().lower() != "n":
            _ensure_git_identity(input_fn, output_fn)
            msg = input_fn("Mensaje de commit [chore: actualizar proyecto]: ").strip()
            if not msg:
                msg = "chore: actualizar proyecto"
            subprocess.run(["git", "add", "-A"], check=False)
            commit = subprocess.run(["git", "commit", "-m", msg], check=False)
            if commit.returncode != 0:
                output_fn("No se pudo crear el commit.")
                return
    branch_proc = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True)
    branch = branch_proc.stdout.strip() if branch_proc.returncode == 0 and branch_proc.stdout.strip() else "main"
    rc = deps["exec_use_case"].execute(["git", "push", "origin", branch])
    if rc == 0:
        output_fn("Subida a GitHub completada correctamente.")
    else:
        output_fn(f"git push termino con codigo {rc}.")


def _handle_agent_integration(
    deps: dict,
    input_fn: Callable[[str], str],
    output_fn: Callable[[str], None],
) -> None:
    uc = deps["agent_integration_use_case"]
    status = uc.status()
    agents = status["data"]["agents"]
    output_fn("\nAgentes compatibles:")
    for idx, item in enumerate(agents, start=1):
        estado = "instalado" if item["installed"] else ("detectado" if item["detected"] else "no detectado")
        output_fn(f"  {idx}. {item['agent']} [{estado}] -> {item['install_dir']}")
    output_fn("  A. Instalar en todos los detectados")
    output_fn("  D. Desinstalar de todos")
    sel = input_fn("Elige numero, A o D (Enter para cancelar): ").strip()
    if not sel:
        return
    if sel.upper() == "A":
        _print_result(output_fn, uc.install("all"))
    elif sel.upper() == "D":
        _print_result(output_fn, uc.uninstall("all"))
    elif sel.isdigit() and 1 <= int(sel) <= len(agents):
        target = agents[int(sel) - 1]["agent"]
        _print_result(output_fn, uc.install(target))
    else:
        output_fn("Seleccion no valida.")


def _handle_local_git(
    deps: dict,
    input_fn: Callable[[str], str],
    output_fn: Callable[[str], None],
) -> None:
    uc = deps["local_git_use_case"]
    status = uc.status()
    _print_result(output_fn, status)
    output_fn("1. Configurar identidad Git (user.name / user.email)")
    output_fn("2. Descargar e instalar Git portable opcional (SHA-256)")
    sel = input_fn("Elige opcion (Enter para volver): ").strip()
    if sel == "1":
        name = input_fn("Nombre de autor: ").strip()
        email = input_fn("Correo de autor: ").strip()
        scope = input_fn("Ambito [local/global] (local): ").strip().lower() or "local"
        _print_result(output_fn, uc.configure(name, email, scope=scope))
    elif sel == "2":
        url = input_fn("URL HTTPS del paquete de Git: ").strip()
        sha = input_fn("Resumen SHA-256 (64 hex): ").strip()
        if url and sha:
            _print_result(output_fn, uc.install(url, sha))


def _handle_backup(deps: dict, input_fn: Callable[[str], str], output_fn: Callable[[str], None]) -> None:
    uc = deps.get("backup_use_case")
    if uc is None:
        output_fn("Gestor de copias no disponible.")
        return
    output_fn("1) Ver estado y estadisticas  2) Listar instantaneas  3) Configurar copias  4) Restaurar  5) Nube cifrada (E2EE)")
    sub = input_fn("Elige accion [1]: ").strip() or "1"
    if sub == "1":
        _print_result(output_fn, uc.stats())
    elif sub == "2":
        _print_result(output_fn, uc.list_snapshots())
    elif sub == "3":
        short_in = input_fn("Copia corta (on/off, vacio=sin cambios): ").strip().lower()
        long_in = input_fn("Copia larga (on/off, vacio=sin cambios): ").strip().lower()
        _print_result(
            output_fn,
            uc.configure(
                short_enabled=True if short_in == "on" else (False if short_in == "off" else None),
                long_enabled=True if long_in == "on" else (False if long_in == "off" else None),
            ),
        )
    elif sub == "4":
        snap = input_fn("ID de instantanea: ").strip()
        path = input_fn("Ruta parcial a recuperar (vacio=repositorio completo): ").strip() or None
        target = input_fn("Directorio destino (vacio=actual si es parcial): ").strip() or None
        _print_result(output_fn, uc.restore_snapshot(snap, target_dir=target, path=path))
    elif sub == "5":
        _handle_cloud_backup(deps, input_fn, output_fn)
    else:
        output_fn("Accion no valida.")


def _handle_cloud_backup(deps: dict, input_fn: Callable[[str], str], output_fn: Callable[[str], None]) -> None:
    cuc = deps.get("cloud_backup_use_case")
    if cuc is None:
        output_fn("Respaldo en nube no disponible.")
        return
    output_fn("1) Generar clave E2EE  2) Configurar destino (Nextcloud/R2/S3/Carpeta)  3) Subir copia  4) Listar  5) Restaurar")
    act = input_fn("Elige accion [1]: ").strip() or "1"
    if act == "1":
        _print_result(output_fn, cuc.init_key())
    elif act == "2":
        prov = input_fn("Proveedor (nextcloud / r2 / s3 / folder / rclone): ").strip().lower()
        target = input_fn("Destino (URL WebDAV, bucket o carpeta): ").strip()
        endpoint = None
        if prov in ("r2", "s3"):
            endpoint = input_fn("Endpoint HTTPS (ej. https://<id>.r2.cloudflarestorage.com): ").strip()
            ak = input_fn("Access Key ID: ").strip()
            sk = input_fn("Secret Access Key: ").strip()
            cuc.set_credentials(access_key=ak, secret_key=sk)
        elif prov == "nextcloud":
            user = input_fn("Usuario Nextcloud: ").strip()
            pwd = input_fn("App Password Nextcloud: ").strip()
            cuc.set_credentials(username=user, password=pwd)
        auto = input_fn("Subida automatica ante comandos destructivos? [s/N]: ").strip().lower() == "s"
        _print_result(output_fn, cuc.configure(prov, target, endpoint=endpoint, auto_cloud=auto))
    elif act == "3":
        _print_result(output_fn, cuc.push_snapshot())
    elif act == "4":
        _print_result(output_fn, cuc.list_remote())
    elif act == "5":
        rkey = input_fn("Clave remota (.gtmenc): ").strip()
        tgt = input_fn("Directorio destino limpio: ").strip()
        _print_result(output_fn, cuc.restore_remote(rkey, tgt))
    else:
        output_fn("Accion no valida.")


def _auto_revoke_on_exit(deps: dict) -> None:
    uc = deps.get("app_revoke_use_case")
    if uc is None:
        return
    try:
        uc.execute()
    except Exception:
        pass


def _handle_setup(deps: dict, input_fn: Callable[[str], str], output_fn: Callable[[str], None]) -> None:
    uc = deps.get("setup_use_case")
    if uc is None:
        output_fn("Asistente de configuracion no disponible.")
        return
    output_fn("=== Niveles opcionales de custodia del .pem (elige el que prefieras) ===")
    guide = uc.execute(guide=True)["data"]["security_levels"]
    for item in guide:
        output_fn(f"  [{item['level']}] {item['name']} ({item['requirements']})")
        output_fn(f"      + Bondades: {item['pros']}")
        output_fn(f"      - Defectos: {item['cons']}")
    lvl_raw = input_fn("Nivel de custodia [1/2/3] (1): ").strip() or "1"
    sec_level = int(lvl_raw) if lvl_raw in ("1", "2", "3") else 1
    auto_rev = input_fn("Activar revocacion automatica tras cada comando? [s/N]: ").strip().lower() == "s"

    output_fn("1) Crear GitHub App con 1 clic  2) Añadir este PC a App existente (Descargas)  3) Manual (App ID + .pem)")
    mode = input_fn("Elige opcion [1]: ").strip() or "1"
    short_in = input_fn("Activar copia corta (7d)? [S/n]: ").strip().lower()
    long_in = input_fn("Activar copia larga (45d)? [S/n]: ").strip().lower()
    short_enabled = False if short_in == "n" else True
    long_enabled = False if long_in == "n" else True
    if mode == "1":
        name = input_fn("Nombre para tu GitHub App [gtm-proyecto]: ").strip() or "gtm-proyecto"
        _print_result(
            output_fn,
            uc.execute(
                manifest=True,
                app_name=name,
                short_enabled=short_enabled,
                long_enabled=long_enabled,
                auto_revoke=auto_rev,
                security_level=sec_level,
            ),
        )
    elif mode == "2":
        slug = input_fn("Slug de tu GitHub App (vacio=lista general): ").strip() or None
        _print_result(
            output_fn,
            uc.execute(
                add_device=True,
                app_slug=slug,
                short_enabled=short_enabled,
                long_enabled=long_enabled,
                auto_revoke=auto_rev,
                security_level=sec_level,
            ),
        )
    else:
        app_id = input_fn("App ID: ").strip()
        key_path = input_fn("Ruta al archivo .pem: ").strip()
        _print_result(
            output_fn,
            uc.execute(
                app_id=app_id,
                key_path=key_path,
                short_enabled=short_enabled,
                long_enabled=long_enabled,
                auto_revoke=auto_rev,
                security_level=sec_level,
            ),
        )
