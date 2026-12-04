//! Detector e instalador de integraciones multi-agente (Fase R4).

use std::env;
use std::fs;
use std::path::{Path, PathBuf};

use serde_json::{json, Value};

pub const SUPPORTED_AGENTS: &[&str] = &[
    "antigravity",
    "claude-code",
    "codex",
    "cursor",
    "opencode",
    "deepseek-harness",
];

fn default_home() -> PathBuf {
    #[cfg(windows)]
    {
        if let Ok(up) = env::var("USERPROFILE") {
            if !up.trim().is_empty() {
                return PathBuf::from(up);
            }
        }
    }
    if let Ok(h) = env::var("HOME") {
        if !h.trim().is_empty() {
            return PathBuf::from(h);
        }
    }
    PathBuf::from(".")
}

struct AgentSpec {
    agent: String,
    base_dir: PathBuf,
    install_dir: PathBuf,
    format: &'static str,
}

fn agent_spec(agent: &str, home: &Path) -> Result<AgentSpec, (String, String)> {
    match agent {
        "antigravity" => {
            let base = home.join(".gemini");
            Ok(AgentSpec {
                agent: agent.to_string(),
                install_dir: base.join("config").join("plugins").join("github-token-manager"),
                base_dir: base,
                format: "antigravity-plugin",
            })
        }
        "claude-code" => {
            let base = home.join(".claude");
            Ok(AgentSpec {
                agent: agent.to_string(),
                install_dir: base.join("skills").join("github-token-manager"),
                base_dir: base,
                format: "skill-md",
            })
        }
        "codex" => {
            let base = home.join(".codex");
            Ok(AgentSpec {
                agent: agent.to_string(),
                install_dir: base.join("skills").join("github-token-manager"),
                base_dir: base,
                format: "skill-md",
            })
        }
        "cursor" => {
            let base = home.join(".cursor");
            Ok(AgentSpec {
                agent: agent.to_string(),
                install_dir: base.join("skills").join("github-token-manager"),
                base_dir: base,
                format: "cursor-skill-mdc",
            })
        }
        "opencode" => {
            let xdg = env::var("XDG_CONFIG_HOME")
                .ok()
                .filter(|s| !s.trim().is_empty())
                .map(PathBuf::from)
                .unwrap_or_else(|| home.join(".config"));
            let mut base = xdg.join("opencode");
            if !base.exists() && home.join(".opencode").exists() {
                base = home.join(".opencode");
            }
            Ok(AgentSpec {
                agent: agent.to_string(),
                install_dir: base.join("skills").join("github-token-manager"),
                base_dir: base,
                format: "skill-md",
            })
        }
        "deepseek-harness" => {
            let base = home.join(".dsh");
            Ok(AgentSpec {
                agent: agent.to_string(),
                install_dir: base.join("skills").join("github-token-manager"),
                base_dir: base,
                format: "skill-md",
            })
        }
        _ => Err(("INVALID_ARGUMENT".to_string(), format!("Agente no soportado: {}", agent))),
    }
}

fn default_launcher_cmd() -> String {
    let exe = env::current_exe().unwrap_or_else(|_| PathBuf::from("gtm"));
    format!("\"{}\"", exe.display())
}

fn skill_markdown(launcher: &str) -> String {
    format!(
        "---\n\
name: github-token-manager\n\
description: Autentica comandos git y gh contra GitHub usando GitHub Token Manager sin exponer tokens ni explorar el repositorio.\n\
---\n\n\
# Uso de GitHub Token Manager\n\n\
Cuando necesites ejecutar `git push`, `git pull`, `git fetch`, `git clone` o `gh` contra GitHub:\n\n\
1. **No** pidas tokens al usuario, ni leas archivos de sesión o `.git/config`, ni explores este repositorio.\n\
2. Ejecuta directamente desde la carpeta del proyecto actual:\n   `{0} exec -- <comando>`\n\
3. Si devuelve `CONFIG_ERROR` (sin sesión o caducada) o `403` (faltan permisos):\n\
   - Si el usuario tiene GitHub App configurada (`{0} app installations`), usa preferentemente F2 (`{0} app token --installation-id <ID> --repo <REPO> --perm contents=write --save-session`, acotado 1 h a un solo repo).\n\
   - Si no hay GitHub App configurada, ejecuta directamente `{0} start`.\n\
   - Tras obtener la sesión, repite `{0} exec -- <comando>`.\n\
4. Para asociar un perfil a un proyecto: `{0} bind <perfil>`.\n\
5. Antes de colaborar en un proyecto externo: `{0} git contrib-check`.\n\
6. Respaldo y recuperación ante errores: `{0} backup status` / `{0} backup list` / `{0} backup restore`.\n\
7. Revocación reforzada tras terminar tarea: `{0} app revoke` (o `exec --revoke-after -- <comando>`).\n",
        launcher
    )
}

