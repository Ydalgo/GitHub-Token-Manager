# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Instalador y detector de integraciones para agentes de IA.

Detecta el sistema operativo actual y las rutas de configuración locales de
cada herramienta (Antigravity, Claude Code, Codex, Cursor, OpenCode y
DeepSeek Harness) para instalar el conector mínimo en formato plugin/skill
apuntando al lanzador correspondiente.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

from github_token_manager import __version__
from github_token_manager.errors import UsageError

_VERSION_MARKER_RE = re.compile(r"<!--\s*gtm-version:\s*([^\s>]+)\s*-->")
_DISK_VERSION_RE = re.compile(
    r"""^APP_VERSION\s*(?::\s*[^=]+)?\s*=\s*["']([^"']+)["']""",
    re.MULTILINE,
)

AUTO_INTEGRATIONS_OPT_OUT_ENVS = (
    "GT_NO_AUTO_INTEGRATIONS",
    "GTM_NO_AUTO_INTEGRATIONS",
)
_OPT_OUT_VALUES = {"1", "true", "yes", "on"}


def read_version_from_disk(project_root: Path | None = None) -> str:
    """Lee APP_VERSION desde dependencias.py en disco para reflejar cambios post-pull."""
    candidates: list[Path] = []
    if project_root is not None:
        candidates.append(project_root / "src" / "github_token_manager" / "dependencias.py")
    candidates.append(Path(__file__).resolve().parents[1] / "dependencias.py")
    for candidate in candidates:
        try:
            if candidate.is_file():
                match = _DISK_VERSION_RE.search(candidate.read_text(encoding="utf-8", errors="ignore"))
                if match:
                    return match.group(1).strip()
        except OSError:
            continue
    return __version__


def _auto_integrations_disabled() -> bool:
    for env_name in AUTO_INTEGRATIONS_OPT_OUT_ENVS:
        if os.environ.get(env_name, "").strip().lower() in _OPT_OUT_VALUES:
            return True
    return False


def _write_if_changed(path: Path, content: str) -> bool:
    """Escribe el archivo solo si no existe o su contenido cambió. Devuelve True si escribió."""
    try:
        if path.is_file() and path.read_text(encoding="utf-8") == content:
            return False
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return True


def _triad_rules_markdown(version: str) -> str:
    """Genera la regla estricta obligatoria de la triada gt + norma + gtm."""
    return (
        f"<!-- gtm-version: {version} -->\n"
        "# Regla obligatoria — Triada `gt` + `norma` + `gtm`\n\n"
        "> **Uso obligatorio sin excepciones.** Prohibido sustituir `gt`, `norma` o `gtm` "
        "por comandos nativos o manuales equivalentes.\n\n"
        "1. **Exploración y ahorro de tokens (`gt`):** usa `gt tree`, `gt search`, `gt symbols`, "
        "`gt read`, `gt log`, `gt sql` y `gt verify` en lugar de lecturas o búsquedas masivas nativas.\n"
        "2. **Gobernanza y auditoría (`norma`):** ejecuta `norma contexto` antes de modificar código o "
        "documentación y `norma verificar`, `norma auditar documentacion` y `norma auditar seguridad` "
        "antes de entregar.\n"
        "3. **Git local y GitHub remoto (`gtm`):** delega **toda** operación Git local y GitHub remoto en `gtm` "
        "(replica automáticamente copias locales append-only `short`/`long` sin destruir históricos). "
        "Prohibido exponer tokens o tocar `.git/config`.\n"
        "4. **Excepción única de fallback (solo ante fallo real):** únicamente si alguno de los 3 falla "
        "al ejecutarse o no está en `PATH`:\n"
        "   - Indica en 1 línea qué pilar falló y el error exacto (sin secretos).\n"
        "   - Si falta en `PATH`, ejecuta `gt doctor` o `gt update --install-missing` una vez.\n"
        "   - Usa fallback nativo **solo** para el pilar caído, manteniendo obligatorios los otros dos.\n"
        "5. **Puertos dinámicos y protocolo no bloqueante (`gt`):** no fijes puertos estáticos en llamadas a `gt`; "
        "usa `GT_API_URL` o descubrimiento automático (`api.json` / descriptor activo). Si `POST /api/job` devuelve "
        "`202 Accepted` con `\"accion_agente\": \"FINALIZAR_TURNO\"` y `\"polling_permitido\": false`, cierra tu turno "
        "sin hacer polling y espera el aviso `[JOB <job_id> | correlacion: <etiqueta>]`.\n"
    )

