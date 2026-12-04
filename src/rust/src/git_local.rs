//! Comprobación, configuración y política de contribución (DCO/CLA) de Git local (Fase R4).

use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

use serde_json::{json, Value};

use crate::backup::canonical_clean;

fn git_output(args: &[&str], cwd: Option<&Path>) -> (bool, String) {
    let mut cmd = Command::new("git");
    cmd.args(args);
    if let Some(dir) = cwd {
        cmd.current_dir(dir);
    }
    match cmd.output() {
        Ok(out) => (out.status.success(), String::from_utf8_lossy(&out.stdout).trim().to_string()),
        Err(_) => (false, String::new()),
    }
}

pub fn check_git_installation() -> Value {
    let (ok_ver, ver) = git_output(&["--version"], None);
    let (ok_name, name) = if ok_ver { git_output(&["config", "user.name"], None) } else { (false, String::new()) };
    let (ok_email, email) = if ok_ver { git_output(&["config", "user.email"], None) } else { (false, String::new()) };
    let user_name = if ok_name && !name.is_empty() { Some(name) } else { None };
    let user_email = if ok_email && !email.is_empty() { Some(email) } else { None };
    json!({
        "installed": ok_ver,
        "version": if ok_ver { Some(ver) } else { None },
        "configured": user_name.is_some() && user_email.is_some(),
        "user_name": user_name,
        "user_email": user_email,
    })
}

pub fn configure_git_identity(
    name: &str,
    email: &str,
    scope: &str,
    repo_dir: Option<&str>,
    signoff: Option<bool>,
) -> Result<Value, (String, String)> {
    if scope != "local" && scope != "global" {
        return Err(("INVALID_ARGUMENT".to_string(), "El ámbito debe ser 'local' o 'global'".to_string()));
    }
    let clean_name = name.trim();
    let clean_email = email.trim();
    if clean_name.is_empty() || clean_email.is_empty() {
        return Err(("INVALID_ARGUMENT".to_string(), "Debes indicar nombre y correo para configurar Git".to_string()));
    }
    let flag = if scope == "local" { "--local" } else { "--global" };
    let cwd_buf = if scope == "local" {
        repo_dir.map(|d| canonical_clean(Path::new(d)))
    } else {
        None
    };
    let cwd = cwd_buf.as_deref();
    let (ok1, _) = git_output(&["config", flag, "user.name", clean_name], cwd);
    let (ok2, _) = git_output(&["config", flag, "user.email", clean_email], cwd);
    if !ok1 || !ok2 {
        return Err(("CONFIG_ERROR".to_string(), "No se pudo guardar la configuración de Git en el ámbito indicado".to_string()));
    }
    match signoff {
        Some(true) => {
            let _ = git_output(&["config", flag, "format.signoff", "true"], cwd);
        }
        Some(false) => {
            let _ = git_output(&["config", flag, "--unset", "format.signoff"], cwd);
        }
        None => {}
    }
    Ok(json!({
        "configured": true,
        "scope": scope,
        "user_name": clean_name,
        "user_email": clean_email,
        "signoff": signoff,
    }))
}

pub fn check_contribution_policy(repo_dir: Option<&str>) -> Value {
    let base = repo_dir
        .map(PathBuf::from)
        .unwrap_or_else(|| env::current_dir().unwrap_or_else(|_| PathBuf::from(".")));
    let root = canonical_clean(&base);
    let mut dco_detected = root.join(".github").join("dco.yml").is_file();
    let mut cla_detected = root.join(".github").join("cla.yml").is_file() || root.join(".cla").is_file();

    for rel in ["CONTRIBUTING.md", ".github/CONTRIBUTING.md", ".github/PULL_REQUEST_TEMPLATE.md"] {
        let cand = root.join(rel);
        if cand.is_file() {
            if let Ok(text) = fs::read_to_string(&cand) {
                let lower = text.to_ascii_lowercase();
                if lower.contains("developer certificate of origin") || lower.contains("signed-off-by") || lower.contains(" dco") {
                    dco_detected = true;
                }
                if lower.contains("contributor license agreement") || lower.contains("cla-assistant") || lower.contains("cla ") {
                    cla_detected = true;
                }
            }
        }
    }

    let (ok_log, log_out) = git_output(&["log", "-n", "5", "--format=%B"], Some(&root));
    if ok_log && log_out.to_ascii_lowercase().contains("signed-off-by:") {
        dco_detected = true;
    }
    let (_, so_out) = git_output(&["config", "format.signoff"], Some(&root));
    let signoff_enabled = so_out.eq_ignore_ascii_case("true");
    let (_, un) = git_output(&["config", "user.name"], Some(&root));
    let (_, ue) = git_output(&["config", "user.email"], Some(&root));
    let identity_configured = !un.is_empty() && !ue.is_empty();

    let mut recommendation = "Listo para contribuir normalmente.";
    if cla_detected {
        recommendation = "Se detectó un CLA: el usuario debe firmarlo personalmente antes de abrir PR.";
    } else if dco_detected && !signoff_enabled {
        recommendation = "Se detectó DCO: usa 'git commit -s' o activa 'gtm git configure --signoff on'.";
    }

    json!({
        "repo_dir": root.to_string_lossy(),
        "dco_detected": dco_detected,
        "cla_detected": cla_detected,
        "signoff_enabled": signoff_enabled,
        "identity_configured": identity_configured,
        "recommendation": recommendation,
    })
}