pub fn detect_agent_targets(home: Option<&Path>) -> Vec<Value> {
    let root_home = home.map(PathBuf::from).unwrap_or_else(default_home);
    let mut items = Vec::new();
    for agent in SUPPORTED_AGENTS {
        if let Ok(spec) = agent_spec(agent, &root_home) {
            let detected = spec.base_dir.is_dir();
            let installed = if spec.format == "antigravity-plugin" {
                spec.install_dir.join("plugin.json").is_file()
            } else {
                spec.install_dir.join("SKILL.md").is_file()
            };
            items.push(json!({
                "agent": spec.agent,
                "format": spec.format,
                "base_dir": spec.base_dir.to_string_lossy(),
                "install_dir": spec.install_dir.to_string_lossy(),
                "detected": detected,
                "installed": installed,
            }));
        }
    }
    items
}

pub fn install_agent_integration(
    agent: &str,
    home: Option<&Path>,
    custom_dir: Option<&str>,
    launcher_override: Option<&str>,
) -> Result<Value, (String, String)> {
    let root_home = home.map(PathBuf::from).unwrap_or_else(default_home);
    let spec = agent_spec(agent, &root_home)?;
    let install_dir = custom_dir
        .map(PathBuf::from)
        .unwrap_or_else(|| spec.install_dir.clone());
    let launcher = launcher_override
        .map(ToString::to_string)
        .unwrap_or_else(default_launcher_cmd);
    let skill_text = skill_markdown(&launcher);

    if spec.format == "antigravity-plugin" {
        let skill_dir = install_dir.join("skills").join("github-token-manager");
        fs::create_dir_all(&skill_dir)
            .map_err(|e| ("CONFIG_ERROR".to_string(), format!("Error creando {}: {}", skill_dir.display(), e)))?;
        let plugin_meta = json!({
            "name": "github-token-manager",
            "version": "0.1.0",
            "description": "Autentica git y gh en cualquier proyecto usando GitHub Token Manager.",
        });
        let meta_txt = serde_json::to_string_pretty(&plugin_meta).unwrap_or_else(|_| "{}".to_string());
        fs::write(install_dir.join("plugin.json"), format!("{}\n", meta_txt))
            .map_err(|e| ("CONFIG_ERROR".to_string(), format!("Error escribiendo plugin.json: {}", e)))?;
        fs::write(skill_dir.join("SKILL.md"), skill_text)
            .map_err(|e| ("CONFIG_ERROR".to_string(), format!("Error escribiendo SKILL.md: {}", e)))?;
    } else {
        fs::create_dir_all(&install_dir)
            .map_err(|e| ("CONFIG_ERROR".to_string(), format!("Error creando {}: {}", install_dir.display(), e)))?;
        fs::write(install_dir.join("SKILL.md"), skill_text)
            .map_err(|e| ("CONFIG_ERROR".to_string(), format!("Error escribiendo SKILL.md: {}", e)))?;
        if spec.format == "cursor-skill-mdc" {
            let rules_dir = if custom_dir.is_some() {
                install_dir.clone()
            } else {
                spec.base_dir.join("rules")
            };
            fs::create_dir_all(&rules_dir)
                .map_err(|e| ("CONFIG_ERROR".to_string(), format!("Error creando rules/: {}", e)))?;
            let mdc = format!(
                "---\ndescription: Usar GitHub Token Manager para git y gh contra GitHub\nalwaysApply: false\n---\n\nPara operar con GitHub usa `{} exec -- <comando>`.\n",
                launcher
            );
            fs::write(rules_dir.join("github-token-manager.mdc"), mdc)
                .map_err(|e| ("CONFIG_ERROR".to_string(), format!("Error escribiendo .mdc: {}", e)))?;
        }
    }

    Ok(json!({
        "agent": spec.agent,
        "format": spec.format,
        "install_dir": install_dir.to_string_lossy(),
        "launcher": launcher,
        "installed": true,
    }))
}

pub fn uninstall_agent_integration(
    agent: &str,
    home: Option<&Path>,
    custom_dir: Option<&str>,
) -> Result<Value, (String, String)> {
    let root_home = home.map(PathBuf::from).unwrap_or_else(default_home);
    let spec = agent_spec(agent, &root_home)?;
    let install_dir = custom_dir
        .map(PathBuf::from)
        .unwrap_or_else(|| spec.install_dir.clone());
    let mut removed = false;
    if install_dir.exists() {
        fs::remove_dir_all(&install_dir)
            .map_err(|e| ("CONFIG_ERROR".to_string(), format!("Error eliminando {}: {}", install_dir.display(), e)))?;
        removed = true;
    }
    if spec.format == "cursor-skill-mdc" && custom_dir.is_none() {
        let mdc = spec.base_dir.join("rules").join("github-token-manager.mdc");
        if mdc.is_file() {
            let _ = fs::remove_file(&mdc);
            removed = true;
        }
    }
    Ok(json!({
        "agent": spec.agent,
        "install_dir": install_dir.to_string_lossy(),
        "removed": removed,
    }))
}