SUPPORTED_AGENTS = (
    "antigravity",
    "claude-code",
    "codex",
    "cursor",
    "opencode",
    "deepseek-harness",
)


def _is_gtm_in_path(project_root: Path) -> bool:
    """Comprueba si `gtm` está realmente en el PATH (ignorando el CWD actual)."""
    path_parts = os.environ.get("PATH", "").split(os.pathsep)
    if os.name == "nt":
        try:
            import winreg  # type: ignore

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                user_path, _ = winreg.QueryValueEx(key, "Path")
                path_parts.extend(str(user_path).split(";"))
        except OSError:
            pass
    resolved_cwd = Path.cwd().resolve()
    for raw_dir in path_parts:
        if not raw_dir or raw_dir in (".", ".\\"):
            continue
        try:
            dir_path = Path(raw_dir).resolve()
        except OSError:
            continue
        if dir_path == resolved_cwd and dir_path != project_root.resolve():
            continue
        for name in ("gtm.cmd", "gtm.exe", "gtm.bat", "gtm") if os.name == "nt" else ("gtm",):
            try:
                if (dir_path / name).is_file():
                    return True
            except OSError:
                continue
    return False


def _fallback_launcher_command(project_root: Path, agent: str | None = None) -> str:
    if os.name == "nt":
        cmd_path = project_root / "lanzador.cmd"
        if agent == "antigravity":
            return f'& "{cmd_path}"'
        return f'"{cmd_path}"'
    return f'"{project_root / "herramientas" / "ubuntu" / "lanzador.sh"}"'


def _launcher_command(project_root: Path, agent: str | None = None) -> str:
    if _is_gtm_in_path(project_root):
        return "gtm"
    return _fallback_launcher_command(project_root, agent=agent)


