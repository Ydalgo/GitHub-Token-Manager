# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Consola informativa de inicio y guia interactiva para principiantes."""

from __future__ import annotations

import json
import os
import sys
import time
import webbrowser
from typing import Any, Callable

from github_token_manager.errors import AppError
from github_token_manager.presentation.menu import run_menu


def _safe_status(deps: dict[str, Any]) -> dict[str, Any]:
    status_fn = deps.get("environment_status_fn")
    if callable(status_fn):
        return status_fn()
    return {}


def _read_choice_or_shutdown(prompt: str, input_fn: Callable[[str], str], shutdown_event: Any) -> str:
    """Lee una opcion sin bloquear indefinidamente si se pulso cerrar desde la web."""
    if input_fn is input and os.name == "nt" and sys.stdin.isatty():
        import msvcrt

        sys.stdout.write(prompt)
        sys.stdout.flush()
        buf: list[str] = []
        while True:
            if shutdown_event is not None and shutdown_event.is_set():
                sys.stdout.write("\n")
                sys.stdout.flush()
                return "0"
            if msvcrt.kbhit():
                ch = msvcrt.getwch()
                if ch in ("\r", "\n"):
                    sys.stdout.write("\n")
                    sys.stdout.flush()
                    return "".join(buf)
                if ch == "\x03":
                    raise KeyboardInterrupt
                if ch == "\b":
                    if buf:
                        buf.pop()
                        sys.stdout.write("\b \b")
                        sys.stdout.flush()
                else:
                    buf.append(ch)
                    sys.stdout.write(ch)
                    sys.stdout.flush()
            time.sleep(0.1)
    return input_fn(prompt)


def run_inicio(
    deps: dict[str, Any],
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
    open_browser: Callable[[str], bool] = webbrowser.open,
    no_browser: bool = False,
) -> int:
    """Inicia la guia web local y mantiene abierta una consola informativa."""
    server_factory = deps.get("web_guide_factory")
    server = server_factory() if callable(server_factory) else None
    url = server.start() if server is not None else ""

    if url and not no_browser:
        try:
            open_browser(url)
        except Exception:
            pass

    try:
        status = _safe_status(deps)
        platform = status.get("platform", {})
        tools = status.get("tools", {})
        git_info = tools.get("git", {}) if isinstance(tools, dict) else {}
        py_ver = platform.get("python_version", "desconocida")
        os_name = platform.get("os", "desconocido")
        git_state = f"Instalado ({git_info.get('version')})" if git_info.get("available") else "NO instalado"
        cfg_state = "Configurada (lista para usar)" if status.get("configured") else "Pendiente de configurar"
        ses_state = "Activa" if status.get("session_active") else "Sin sesion"

        output_fn("")
        output_fn("========================================================================")
        output_fn("  GitHub Token Manager (GTM) - Consola de inicio y guia paso a paso")
        output_fn("========================================================================")
        output_fn(f"  Sistema operativo : {os_name}")
        output_fn(f"  Python            : {py_ver}")
        output_fn(f"  Git               : {git_state}")
        output_fn(f"  GitHub App        : {cfg_state}")
        output_fn(f"  Sesion temporal   : {ses_state}")
        if url:
            output_fn("")
            output_fn("  Guia web local abierta en:")
            output_fn(f"    {url}")
            output_fn("  (Cerrar la pestaña del navegador NO cierra el servidor; usa '0' aqui")
            output_fn("   o el boton 'Cerrar programa completo' en la web para salir del todo)")
        output_fn("")
        output_fn("  Que es esto y como configurarlo desde cero:")
        output_fn("    1. Si falta Git, instalalo desde el boton en la guia web.")
        output_fn("    2. En la web abierta (o en el menu opcion 14), crea tu GitHub App")
        output_fn("       con 1 clic y pulsa 'Create GitHub App' en GitHub.")
        output_fn("    3. Instala la App en tus repositorios desde GitHub -> Install App.")
        output_fn(r"    4. Usa '.\lanzador.cmd exec -- git push' para trabajar seguro.")
        output_fn("------------------------------------------------------------------------")

        while True:
            if server is not None and server.shutdown_event.is_set():
                return 0
            output_fn("")
            output_fn("Opciones de esta consola:")
            if url:
                output_fn("  1. Abrir de nuevo la guia web en el navegador")
            output_fn("  2. Abrir el menu clasico completo (opciones 1 a 14)")
            output_fn("  3. Ejecutar diagnostico rapido (doctor)")
            output_fn("  0. Salir y cerrar")

            try:
                shutdown_ev = server.shutdown_event if server is not None else None
                choice = _read_choice_or_shutdown("\nElige una opcion (0-3): ", input_fn, shutdown_ev).strip()
            except (EOFError, KeyboardInterrupt):
                return 0

            if choice == "0":
                return 0
            if choice == "1" and url:
                try:
                    open_browser(url)
                    output_fn(f"Abriendo {url} ...")
                except Exception:
                    output_fn(f"Abre manualmente en tu navegador: {url}")
            elif choice == "2":
                run_menu(deps, input_fn=input_fn, output_fn=output_fn)
            elif choice == "3":
                try:
                    res = deps["doctor_use_case"].execute(check_network=False)
                    output_fn(json.dumps(res, ensure_ascii=False, indent=2))
                except AppError as exc:
                    output_fn(f"Diagnostico: {str(exc)}")
            else:
                output_fn("Opcion no valida. Escribe 0, 1, 2 o 3 y pulsa Enter.")
    finally:
        if server is not None:
            server.stop()
