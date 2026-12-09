"""Instalador y detector de integraciones para agentes de IA.

Detecta el sistema operativo actual y las rutas de configuración locales de
cada herramienta (Antigravity, Claude Code, Codex, Cursor, OpenCode y
DeepSeek Harness) para instalar el conector mínimo en formato plugin/skill
apuntando al lanzador correspondiente.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from github_token_manager.errors import UsageError

SUPPORTED_AGENTS = (
    "antigravity",
    "claude-code",
    "codex",
    "cursor",
    "opencode",
    "deepseek-harness",
)


def _launcher_command(project_root: Path) -> str:
    if os.name == "nt":
        return f'"{project_root / "lanzador.cmd"}"'
    return f'"{project_root / "herramientas" / "ubuntu" / "lanzador.sh"}"'


def _skill_markdown(launcher: str) -> str:
    return (
        "---\n"
        "name: github-token-manager\n"
        "description: Autentica comandos git y gh contra GitHub usando GitHub Token Manager "
        "sin exponer tokens ni explorar el repositorio.\n"
        "---\n\n"
        "# Uso de GitHub Token Manager\n\n"
        "Cuando necesites ejecutar `git push`, `git pull`, `git fetch`, `git clone` o `gh` contra GitHub:\n\n"
        "1. **No** pidas tokens al usuario, ni leas archivos de sesión o `.git/config`, ni explores este repositorio.\n"
        f"2. Ejecuta directamente desde la carpeta del proyecto actual:\n   `{launcher} exec -- <comando>`\n"
        "3. Si devuelve `CONFIG_ERROR` (sin sesión o caducada) o `403` (faltan permisos):\n"
        f"   - Si el usuario tiene GitHub App configurada (`{launcher} app installations`), usa preferentemente F2 (`{launcher} app token --installation-id <ID> --repo <REPO> --perm contents=write --save-session`, acotado 1 h a un solo repo).\n"
        f"   - Si no hay GitHub App configurada, ejecuta directamente `{launcher} start` (no le pidas al usuario que configure nada) y muéstrale únicamente la URL y el código de 8 caracteres para autorizar en el navegador.\n"
        f"   - Tras obtener la sesión, repite `{launcher} exec -- <comando>`.\n"
        "4. Solo si el usuario pide usar un perfil distinto para un proyecto:\n"
        f"   - Ejecuta `{launcher} bind <perfil>` en la carpeta del proyecto.\n"
        "5. Antes de colaborar en un proyecto externo (commit / PR):\n"
        f"   - Ejecuta `{launcher} git contrib-check`: si `dco_detected` es `true`, usa `git commit -s`; si `cla_detected` es `true`, detente y pide al usuario que firme el CLA personalmente (nunca firmes un CLA legal en su nombre).\n"
        "6. Respaldo automático y recuperación ante errores (`gtm backup`):\n"
        f"   - Antes de comandos destructivos en `exec -- ...`, `gtm` guarda instantáneas locales *append-only* (`short` y `long`).\n"
        f"   - Si borras o sustituyes código por error, consulta `{launcher} backup status` / `{launcher} backup list`, inspecciona con `backup diff --snapshot <ID> --path <RUTA>` y recupera el fichero sin pedir ayuda humana con `{launcher} backup restore --snapshot <ID> --path <RUTA>`.\n"
        "7. Revocación reforzada tras terminar tarea:\n"
        f"   - Si el usuario activa modo reforzado o terminas una tarea sensible con token F2, ejecuta `{launcher} app revoke` (o usa `exec --revoke-after -- <comando>`).\n"
        "8. Entornos con sandbox (Windows/Linux):\n"
        "   - `gtm` guarda configuración y sesión en `%LOCALAPPDATA%\\github-token-manager` en Windows (`$XDG_DATA_HOME/github-token-manager` en Linux), nunca en `AppData\\Roaming`.\n"
        "   - Los comandos con acceso a red o escritura de sesión (`start`, `login`, `app installations`, `app token --save-session`, `app revoke`, `exec -- git push/pull/fetch/clone`, `exec -- gh ...`) deben ejecutarse fuera del sandbox si el entorno restringe red o `%LOCALAPPDATA%`.\n"
    )


def _agent_spec(agent: str, home: Path) -> dict:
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
        xdg = Path(os.environ.get("XDG_CONFIG_HOME", str(home / ".config")))
        base = xdg / "opencode"
        if not base.exists() and (home / ".opencode").exists():
            base = home / ".opencode"
        return {
            "agent": agent,
            "base_dir": base,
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


def detect_agent_targets(home: Path | None = None) -> list[dict]:
    """Inspecciona el estado de detección e instalación de cada agente."""
    root_home = home or Path.home()
    items: list[dict] = []
    for agent in SUPPORTED_AGENTS:
        spec = _agent_spec(agent, root_home)
        base_dir: Path = spec["base_dir"]
        install_dir: Path = spec["install_dir"]
        try:
            detected = base_dir.is_dir()
            installed = (
                (install_dir / "plugin.json").is_file()
                if spec["format"] == "antigravity-plugin"
                else (install_dir / "SKILL.md").is_file()
            )
        except OSError:
            detected = False
            installed = False
        items.append({
            "agent": agent,
            "format": spec["format"],
            "base_dir": str(base_dir),
            "install_dir": str(install_dir),
            "detected": detected,
            "installed": installed,
        })
    return items


def install_agent_integration(
    agent: str,
    project_root: Path,
    home: Path | None = None,
    custom_dir: str | None = None,
) -> dict:
    """Instala el plugin o skill adaptado al agente y sistema operativo."""
    root_home = home or Path.home()
    spec = _agent_spec(agent, root_home)
    install_dir = Path(custom_dir).expanduser().resolve() if custom_dir else spec["install_dir"]
    launcher = _launcher_command(project_root)
    skill_text = _skill_markdown(launcher)

    if spec["format"] == "antigravity-plugin":
        skill_dir = install_dir / "skills" / "github-token-manager"
        skill_dir.mkdir(parents=True, exist_ok=True)
        plugin_meta = {
            "name": "github-token-manager",
            "version": "0.1.1",
            "description": "Autentica git y gh en cualquier proyecto usando GitHub Token Manager.",
            "author": "Ydalgo",
        }
        (install_dir / "plugin.json").write_text(
            json.dumps(plugin_meta, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (skill_dir / "SKILL.md").write_text(skill_text, encoding="utf-8")
    else:
        install_dir.mkdir(parents=True, exist_ok=True)
        (install_dir / "SKILL.md").write_text(skill_text, encoding="utf-8")
        if spec["format"] == "cursor-skill-mdc":
            rules_dir = spec["base_dir"] / "rules"
            if custom_dir:
                rules_dir = install_dir
            rules_dir.mkdir(parents=True, exist_ok=True)
            mdc = (
                "---\n"
                "description: Usar GitHub Token Manager para git y gh contra GitHub\n"
                "alwaysApply: false\n"
                "---\n\n"
                f"Para operar con GitHub usa `{launcher} exec -- <comando>`.\n"
            )
            (rules_dir / "github-token-manager.mdc").write_text(mdc, encoding="utf-8")

    return {
        "agent": agent,
        "format": spec["format"],
        "install_dir": str(install_dir),
        "launcher": launcher,
        "installed": True,
    }


def uninstall_agent_integration(
    agent: str,
    home: Path | None = None,
    custom_dir: str | None = None,
) -> dict:
    """Elimina el plugin o skill instalado para el agente indicado."""
    root_home = home or Path.home()
    spec = _agent_spec(agent, root_home)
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