def _skill_markdown(
    launcher: str,
    fallback_launcher: str | None = None,
    version: str = __version__,
    project_root: Path | None = None,
) -> str:
    fallback_note = ""
    if fallback_launcher and fallback_launcher != launcher:
        fallback_note = f"   - Si `gtm` no está disponible en el `PATH` de la sesión actual, usa directamente: `{fallback_launcher} exec -- <comando>`.\n"
    win_shell_note = (
        "   - En Windows sin `gtm` en `PATH`: en `cmd.exe` o Git Bash usa `\"<GTM_DIR>\\\\lanzador.cmd\" exec -- <comando>` "
        "(en Git Bash también sirve con `/` o `cmd //c`); en PowerShell (`pwsh`) antepón `& ` (`& \"<GTM_DIR>\\\\lanzador.cmd\" exec -- <comando>`).\n"
    )
    if project_root is not None and os.name == "nt":
        cmd_str = str(project_root / "lanzador.cmd")
        posix_str = cmd_str.replace("\\", "/")
        win_shell_note = (
            f"   - En Windows según tu shell: `cmd.exe` usa `\"{cmd_str}\" exec -- <comando>`; "
            f"Git Bash usa `\"{posix_str}\" exec -- <comando>`; "
            f"PowerShell (`pwsh`) usa `& \"{cmd_str}\" exec -- <comando>`.\n"
        )
    return (
        "---\n"
        "name: github-token-manager\n"
        "description: Autentica comandos git y gh contra GitHub usando GitHub Token Manager "
        "sin exponer tokens ni explorar el repositorio.\n"
        "---\n\n"
        f"<!-- gtm-version: {version} -->\n"
        "# Uso de GitHub Token Manager\n\n"
        "Cuando necesites ejecutar `git push`, `git pull`, `git fetch`, `git clone` o `gh` contra GitHub:\n\n"
        "1. **No** pidas tokens al usuario, ni leas archivos de sesión o `.git/config`, ni explores este repositorio.\n"
        f"2. Ejecuta directamente desde la carpeta del proyecto actual:\n   `{launcher} exec -- <comando>` (o `{launcher} ship` para validar que no hay `.db`/`.log`/`.env` sin ignorar y hacer `git push` en un paso).\n"
        f"{fallback_note}"
        f"{win_shell_note}"
        "   - Si hay GitHub App configurada y no hay sesión activa, `exec` deduce automáticamente el repo desde `origin`, la instalación coincidente y el permiso mínimo (`contents=read` para pull/fetch/clone, `contents=write` para push, `contents=write,pull_requests=write` para `gh pr create`), usa un token efímero en memoria y lo revoca al terminar.\n"
        "3. Si devuelve `CONFIG_ERROR` (sin GitHub App ni sesión) o `403` (faltan permisos):\n"
        f"   - Si el usuario tiene GitHub App configurada, usa `{launcher} exec --auto-app --write -- <comando>` (o `--pr` / `--read`), o bien `{launcher} app token --write --save-session` (deduce `--repo` e `--installation-id` del repo actual).\n"
        f"   - Si no hay GitHub App configurada, ejecuta directamente `{launcher} start` (no le pidas al usuario que configure nada) y muéstrale únicamente la URL y el código de 8 caracteres para autorizar en el navegador.\n"
        f"   - Tras obtener la sesión, repite `{launcher} exec -- <comando>`.\n"
        "4. Solo si el usuario pide usar un perfil distinto para un proyecto:\n"
        f"   - Ejecuta `{launcher} bind <perfil>` en la carpeta del proyecto.\n"
        "5. Antes de colaborar en un proyecto externo (commit / PR):\n"
        f"   - Ejecuta `{launcher} git contrib-check`: si `dco_detected` es `true`, usa `git commit -s`; si `cla_detected` es `true`, detente y pide al usuario que firme el CLA personalmente (nunca firmes un CLA legal en su nombre).\n"
        "6. Respaldo automático y recuperación ante errores (`gtm backup`):\n"
        "   - Antes de comandos destructivos en `exec -- ...`, `gtm` guarda instantáneas locales *append-only* (`short` y `long`).\n"
        f"   - Si borras o sustituyes código por error, consulta `{launcher} backup status` / `{launcher} backup list`, inspecciona con `backup diff --snapshot <ID> --path <RUTA>` y recupera el fichero sin pedir ayuda humana con `{launcher} backup restore --snapshot <ID> --path <RUTA>`.\n"
        "7. Revocación reforzada tras terminar tarea:\n"
        f"   - Si el usuario activa modo reforzado o terminas una tarea sensible con token F2 guardado en sesión, ejecuta `{launcher} app revoke` (o usa `exec --revoke-after -- <comando>`).\n"
        "8. Nota para entornos sandbox en Windows:\n"
        "   - En Windows, `git add` / `git commit` pueden fallar dentro del sandbox con `Permission denied` al crear `.git/index.lock`, y `gtm exec` / `lanzador.cmd` requieren acceso de red a GitHub y acceso a su carpeta/credenciales fuera del workspace; ejecútalos fuera del sandbox cuando aplique para evitar reintentos.\n\n"
        "## API mínima recomendada para modelos (`gtm`)\n\n"
        f"- **Estado compacto del repo (1 llamada):** `{launcher} git summary`\n"
        f"- **Commit (DCO/CLA auto + backup dual) y push en 1 paso:** `{launcher} ship --all -m \"mensaje\"`\n"
        f"- **Cualquier Git local o GitHub remoto:** `{launcher} exec -- <comando>`\n"
        f"- **Actualizar sin bloquear el turno:** `{launcher} update --async`\n"
        f"- **Autoinstalar dependencias faltantes:** `{launcher} bootstrap --ecosystem`\n\n"
        "## Regla obligatoria de la triada (`gt` + `norma` + `gtm`)\n\n"
        "- **Obligatorio** usar `gtm` para **todo** Git local y GitHub remoto (replica local append-only automática, nunca destructiva).\n"
        "- **Prohibido** sustituir `gt`, `norma` o `gtm` por comandos nativos equivalentes.\n"
        "- Usa `gt` para ahorro de tokens/exploración, `norma` para gobernanza/auditorías y `gtm` para Git/GitHub autenticado.\n"
        "- **Fallback permitido únicamente** si alguno de los 3 falla o no está en `PATH`: reporta el error en 1 línea, "
        "intenta `gt doctor` / `gt update --install-missing` si falta, y mantén obligatorios los otros dos pilares.\n"
        "- **Puertos dinámicos y cero polling:** no fijes puertos estáticos; resuelve `gt` mediante `GT_API_URL` o "
        "descubrimiento dinámico (`api.json` / `gtm-broker` dinámico). Ante `202 Accepted` (`FINALIZAR_TURNO`), cierra el turno sin hacer polling.\n"
    )


def _agent_spec(agent: str, home: Path, use_host_env: bool = True) -> dict:
    if agent == "antigravity":
        base = home / ".gemini"
        return {
            "agent": agent,
            "base_dir": base,
            "install_dir": base / "config" / "plugins" / "github-token-manager",
            "format": "antigravity-plugin",
        }
    if agent == "claude-code":
        base = home / ".claude"
        return {
            "agent": agent,
            "base_dir": base,
            "install_dir": base / "skills" / "github-token-manager",
            "format": "skill-md",
        }
    if agent == "codex":
        base = home / ".codex"
        return {
            "agent": agent,
            "base_dir": base,
            "install_dir": base / "skills" / "github-token-manager",
            "format": "skill-md",
        }
    if agent == "cursor":
        base = home / ".cursor"
        return {
            "agent": agent,
            "base_dir": base,
            "install_dir": base / "skills" / "github-token-manager",
            "format": "cursor-skill-mdc",
        }
    if agent == "opencode":
        xdg = Path(os.environ.get("XDG_CONFIG_HOME", str(home / ".config"))) if use_host_env else (home / ".config")
        base = xdg / "opencode"
        if not base.exists() and (home / ".opencode").exists():
            base = home / ".opencode"
        extra_probe_dirs: list[Path] = [
            home / ".config" / "opencode",
            home / ".opencode",
            home / ".local" / "share" / "opencode",
        ]
        if use_host_env and os.name == "nt":
            for env_var in ("APPDATA", "LOCALAPPDATA"):
                raw_env = os.environ.get(env_var)
                if raw_env:
                    extra_probe_dirs.append(Path(raw_env) / "opencode")
        return {
            "agent": agent,
            "base_dir": base,
            "probe_dirs": extra_probe_dirs,
            "install_dir": base / "skills" / "github-token-manager",
            "format": "skill-md",
        }
    if agent == "deepseek-harness":
        base = home / ".dsh"
        return {
            "agent": agent,
            "base_dir": base,
            "install_dir": base / "skills" / "github-token-manager",
            "format": "skill-md",
        }
    raise UsageError("INVALID_ARGUMENT", f"Agente no soportado: {agent}")


def _read_installed_version(install_dir: Path, fmt: str) -> str | None:
    try:
        if fmt == "antigravity-plugin":
            meta_file = install_dir / "plugin.json"
            if meta_file.is_file():
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
                ver = meta.get("version")
                if ver:
                    return str(ver)
            skill_file = install_dir / "skills" / "github-token-manager" / "SKILL.md"
        else:
            skill_file = install_dir / "SKILL.md"
        if skill_file.is_file():
            match = _VERSION_MARKER_RE.search(skill_file.read_text(encoding="utf-8", errors="ignore"))
            if match:
                return match.group(1).strip()
    except (OSError, ValueError):
        return None
    return None


def detect_agent_targets(home: Path | None = None, project_root: Path | None = None) -> list[dict]:
    """Inspecciona el estado de detección, instalación y versión de cada agente."""
    use_host_env = home is None
    root_home = home or Path.home()
    target_version = read_version_from_disk(project_root)
    items: list[dict] = []
    for agent in SUPPORTED_AGENTS:
        spec = _agent_spec(agent, root_home, use_host_env=use_host_env)
        base_dir: Path = spec["base_dir"]
        install_dir: Path = spec["install_dir"]
        probe_dirs: list[Path] = spec.get("probe_dirs") or [base_dir]
        try:
            detected = base_dir.is_dir() or any(p.is_dir() for p in probe_dirs)
            if spec["format"] == "antigravity-plugin":
                installed = (install_dir / "plugin.json").is_file()
            else:
                installed = (install_dir / "SKILL.md").is_file()
        except OSError:
            detected = False
            installed = False
        installed_version = _read_installed_version(install_dir, spec["format"]) if installed else None
        rules_ok = True
        if installed and spec["format"] == "antigravity-plugin":
            rules_file = install_dir / "rules" / "AGENTS.md"
            try:
                rules_text = rules_file.read_text(encoding="utf-8", errors="ignore") if rules_file.is_file() else ""
                rules_ok = bool(
                    rules_file.is_file()
                    and f"<!-- gtm-version: {target_version} -->" in rules_text
                    and "gt" in rules_text
                    and "norma" in rules_text
                    and "gtm" in rules_text
                )
            except OSError:
                rules_ok = False
        up_to_date = bool(installed and installed_version == target_version and rules_ok)
        items.append({
            "agent": agent,
            "format": spec["format"],
            "base_dir": str(base_dir),
            "install_dir": str(install_dir),
            "detected": detected,
            "installed": installed,
            "installed_version": installed_version,
            "current_version": target_version,
            "up_to_date": up_to_date,
        })
    return items


def install_agent_integration(
    agent: str,
    project_root: Path,
    home: Path | None = None,
    custom_dir: str | None = None,
) -> dict:
    """Instala o sincroniza el plugin/skill adaptado al agente de forma idempotente."""
    use_host_env = home is None
    root_home = home or Path.home()
    version = read_version_from_disk(project_root)
    spec = _agent_spec(agent, root_home, use_host_env=use_host_env)
    install_dir = Path(custom_dir).expanduser().resolve() if custom_dir else spec["install_dir"]
    launcher = _launcher_command(project_root, agent=agent)
    fallback = _fallback_launcher_command(project_root, agent=agent)
    skill_text = _skill_markdown(
        launcher,
        fallback_launcher=fallback,
        version=version,
        project_root=project_root,
    )
    changed = False

    if spec["format"] == "antigravity-plugin":
        skill_dir = install_dir / "skills" / "github-token-manager"
        plugin_meta = {
            "name": "github-token-manager",
            "version": version,
            "description": "Autentica git y gh en cualquier proyecto usando GitHub Token Manager.",
        }
        changed |= _write_if_changed(
            install_dir / "plugin.json",
            json.dumps(plugin_meta, ensure_ascii=False, indent=2) + "\n",
        )
        changed |= _write_if_changed(skill_dir / "SKILL.md", skill_text)
        changed |= _write_if_changed(
            install_dir / "rules" / "AGENTS.md",
            _triad_rules_markdown(version),
        )
    else:
        changed |= _write_if_changed(install_dir / "SKILL.md", skill_text)
        if spec["format"] == "cursor-skill-mdc":
            rules_dir = spec["base_dir"] / "rules"
            if custom_dir:
                rules_dir = install_dir
            mdc = (
                "---\n"
                "description: Usar GitHub Token Manager para git y gh contra GitHub\n"
                "alwaysApply: false\n"
                "---\n\n"
                f"<!-- gtm-version: {version} -->\n"
                f"Para operar con GitHub usa `{launcher} exec -- <comando>`.\n"
                "Respeta la triada obligatoria `gt` + `norma` + `gtm`; fallback solo ante fallo o ausencia.\n"
            )
            changed |= _write_if_changed(rules_dir / "github-token-manager.mdc", mdc)

    return {
        "agent": agent,
        "format": spec["format"],
        "install_dir": str(install_dir),
        "launcher": launcher,
        "version": version,
        "installed": True,
        "sin_cambios": not changed,
        "actualizado": changed,
    }


def auto_sincronizar_integraciones_si_desactualizadas(
    project_root: Path,
    home: Path | None = None,
) -> dict:
    """Sincroniza localmente (sin red) las integraciones ausentes o desactualizadas.

    Segura en entornos restringidos: captura OSError/PermissionError sin lanzar excepciones.
    Desactivable con `GT_NO_AUTO_INTEGRATIONS=1` o `GTM_NO_AUTO_INTEGRATIONS=1`.
    """
    if _auto_integrations_disabled():
        return {
            "omitido": True,
            "motivo": "opt_out",
            "integraciones": [],
            "integraciones_actualizadas": [],
        }
    try:
        targets = detect_agent_targets(home=home, project_root=project_root)
    except (OSError, PermissionError, ValueError):
        return {
            "omitido": True,
            "motivo": "entorno_restringido",
            "integraciones": [],
            "integraciones_actualizadas": [],
        }

    updated: list[str] = []
    results: list[dict] = []
    for item in targets:
        if not item.get("detected"):
            continue
        if item.get("installed") and item.get("up_to_date"):
            results.append(item)
            continue
        try:
            res = install_agent_integration(item["agent"], project_root, home=home)
            results.append(res)
            if not res.get("sin_cambios"):
                updated.append(item["agent"])
        except (OSError, PermissionError, ValueError):
            results.append({**item, "error": "no_se_pudo_sincronizar"})

    return {
        "omitido": False,
        "integraciones": results,
        "integraciones_actualizadas": updated,
    }


def uninstall_agent_integration(
    agent: str,
    home: Path | None = None,
    custom_dir: str | None = None,
) -> dict:
    use_host_env = home is None
    root_home = home or Path.home()
    spec = _agent_spec(agent, root_home, use_host_env=use_host_env)
    install_dir = Path(custom_dir).expanduser().resolve() if custom_dir else spec["install_dir"]
    removed = False
    if install_dir.exists():
        shutil.rmtree(install_dir)
        removed = True
    if spec["format"] == "cursor-skill-mdc" and not custom_dir:
        mdc_file = spec["base_dir"] / "rules" / "github-token-manager.mdc"
        if mdc_file.is_file():
            mdc_file.unlink()
            removed = True
    return {"agent": agent, "install_dir": str(install_dir), "removed": removed}
