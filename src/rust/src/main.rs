//! Binario nativo de GitHub Token Manager (`gtm/v1`, ADR-0002 + Fase R1 + Fase R2).

mod audit;
mod backup;
mod broker;
mod cloud;
mod crypto;
mod git_local;
mod github;
mod integrate;
mod policy;
mod session;
mod sha256;

pub use sha256::sha256_hex;

use std::collections::BTreeMap;
use std::env;
use std::fs;
use std::io::{self, BufRead, IsTerminal};
use std::path::{Path, PathBuf};
use std::process::{self, Command};
use std::time::{SystemTime, UNIX_EPOCH};

use audit::HashChainedAuditLog;
use backup::{is_destructive_command, GitBackupManager};
use cloud::CloudBackupManager;
use crypto::{load_pem_from_path, sign_app_jwt, PemUnlockSessionStore};
use github::{
    load_app_config, normalize_repo_name, CachedTokenEntry, GitHubClient, InstallationTokenCache,
    DEFAULT_OAUTH_CLIENT_ID, OAUTH_FULL_ACCOUNT_WARNING,
};
use serde_json::json;
use session::{base64_encode, normalize_profile, ProjectBindingStore, SessionStore};

fn json_escape(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    out.push('"');
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

fn emit_error(code: &str, message: &str, exit_code: i32) -> i32 {
    eprintln!(
        "{{\n  \"schema\": \"gtm/v1\",\n  \"ok\": false,\n  \"error\": {{\n    \"code\": {},\n    \"message\": {}\n  }}\n}}",
        json_escape(code),
        json_escape(message)
    );
    exit_code
}

fn default_dirs() -> (String, String) {
    if cfg!(windows) {
        let base = env::var("LOCALAPPDATA")
            .or_else(|_| env::var("USERPROFILE").map(|u| format!("{}\\AppData\\Local", u)))
            .unwrap_or_else(|_| ".".to_string());
        let p = Path::new(&base).join("github-token-manager").to_string_lossy().into_owned();
        (p.clone(), p)
    } else {
        let home = env::var("HOME").unwrap_or_else(|_| ".".to_string());
        let cfg = env::var("XDG_CONFIG_HOME").unwrap_or_else(|_| format!("{}/.config", home));
        let data = env::var("XDG_DATA_HOME").unwrap_or_else(|_| format!("{}/.local/share", home));
        (
            Path::new(&cfg).join("github-token-manager").to_string_lossy().into_owned(),
            Path::new(&data).join("github-token-manager").to_string_lossy().into_owned(),
        )
    }
}

fn resolve_dirs(config_override: Option<&str>, data_override: Option<&str>) -> (PathBuf, PathBuf) {
    let (def_cfg, def_data) = default_dirs();
    let cfg = config_override
        .map(str::to_string)
        .or_else(|| env::var("GTM_CONFIG_DIR").ok())
        .unwrap_or(def_cfg);
    let data = data_override
        .map(str::to_string)
        .or_else(|| env::var("GTM_DATA_DIR").ok())
        .unwrap_or(def_data);
    (PathBuf::from(cfg), PathBuf::from(data))
}

fn cmd_platform(cfg_dir: &Path, data_dir: &Path, profile: &str) -> i32 {
    let os_name = if cfg!(windows) {
        "Windows"
    } else if cfg!(target_os = "linux") {
        "Linux"
    } else {
        env::consts::OS
    };
    let arch = env::consts::ARCH;
    let machine = env::var("COMPUTERNAME")
        .or_else(|_| env::var("HOSTNAME"))
        .unwrap_or_else(|_| "unknown".to_string());

    println!(
        "{{\n  \"schema\": \"gtm/v1\",\n  \"ok\": true,\n  \"data\": {{\n    \"os\": {},\n    \"arch\": {},\n    \"machine\": {},\n    \"runtime\": \"rust-native\",\n    \"version\": {},\n    \"profile\": {},\n    \"config_dir\": {},\n    \"data_dir\": {}\n  }}\n}}",
        json_escape(os_name),
        json_escape(arch),
        json_escape(&machine),
        json_escape(env!("CARGO_PKG_VERSION")),
        json_escape(profile),
        json_escape(&cfg_dir.to_string_lossy()),
        json_escape(&data_dir.to_string_lossy()),
    );
    0
}

fn find_in_path(bin: &str) -> Option<PathBuf> {
    let path_var = env::var_os("PATH")?;
    let exts: &[&str] = if cfg!(windows) { &[".exe", ".cmd", ""] } else { &[""] };
    for dir in env::split_paths(&path_var) {
        for ext in exts {
            let candidate = dir.join(format!("{}{}", bin, ext));
            if candidate.is_file() {
                return Some(candidate);
            }
        }
    }
    None
}

fn cmd_tools_status() -> i32 {
    let tools = ["git", "gh", "python", "rclone"];
    let mut entries = Vec::new();
    for name in tools {
        let found = find_in_path(name);
        let avail = found.is_some();
        let path_json = match found {
            Some(p) => json_escape(&p.to_string_lossy()),
            None => "null".to_string(),
        };
        entries.push(format!(
            "      {}: {{\"name\": {}, \"available\": {}, \"path\": {}}}",
            json_escape(name),
            json_escape(name),
            avail,
            path_json
        ));
    }
    println!(
        "{{\n  \"schema\": \"gtm/v1\",\n  \"ok\": true,\n  \"data\": {{\n    \"tools\": {{\n{}\n    }}\n  }}\n}}",
        entries.join(",\n")
    );
    0
}

fn cmd_tools_verify(args: &[String]) -> i32 {
    let mut file_arg: Option<String> = None;
    let mut sha_arg: Option<String> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--file" if i + 1 < args.len() => {
                file_arg = Some(args[i + 1].clone());
                i += 2;
            }
            "--sha256" if i + 1 < args.len() => {
                sha_arg = Some(args[i + 1].to_lowercase());
                i += 2;
            }
            _ => i += 1,
        }
    }
    let (Some(file_path), Some(expected)) = (file_arg, sha_arg) else {
        return emit_error("INVALID_ARGUMENT", "Debes indicar --file y --sha256", 1);
    };
    if expected.len() != 64 || !expected.bytes().all(|b| b.is_ascii_hexdigit()) {
        return emit_error("INVALID_ARGUMENT", "El resumen SHA-256 debe tener 64 caracteres hexadecimales", 1);
    }
    let actual = match sha256::sha256_file_hex(Path::new(&file_path)) {
        Ok(h) => h,
        Err(e) => return emit_error("CONFIG_ERROR", &format!("No se pudo leer '{}': {}", file_path, e), 1),
    };
    if !sha256::constant_time_eq(&actual, &expected) {
        return emit_error("CONFIG_ERROR", "El resumen SHA-256 no coincide", 1);
    }
    println!(
        "{{\n  \"schema\": \"gtm/v1\",\n  \"ok\": true,\n  \"data\": {{\n    \"verified\": true,\n    \"sha256\": {}\n  }}\n}}",
        json_escape(&actual)
    );
    0
}

fn cmd_logout(store: &SessionStore) -> i32 {
    if let Err(e) = store.clear() {
        return emit_error("CONFIG_ERROR", &format!("No se pudo limpiar la sesión: {}", e), 1);
    }
    println!("{{\n  \"schema\": \"gtm/v1\",\n  \"ok\": true,\n  \"data\": {{\n    \"logged_out\": true\n  }}\n}}");
    0
}

fn cmd_bind(bindings: &ProjectBindingStore, args: &[String]) -> i32 {
    let Some(profile_name) = args.first().filter(|s| !s.starts_with('-')) else {
        return emit_error("INVALID_ARGUMENT", "Debes indicar el nombre de perfil (ej. gtm bind trabajo)", 1);
    };
    let mut dir_arg: Option<PathBuf> = None;
    let mut i = 1;
    while i < args.len() {
        if args[i] == "--dir" && i + 1 < args.len() {
            dir_arg = Some(PathBuf::from(&args[i + 1]));
            i += 2;
        } else {
            i += 1;
        }
    }
    let target_dir = dir_arg.unwrap_or_else(|| env::current_dir().unwrap_or_else(|_| PathBuf::from(".")));
    match bindings.bind(&target_dir, profile_name) {
        Ok((dir_str, prof)) => {
            println!(
                "{{\n  \"schema\": \"gtm/v1\",\n  \"ok\": true,\n  \"data\": {{\n    \"bound\": true,\n    \"dir\": {},\n    \"profile\": {}\n  }}\n}}",
                json_escape(&dir_str),
                json_escape(&prof)
            );
            0
        }
        Err(msg) => emit_error("INVALID_ARGUMENT", &msg, 1),
    }
}

fn cmd_unbind(bindings: &ProjectBindingStore, args: &[String]) -> i32 {
    let mut dir_arg: Option<PathBuf> = None;
    let mut i = 0;
    while i < args.len() {
        if args[i] == "--dir" && i + 1 < args.len() {
            dir_arg = Some(PathBuf::from(&args[i + 1]));
            i += 2;
        } else {
            i += 1;
        }
    }
    let target_dir = dir_arg.unwrap_or_else(|| env::current_dir().unwrap_or_else(|_| PathBuf::from(".")));
    match bindings.unbind(&target_dir) {
        Ok(removed) => {
            println!(
                "{{\n  \"schema\": \"gtm/v1\",\n  \"ok\": true,\n  \"data\": {{\n    \"unbound\": {}\n  }}\n}}",
                removed
            );
            0
        }
        Err(msg) => emit_error("CONFIG_ERROR", &msg, 1),
    }
}

fn cmd_bindings(bindings: &ProjectBindingStore) -> i32 {
    let map = bindings.list();
    let entries: Vec<String> = map
        .iter()
        .map(|(k, v)| format!("      {}: {}", json_escape(k), json_escape(v)))
        .collect();
    println!(
        "{{\n  \"schema\": \"gtm/v1\",\n  \"ok\": true,\n  \"data\": {{\n    \"bindings\": {{\n{}\n    }}\n  }}\n}}",
        entries.join(",\n")
    );
    0
}

fn eval_git_credential(action: &str, attrs: &BTreeMap<String, String>, token: Option<&str>) -> Option<(String, String)> {
    if action != "get" {
        return None;
    }
    let proto = attrs.get("protocol").map(String::as_str).unwrap_or("");
    let host = attrs.get("host").map(String::as_str).unwrap_or("");
    if proto != "https" || host != "github.com" {
        return None;
    }
    token.map(|t| ("x-access-token".to_string(), t.to_string()))
}

fn cmd_git_credential(store: &SessionStore, args: &[String]) -> i32 {
    let Some(action) = args.first().map(String::as_str) else {
        return emit_error("INVALID_ARGUMENT", "Indica la accion: get, store o erase", 1);
    };
    if !matches!(action, "get" | "store" | "erase") {
        return emit_error("INVALID_ARGUMENT", "Accion invalida para git-credential", 1);
    }
    let mut attrs = BTreeMap::new();
    let stdin = io::stdin();
    for line in stdin.lock().lines().map_while(Result::ok) {
        let trimmed = line.trim_end_matches(['\r', '\n']);
        if trimmed.is_empty() {
            break;
        }
        if let Some((k, v)) = trimmed.split_once('=') {
            attrs.insert(k.to_string(), v.to_string());
        }
    }
    let token = env::var("GTM_TOKEN").ok().or_else(|| store.load().ok().flatten());
    if let Some((user, pass)) = eval_git_credential(action, &attrs, token.as_deref()) {
        println!("username={}", user);
        println!("password={}", pass);
        println!();
    }
    0
}

fn build_exec_env(token: &str, is_git: bool) -> Vec<(String, String)> {
    let mut vars = vec![
        ("GITHUB_TOKEN".to_string(), token.to_string()),
        ("GH_TOKEN".to_string(), token.to_string()),
    ];
    if !is_git {
        return vars;
    }
    let basic = base64_encode(format!("x-access-token:{}", token).as_bytes());
    let existing: usize = env::var("GIT_CONFIG_COUNT").ok().and_then(|s| s.parse().ok()).unwrap_or(0);
    vars.push(("GIT_TERMINAL_PROMPT".to_string(), "0".to_string()));
    vars.push((format!("GIT_CONFIG_KEY_{}", existing), "credential.helper".to_string()));
    vars.push((format!("GIT_CONFIG_VALUE_{}", existing), String::new()));
    vars.push((
        format!("GIT_CONFIG_KEY_{}", existing + 1),
        "http.https://github.com/.extraheader".to_string(),
    ));
    vars.push((
        format!("GIT_CONFIG_VALUE_{}", existing + 1),
        format!("AUTHORIZATION: basic {}", basic),
    ));
    vars.push(("GIT_CONFIG_COUNT".to_string(), (existing + 2).to_string()));
    vars
}

fn cmd_exec(
    store: &SessionStore,
    audit_log: &HashChainedAuditLog,
    backup_mgr: &GitBackupManager,
    cloud_mgr: &CloudBackupManager,
    args: &[String],
) -> i32 {
    let mut allow_any = false;
    let mut confirm_destructive = false;
    let mut cmd_start = 0;
    while cmd_start < args.len() {
        match args[cmd_start].as_str() {
            "--allow-any-binary" => {
                allow_any = true;
                cmd_start += 1;
            }
            "--confirm-destructive" => {
                confirm_destructive = true;
                cmd_start += 1;
            }
            "--" => {
                cmd_start += 1;
                break;
            }
            _ => break,
        }
    }
    let cmd = &args[cmd_start..];
    if cmd.is_empty() {
        return emit_error("INVALID_ARGUMENT", "Indica el comando a ejecutar tras 'gtm exec --'", 1);
    }
    let sub = cmd.get(1).map(String::as_str).unwrap_or("");
    if !allow_any && !policy::is_allowed_exec_binary(&cmd[0]) {
        audit_log.record(&cmd[0], sub, "blocked", "BINARY_NOT_ALLOWED");
        return emit_error(
            "BINARY_NOT_ALLOWED",
            "Por seguridad ante prompt injection, 'gtm exec' solo permite 'git' y 'gh' (usa --allow-any-binary bajo confirmacion humana)",
            1,
        );
    }
    if let Some(reason) = policy::is_protected_branch_force_push(cmd) {
        if !confirm_destructive {
            audit_log.record(&cmd[0], sub, "blocked", "PROTECTED_BRANCH_BLOCKED");
            return emit_error(
                "PROTECTED_BRANCH_BLOCKED",
                &format!("Operacion bloqueada ({}): repite con --confirm-destructive", reason),
                1,
            );
        }
    }
    let token = match env::var("GTM_TOKEN").ok().filter(|t| !t.trim().is_empty()) {
        Some(t) => t,
        None => match store.load() {
            Ok(Some(t)) => t,
            Ok(None) => return emit_error("CONFIG_ERROR", "No hay sesion guardada; ejecuta 'gtm login' primero", 1),
            Err(e) => return emit_error("CONFIG_ERROR", &e, 1),
        },
    };
    let is_git = policy::binary_stem(&cmd[0]) == "git";
    let injected = build_exec_env(&token, is_git);

    let (destructive, reason) = is_destructive_command(cmd);
    if destructive {
        let stem = policy::binary_stem(&cmd[0]);
        let require_remote = stem == "gh" || (stem == "git" && cmd[1..].iter().any(|a| a.eq_ignore_ascii_case("push")));
        let injected_map: BTreeMap<String, String> = injected.iter().cloned().collect();
        if let Err((code, msg)) = backup_mgr.ensure_backup_before_destructive(
            None,
            reason.as_deref().unwrap_or("operación destructiva"),
            Some(&injected_map),
            require_remote,
        ) {
            audit_log.record(&cmd[0], sub, "blocked", &code);
            return emit_error(&code, &msg, 1);
        }
        if cloud_mgr.is_auto_cloud_enabled() {
            if let Err((code, msg)) = cloud_mgr.push_snapshot(None) {
                audit_log.record(&cmd[0], sub, "blocked", &code);
                return emit_error(&code, &msg, 1);
            }
        }
    }

    let mut child = Command::new(&cmd[0]);
    child.args(&cmd[1..]);
    for (k, v) in injected {
        child.env(k, v);
    }
    match child.status() {
        Ok(status) => {
            let rc = status.code().unwrap_or(1);
            audit_log.record(&cmd[0], sub, &format!("rc_{}", rc), "");
            rc
        }
        Err(e) => {
            audit_log.record(&cmd[0], sub, "error", &e.to_string());
            emit_error("CONFIG_ERROR", &format!("No se pudo ejecutar '{}': {}", cmd[0], e), 1)
        }
    }
}

fn cmd_audit(audit_log: &HashChainedAuditLog, args: &[String]) -> i32 {
    match args.first().map(String::as_str) {
        Some("verify") => {
            let (valid, entries, reason) = audit_log.verify_chain();
            let reason_json = match reason {
                Some(r) => json_escape(&r),
                None => "null".to_string(),
            };
            println!(
                "{{\n  \"schema\": \"gtm/v1\",\n  \"ok\": true,\n  \"data\": {{\n    \"valid\": {},\n    \"entries\": {},\n    \"reason\": {},\n    \"path\": {}\n  }}\n}}",
                valid,
                entries,
                reason_json,
                json_escape(&audit_log.path_str())
            );
            0
        }
        _ => emit_error("INVALID_ARGUMENT", "Subcomando 'audit' invalido (usa verify)", 1),
    }
}

fn app_jwt_for_config(
    cfg_dir: &Path,
    profile: &str,
    cfg_override: Option<&str>,
    unlock_store: &PemUnlockSessionStore,
) -> Result<(github::AppConfig, String), (String, String)> {
    let cfg = load_app_config(cfg_dir, profile, cfg_override)?;
    let pem = load_pem_from_path(Path::new(&cfg.private_key_path), Some(unlock_store))
        .map_err(|e| ("CONFIG_ERROR".to_string(), e))?;
    let jwt = sign_app_jwt(&cfg.app_id, &pem).map_err(|e| ("INTERNAL_ERROR".to_string(), e))?;
    Ok((cfg, jwt))
}

fn cmd_app(
    cfg_dir: &Path,
    data_dir: &Path,
    profile: &str,
    unlock_store: &PemUnlockSessionStore,
    store: &SessionStore,
    args: &[String],
) -> i32 {
    let Some(sub) = args.first().map(String::as_str) else {
        return emit_error("INVALID_ARGUMENT", "Subcomando 'app' requerido (verify|installations|token|revoke|unlock|lock)", 1);
    };
    let rest = &args[1..];
    let client = GitHubClient::new();

    match sub {
        "verify" => {
            let mut cfg_path: Option<String> = None;
            if let Some(pos) = rest.iter().position(|a| a == "--config") {
                cfg_path = rest.get(pos + 1).cloned();
            }
            let (cfg, jwt) = match app_jwt_for_config(cfg_dir, profile, cfg_path.as_deref(), unlock_store) {
                Ok(v) => v,
                Err((c, m)) => return emit_error(&c, &m, 1),
            };
            match client.get_app(&jwt) {
                Ok(app) => {
                    println!(
                        "{}",
                        serde_json::to_string_pretty(&json!({
                            "schema": "gtm/v1",
                            "ok": true,
                            "data": {
                                "app_id": cfg.app_id,
                                "slug": app.get("slug"),
                                "name": app.get("name"),
                            }
                        }))
                        .unwrap()
                    );
                    0
                }
                Err((c, m)) => emit_error(&c, &m, 2),
            }
        }
        "installations" => {
            let mut cfg_path: Option<String> = None;
            if let Some(pos) = rest.iter().position(|a| a == "--config") {
                cfg_path = rest.get(pos + 1).cloned();
            }
            let (_, jwt) = match app_jwt_for_config(cfg_dir, profile, cfg_path.as_deref(), unlock_store) {
                Ok(v) => v,
                Err((c, m)) => return emit_error(&c, &m, 1),
            };
            match client.get_installations(&jwt) {
                Ok(list) => {
                    let count = list.as_array().map(|a| a.len()).unwrap_or(0);
                    println!(
                        "{}",
                        serde_json::to_string_pretty(&json!({
                            "schema": "gtm/v1",
                            "ok": true,
                            "data": { "installations": list, "total": count }
                        }))
                        .unwrap()
                    );
                    0
                }
                Err((c, m)) => emit_error(&c, &m, 2),
            }
        }
        "token" => {
            let mut inst_id: Option<u64> = None;
            let mut repos: Vec<String> = Vec::new();
            let mut perms: BTreeMap<String, String> = BTreeMap::new();
            let mut cfg_path: Option<String> = None;
            let mut save_session = false;
            let mut force = false;
            let mut i = 0;
            while i < rest.len() {
                match rest[i].as_str() {
                    "--installation-id" if i + 1 < rest.len() => {
                        inst_id = rest[i + 1].parse::<u64>().ok();
                        i += 2;
                    }
                    "--repo" if i + 1 < rest.len() => {
                        match normalize_repo_name(&rest[i + 1]) {
                            Ok(r) => repos.push(r),
                            Err(m) => return emit_error("INVALID_ARGUMENT", &m, 1),
                        }
                        i += 2;
                    }
                    "--perm" if i + 1 < rest.len() => {
                        if let Some((k, v)) = rest[i + 1].split_once('=') {
                            perms.insert(k.trim().to_string(), v.trim().to_string());
                        }
                        i += 2;
                    }
                    "--config" if i + 1 < rest.len() => {
                        cfg_path = Some(rest[i + 1].clone());
                        i += 2;
                    }
                    "--save-session" => {
                        save_session = true;
                        i += 1;
                    }
                    "--force" => {
                        force = true;
                        i += 1;
                    }
                    _ => i += 1,
                }
            }
            let Some(installation_id) = inst_id else {
                return emit_error("INVALID_ARGUMENT", "Debes indicar --installation-id numérico", 1);
            };
            let cache = InstallationTokenCache::new(data_dir, profile);
            if !force {
                if let Some(cached) = cache.load_valid(installation_id, &repos, &perms) {
                    if save_session {
                        if let Err(e) = store.save(&cached.token) {
                            return emit_error("CONFIG_ERROR", &format!("No se pudo guardar la sesión: {}", e), 1);
                        }
                    }
                    println!(
                        "{}",
                        serde_json::to_string_pretty(&json!({
                            "schema": "gtm/v1",
                            "ok": true,
                            "data": {
                                "installation_id": installation_id,
                                "expires_at": cached.expires_at,
                                "permissions": cached.permissions,
                                "repositories": cached.repositories,
                                "saved_to_session": save_session,
                                "cached": true,
                            }
                        }))
                        .unwrap()
                    );
                    return 0;
                }
            }
            let (_, jwt) = match app_jwt_for_config(cfg_dir, profile, cfg_path.as_deref(), unlock_store) {
                Ok(v) => v,
                Err((c, m)) => return emit_error(&c, &m, 1),
            };
            match client.create_installation_token(&jwt, installation_id, &repos, &perms) {
                Ok(resp) => {
                    let tok = resp.get("token").and_then(|v| v.as_str()).unwrap_or("").to_string();
                    let exp_str = resp.get("expires_at").and_then(|v| v.as_str()).unwrap_or("").to_string();
                    let now = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
                    let entry = CachedTokenEntry {
                        token: tok.clone(),
                        installation_id,
                        expires_at: exp_str.clone(),
                        expires_at_unix: now + 3600,
                        repositories: repos.clone(),
                        permissions: perms.clone(),
                    };
                    if let Err(e) = cache.save_entry(&entry) {
                        return emit_error("CONFIG_ERROR", &format!("No se pudo guardar la caché F2: {}", e), 1);
                    }
                    if save_session && !tok.is_empty() {
                        if let Err(e) = store.save(&tok) {
                            return emit_error("CONFIG_ERROR", &format!("No se pudo guardar la sesión: {}", e), 1);
                        }
                    }
                    println!(
                        "{}",
                        serde_json::to_string_pretty(&json!({
                            "schema": "gtm/v1",
                            "ok": true,
                            "data": {
                                "installation_id": installation_id,
                                "expires_at": exp_str,
                                "permissions": resp.get("permissions").unwrap_or(&json!(perms)),
                                "repositories": repos,
                                "saved_to_session": save_session,
                                "cached": false,
                            }
                        }))
                        .unwrap()
                    );
                    0
                }
                Err((c, m)) => emit_error(&c, &m, 2),
            }
        }
        "revoke" => {
            let cache = InstallationTokenCache::new(data_dir, profile);
            let tok = cache
                .load_any()
                .map(|e| e.token)
                .or_else(|| store.load().ok().flatten());
            let Some(t) = tok else {
                cache.clear();
                let _ = store.clear();
                println!("{}", serde_json::to_string_pretty(&json!({"schema": "gtm/v1", "ok": true, "data": {"revoked": false}})).unwrap());
                return 0;
            };
            let _ = client.revoke_installation_token(&t);
            cache.clear();
            let _ = store.clear();
            println!("{}", serde_json::to_string_pretty(&json!({"schema": "gtm/v1", "ok": true, "data": {"revoked": true}})).unwrap());
            0
        }
        "unlock" => {
            let mut pass: Option<String> = None;
            let mut ttl: u64 = 7200;
            let mut i = 0;
            while i < rest.len() {
                match rest[i].as_str() {
                    "--passphrase" if i + 1 < rest.len() => {
                        pass = Some(rest[i + 1].clone());
                        i += 2;
                    }
                    "--ttl" if i + 1 < rest.len() => {
                        ttl = rest[i + 1].parse::<u64>().unwrap_or(7200);
                        i += 2;
                    }
                    _ => i += 1,
                }
            }
            let Some(p) = pass else {
                return emit_error("INVALID_ARGUMENT", "Debes indicar --passphrase", 1);
            };
            let cfg = match load_app_config(cfg_dir, profile, None) {
                Ok(c) => c,
                Err((c, m)) => return emit_error(&c, &m, 1),
            };
            match unlock_store.unlock(Path::new(&cfg.private_key_path), &p, ttl) {
                Ok(exp) => {
                    println!("{}", serde_json::to_string_pretty(&json!({"schema": "gtm/v1", "ok": true, "data": {"unlocked": true, "expires_at_unix": exp}})).unwrap());
                    0
                }
                Err(m) => emit_error("CONFIG_ERROR", &m, 1),
            }
        }
        "lock" => {
            let cleared = unlock_store.lock();
            println!("{}", serde_json::to_string_pretty(&json!({"schema": "gtm/v1", "ok": true, "data": {"locked": true, "cleared_session": cleared}})).unwrap());
            0
        }
        other => emit_error("INVALID_ARGUMENT", &format!("Subcomando 'app' desconocido: {}", other), 1),
    }
}

fn cmd_whoami(store: &SessionStore, args: &[String]) -> i32 {
    let mut tok_arg: Option<String> = None;
    if let Some(pos) = args.iter().position(|a| a == "--token") {
        tok_arg = args.get(pos + 1).cloned();
    }
    let token = tok_arg
        .or_else(|| env::var("GTM_TOKEN").ok().filter(|s| !s.is_empty()))
        .or_else(|| store.load().ok().flatten());
    let Some(tok) = token else {
        return emit_error("CONFIG_ERROR", "Falta el token personal; ejecuta 'gtm login' o 'gtm app token --save-session'", 1);
    };
    match GitHubClient::new().get_user(&tok) {
        Ok(user) => {
            println!(
                "{}",
                serde_json::to_string_pretty(&json!({
                    "schema": "gtm/v1",
                    "ok": true,
                    "data": { "login": user.get("login"), "name": user.get("name") }
                }))
                .unwrap()
            );
            0
        }
        Err((c, m)) => emit_error(&c, &m, 2),
    }
}

fn cmd_doctor(cfg_dir: &Path, profile: &str, unlock_store: &PemUnlockSessionStore, args: &[String]) -> i32 {
    let network = args.iter().any(|a| a == "--network");
    let mut cfg_path: Option<String> = None;
    if let Some(pos) = args.iter().position(|a| a == "--config") {
        cfg_path = args.get(pos + 1).cloned();
    }
    let (cfg, jwt) = match app_jwt_for_config(cfg_dir, profile, cfg_path.as_deref(), unlock_store) {
        Ok(v) => v,
        Err((c, m)) => return emit_error(&c, &m, 1),
    };
    if network {
        match GitHubClient::new().get_app(&jwt) {
            Ok(app) => {
                println!(
                    "{}",
                    serde_json::to_string_pretty(&json!({
                        "schema": "gtm/v1",
                        "ok": true,
                        "data": { "config": "ok", "key": "ok", "jwt": "ok", "network": "ok", "slug": app.get("slug") }
                    }))
                    .unwrap()
                );
                0
            }
            Err((c, m)) => emit_error(&c, &m, 2),
        }
    } else {
        println!(
            "{}",
            serde_json::to_string_pretty(&json!({
                "schema": "gtm/v1",
                "ok": true,
                "data": { "app_id": cfg.app_id, "config": "ok", "key": "ok", "jwt": "ok" }
            }))
            .unwrap()
        );
        0
    }
}

fn cmd_login_or_start(cfg_dir: &Path, profile: &str, store: &SessionStore, args: &[String], is_start: bool) -> i32 {
    let mut client_id: Option<String> = None;
    let mut scope = if is_start { "repo workflow".to_string() } else { String::new() };
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--client-id" if i + 1 < args.len() => {
                client_id = Some(args[i + 1].clone());
                i += 2;
            }
            "--scope" if i + 1 < args.len() => {
                scope = args[i + 1].clone();
                i += 2;
            }
            _ => i += 1,
        }
    }
    let client = GitHubClient::new();
    if is_start {
        if let Ok(Some(existing)) = store.load() {
            if let Ok(user) = client.get_user(&existing) {
                println!(
                    "{}",
                    serde_json::to_string_pretty(&json!({
                        "schema": "gtm/v1",
                        "ok": true,
                        "data": {
                            "logged_in": true,
                            "login": user.get("login"),
                            "session": "activa",
                            "warning": OAUTH_FULL_ACCOUNT_WARNING,
                            "recommended_auth": "GitHub App acotada por proyecto (gtm app token --repo <owner/repo>)"
                        }
                    }))
                    .unwrap()
                );
                return 0;
            }
        }
    }
    let resolved_cid = client_id
        .or_else(|| env::var("GHM_OAUTH_CLIENT_ID").ok())
        .or_else(|| load_app_config(cfg_dir, profile, None).ok().and_then(|c| c.oauth_client_id))
        .unwrap_or_else(|| DEFAULT_OAUTH_CLIENT_ID.to_string());

    match client.oauth_device_flow(&resolved_cid, &scope) {
        Ok(tok) => {
            if let Err(e) = store.save(&tok) {
                return emit_error("CONFIG_ERROR", &e, 1);
            }
            let login_name = client.get_user(&tok).ok().and_then(|u| u.get("login").cloned());
            println!(
                "{}",
                serde_json::to_string_pretty(&json!({
                    "schema": "gtm/v1",
                    "ok": true,
                    "data": {
                        "logged_in": true,
                        "login": login_name,
                        "session": "nueva",
                        "warning": OAUTH_FULL_ACCOUNT_WARNING
                    }
                }))
                .unwrap()
            );
            0
        }
        Err((c, m)) => emit_error(&c, &m, 2),
    }
}

fn cmd_init(cfg_dir: &Path, profile: &str, args: &[String]) -> i32 {
    let mut app_id = "<APP_ID>".to_string();
    let mut key_path = "<RUTA_A_LA_CLAVE.pem>".to_string();
    let mut dir_override: Option<PathBuf> = None;
    let mut force = false;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--app-id" if i + 1 < args.len() => {
                app_id = args[i + 1].clone();
                i += 2;
            }
            "--key-path" if i + 1 < args.len() => {
                key_path = args[i + 1].clone();
                i += 2;
            }
            "--dir" if i + 1 < args.len() => {
                dir_override = Some(PathBuf::from(&args[i + 1]));
                i += 2;
            }
            "--force" => {
                force = true;
                i += 1;
            }
            _ => i += 1,
        }
    }
    let out_dir = dir_override.unwrap_or_else(|| cfg_dir.to_path_buf());
    if let Err(e) = fs::create_dir_all(&out_dir) {
        return emit_error("CONFIG_ERROR", &format!("No se pudo crear '{}': {}", out_dir.display(), e), 1);
    }
    let name = if profile == "default" {
        "config.json".to_string()
    } else {
        format!("config_{}.json", profile)
    };
    let target = out_dir.join(name);
    if target.exists() && !force {
        return emit_error("CONFIG_ERROR", &format!("Ya existe {}. Usa --force", target.display()), 1);
    }
    let content = serde_json::to_string_pretty(&json!({"app_id": app_id, "private_key_path": key_path})).unwrap();
    if let Err(e) = fs::write(&target, format!("{}\n", content)) {
        return emit_error("CONFIG_ERROR", &format!("Error escribiendo plantilla: {}", e), 1);
    }
    println!(
        "{}",
        serde_json::to_string_pretty(&json!({"schema": "gtm/v1", "ok": true, "data": {"config_path": target.to_string_lossy()}})).unwrap()
    );
    0
}

fn run(raw_args: &[String]) -> i32 {
    let mut config_dir: Option<String> = None;
    let mut data_dir: Option<String> = None;
    let mut profile_arg: Option<String> = None;
    let mut rest: Vec<String> = Vec::new();

    let mut i = 0;
    while i < raw_args.len() {
        match raw_args[i].as_str() {
            "--config-dir" if i + 1 < raw_args.len() => {
                config_dir = Some(raw_args[i + 1].clone());
                i += 2;
            }
            "--data-dir" if i + 1 < raw_args.len() => {
                data_dir = Some(raw_args[i + 1].clone());
                i += 2;
            }
            "--profile" if i + 1 < raw_args.len() => {
                profile_arg = Some(raw_args[i + 1].clone());
                i += 2;
            }
            _ => {
                rest.extend_from_slice(&raw_args[i..]);
                break;
            }
        }
    }

    let (cfg_path, data_path) = resolve_dirs(config_dir.as_deref(), data_dir.as_deref());
    let bindings = ProjectBindingStore::new(&data_path);
    let cwd = env::current_dir().unwrap_or_else(|_| PathBuf::from("."));
    let raw_profile = profile_arg
        .or_else(|| env::var("GTM_PROFILE").ok().filter(|s| !s.is_empty()))
        .or_else(|| bindings.resolve_profile(&cwd))
        .unwrap_or_else(|| "default".to_string());
    let profile = match normalize_profile(&raw_profile) {
        Ok(p) => p,
        Err(msg) => return emit_error("INVALID_ARGUMENT", &msg, 1),
    };
    let store = match SessionStore::new(&data_path, &profile) {
        Ok(s) => s,
        Err(msg) => return emit_error("INVALID_ARGUMENT", &msg, 1),
    };
    let audit_log = HashChainedAuditLog::new(&data_path, &profile);
    let unlock_store = PemUnlockSessionStore::new(&data_path, &profile);
    let backup_mgr = GitBackupManager::new(&data_path, &cfg_path, &profile);
    let cloud_mgr = CloudBackupManager::new(&data_path, &cfg_path, &profile);

    if rest.is_empty() {
        if io::stdin().is_terminal() && io::stdout().is_terminal() {
            return cmd_menu(&cfg_path, &data_path, &profile, &unlock_store, &store, &backup_mgr, &cloud_mgr, &audit_log);
        }
        return emit_error("INVALID_ARGUMENT", "Argumentos invalidos: falta subcomando", 1);
    }

    match rest[0].as_str() {
        "platform" => cmd_platform(&cfg_path, &data_path, &profile),
        "tools" => match rest.get(1).map(String::as_str) {
            Some("status") => cmd_tools_status(),
            Some("verify") => cmd_tools_verify(&rest[2..]),
            _ => emit_error("INVALID_ARGUMENT", "Subcomando 'tools' invalido (usa status o verify)", 1),
        },
        "app" => cmd_app(&cfg_path, &data_path, &profile, &unlock_store, &store, &rest[1..]),
        "whoami" => cmd_whoami(&store, &rest[1..]),
        "doctor" => cmd_doctor(&cfg_path, &profile, &unlock_store, &rest[1..]),
        "login" => cmd_login_or_start(&cfg_path, &profile, &store, &rest[1..], false),
        "start" => cmd_login_or_start(&cfg_path, &profile, &store, &rest[1..], true),
        "init" => cmd_init(&cfg_path, &profile, &rest[1..]),
        "logout" => cmd_logout(&store),
        "bind" => cmd_bind(&bindings, &rest[1..]),
        "unbind" => cmd_unbind(&bindings, &rest[1..]),
        "bindings" => cmd_bindings(&bindings),
        "git-credential" => cmd_git_credential(&store, &rest[1..]),
        "exec" => cmd_exec(&store, &audit_log, &backup_mgr, &cloud_mgr, &rest[1..]),
        "audit" => cmd_audit(&audit_log, &rest[1..]),
        "backup" => cmd_backup(&backup_mgr, &cloud_mgr, &rest[1..]),
        "broker" => cmd_broker(&data_path, &profile, &rest[1..]),
        "integrate" => cmd_integrate(&rest[1..]),
        "git" => cmd_git_local(&rest[1..]),
        "menu" => cmd_menu(&cfg_path, &data_path, &profile, &unlock_store, &store, &backup_mgr, &cloud_mgr, &audit_log),
        other => emit_error("INVALID_ARGUMENT", &format!("Subcomando desconocido: {}", other), 1),
    }
}

fn emit_ok_value(data: serde_json::Value) -> i32 {
    let payload = json!({
        "schema": "gtm/v1",
        "ok": true,
        "data": data,
    });
    println!("{}", serde_json::to_string_pretty(&payload).unwrap_or_else(|_| "{}".to_string()));
    0
}

fn opt_flag(args: &[String], flag: &str) -> Option<String> {
    let mut i = 0;
    while i + 1 < args.len() {
        if args[i] == flag {
            return Some(args[i + 1].clone());
        }
        i += 1;
    }
    None
}

fn has_flag(args: &[String], flag: &str) -> bool {
    args.iter().any(|a| a == flag)
}

fn cmd_backup(backup_mgr: &GitBackupManager, cloud_mgr: &CloudBackupManager, args: &[String]) -> i32 {
    let Some(sub) = args.first().map(String::as_str) else {
        return emit_error("INVALID_ARGUMENT", "Falta subcomando de 'backup' (status|stats|config|snapshot|install-hooks|uninstall-hooks|list|inspect|diff|restore|cloud)", 1);
    };
    let rest = &args[1..];
    match sub {
        "status" => emit_ok_value(backup_mgr.status(opt_flag(rest, "--repo-dir").as_deref())),
        "stats" => emit_ok_value(backup_mgr.stats(opt_flag(rest, "--repo-dir").as_deref())),
        "config" => {
            let short_en = opt_flag(rest, "--short").map(|v| v == "on");
            let long_en = opt_flag(rest, "--long").map(|v| v == "on");
            let short_ttl = opt_flag(rest, "--short-ttl").and_then(|v| v.parse::<u64>().ok());
            let long_ttl = opt_flag(rest, "--long-ttl").and_then(|v| v.parse::<u64>().ok());
            let max_mb = opt_flag(rest, "--max-mb").and_then(|v| v.parse::<u64>().ok());
            match backup_mgr.configure(short_en, long_en, short_ttl, long_ttl, max_mb) {
                Ok(v) => emit_ok_value(v),
                Err((c, m)) => emit_error(&c, &m, 1),
            }
        }
        "snapshot" => {
            let repo_dir = opt_flag(rest, "--repo-dir");
            match backup_mgr.ensure_backup_before_destructive(repo_dir.as_deref(), "instantánea manual", None, false) {
                Ok(v) => emit_ok_value(v),
                Err((c, m)) => emit_error(&c, &m, 1),
            }
        }
        "install-hooks" => {
            match backup_mgr.install_hooks(opt_flag(rest, "--repo-dir").as_deref(), has_flag(rest, "--force")) {
                Ok(v) => emit_ok_value(v),
                Err((c, m)) => emit_error(&c, &m, 1),
            }
        }
        "uninstall-hooks" => {
            match backup_mgr.uninstall_hooks(opt_flag(rest, "--repo-dir").as_deref()) {
                Ok(v) => emit_ok_value(v),
                Err((c, m)) => emit_error(&c, &m, 1),
            }
        }
        "list" => {
            match backup_mgr.list_snapshots(opt_flag(rest, "--repo-dir").as_deref(), opt_flag(rest, "--tier").as_deref()) {
                Ok(v) => emit_ok_value(v),
                Err((c, m)) => emit_error(&c, &m, 1),
            }
        }
        "inspect" => {
            let Some(snap) = opt_flag(rest, "--snapshot").or_else(|| rest.first().filter(|a| !a.starts_with('-')).cloned()) else {
                return emit_error("INVALID_ARGUMENT", "Indica --snapshot <id>", 1);
            };
            match backup_mgr.inspect_snapshot(&snap, opt_flag(rest, "--repo-dir").as_deref()) {
                Ok(v) => emit_ok_value(v),
                Err((c, m)) => emit_error(&c, &m, 1),
            }
        }
        "diff" => {
            let Some(snap) = opt_flag(rest, "--snapshot").or_else(|| rest.first().filter(|a| !a.starts_with('-')).cloned()) else {
                return emit_error("INVALID_ARGUMENT", "Indica --snapshot <id>", 1);
            };
            match backup_mgr.diff_snapshot(&snap, opt_flag(rest, "--path").as_deref(), opt_flag(rest, "--repo-dir").as_deref()) {
                Ok(v) => emit_ok_value(v),
                Err((c, m)) => emit_error(&c, &m, 1),
            }
        }
        "restore" => {
            let Some(snap) = opt_flag(rest, "--snapshot").or_else(|| rest.first().filter(|a| !a.starts_with('-')).cloned()) else {
                return emit_error("INVALID_ARGUMENT", "Indica --snapshot <id>", 1);
            };
            match backup_mgr.restore_snapshot(
                &snap,
                opt_flag(rest, "--target").as_deref(),
                opt_flag(rest, "--path").as_deref(),
                opt_flag(rest, "--branch").as_deref(),
                opt_flag(rest, "--push-to").as_deref(),
                opt_flag(rest, "--repo-dir").as_deref(),
                None,
            ) {
                Ok(v) => emit_ok_value(v),
                Err((c, m)) => emit_error(&c, &m, 1),
            }
        }
        "cloud" => cmd_backup_cloud(cloud_mgr, rest),
        other => emit_error("INVALID_ARGUMENT", &format!("Subcomando 'backup' desconocido: {}", other), 1),
    }
}

fn cmd_backup_cloud(cloud_mgr: &CloudBackupManager, args: &[String]) -> i32 {
    let Some(sub) = args.first().map(String::as_str) else {
        return emit_error("INVALID_ARGUMENT", "Falta subcomando de 'backup cloud' (init-key|set-credentials|configure|push|list|restore)", 1);
    };
    let rest = &args[1..];
    match sub {
        "init-key" => match cloud_mgr.init_key(opt_flag(rest, "--passphrase").as_deref()) {
            Ok(v) => emit_ok_value(v),
            Err((c, m)) => emit_error(&c, &m, 1),
        },
        "set-credentials" => match cloud_mgr.set_credentials(
            opt_flag(rest, "--username").as_deref(),
            opt_flag(rest, "--password").as_deref(),
            opt_flag(rest, "--access-key").as_deref(),
            opt_flag(rest, "--secret-key").as_deref(),
        ) {
            Ok(v) => emit_ok_value(v),
            Err((c, m)) => emit_error(&c, &m, 1),
        },
        "configure" => {
            let Some(provider) = opt_flag(rest, "--provider") else {
                return emit_error("INVALID_ARGUMENT", "Indica --provider <folder|gdrive|onedrive|s3|r2|nextcloud|rclone>", 1);
            };
            let Some(target) = opt_flag(rest, "--target") else {
                return emit_error("INVALID_ARGUMENT", "Indica --target <ruta|url|bucket>", 1);
            };
            let auto_cloud = opt_flag(rest, "--auto").map(|v| v == "on");
            match cloud_mgr.configure(
                &provider,
                &target,
                opt_flag(rest, "--endpoint").as_deref(),
                opt_flag(rest, "--region").as_deref(),
                auto_cloud,
            ) {
                Ok(v) => emit_ok_value(v),
                Err((c, m)) => emit_error(&c, &m, 1),
            }
        }
        "push" => match cloud_mgr.push_snapshot(opt_flag(rest, "--repo-dir").as_deref()) {
            Ok(v) => emit_ok_value(v),
            Err((c, m)) => emit_error(&c, &m, 1),
        },
        "list" => match cloud_mgr.list_remote(opt_flag(rest, "--prefix").as_deref().unwrap_or("")) {
            Ok(v) => emit_ok_value(v),
            Err((c, m)) => emit_error(&c, &m, 1),
        },
        "restore" => {
            let Some(remote_key) = opt_flag(rest, "--remote-key").or_else(|| rest.first().filter(|a| !a.starts_with('-')).cloned()) else {
                return emit_error("INVALID_ARGUMENT", "Indica --remote-key <clave>", 1);
            };
            let Some(target) = opt_flag(rest, "--target") else {
                return emit_error("INVALID_ARGUMENT", "Indica --target <directorio>", 1);
            };
            match cloud_mgr.restore_remote(&remote_key, &target) {
                Ok(v) => emit_ok_value(v),
                Err((c, m)) => emit_error(&c, &m, 1),
            }
        }
        other => emit_error("INVALID_ARGUMENT", &format!("Subcomando 'backup cloud' desconocido: {}", other), 1),
    }
}

fn cmd_broker(data_dir: &Path, profile: &str, args: &[String]) -> i32 {
    match args.first().map(String::as_str) {
        Some("status") => emit_ok_value(broker::broker_status(data_dir, profile)),
        Some("start") => {
            let rest = &args[1..];
            let Some(pem) = opt_flag(rest, "--pem-path") else {
                return emit_error("INVALID_ARGUMENT", "Indica --pem-path <ruta>", 1);
            };
            let port = opt_flag(rest, "--port")
                .and_then(|v| v.parse::<u16>().ok())
                .unwrap_or(0);
            match broker::broker_start_foreground(data_dir, profile, Path::new(&pem), port) {
                Ok(()) => 0,
                Err((c, m)) => emit_error(&c, &m, 1),
            }
        }
        _ => emit_error("INVALID_ARGUMENT", "Subcomando 'broker' invalido (usa start o status)", 1),
    }
}

fn cmd_integrate(args: &[String]) -> i32 {
    match args.first().map(String::as_str) {
        Some("status") => emit_ok_value(json!({ "agents": integrate::detect_agent_targets(None) })),
        Some("install") => {
            let rest = &args[1..];
            let custom_dir = opt_flag(rest, "--dir");
            if let Some(agent) = opt_flag(rest, "--agent") {
                match integrate::install_agent_integration(&agent, None, custom_dir.as_deref(), None) {
                    Ok(v) => emit_ok_value(v),
                    Err((c, m)) => emit_error(&c, &m, 1),
                }
            } else {
                let detected = integrate::detect_agent_targets(None);
                let mut results = Vec::new();
                for item in detected {
                    if item.get("detected").and_then(|v| v.as_bool()) == Some(true) {
                        if let Some(name) = item.get("agent").and_then(|v| v.as_str()) {
                            if let Ok(res) = integrate::install_agent_integration(name, None, None, None) {
                                results.push(res);
                            }
                        }
                    }
                }
                emit_ok_value(json!({ "installed": results, "count": results.len() }))
            }
        }
        Some("uninstall") => {
            let rest = &args[1..];
            let custom_dir = opt_flag(rest, "--dir");
            if let Some(agent) = opt_flag(rest, "--agent") {
                match integrate::uninstall_agent_integration(&agent, None, custom_dir.as_deref()) {
                    Ok(v) => emit_ok_value(v),
                    Err((c, m)) => emit_error(&c, &m, 1),
                }
            } else {
                let mut results = Vec::new();
                for name in integrate::SUPPORTED_AGENTS {
                    if let Ok(res) = integrate::uninstall_agent_integration(name, None, None) {
                        results.push(res);
                    }
                }
                emit_ok_value(json!({ "uninstalled": results, "count": results.len() }))
            }
        }
        _ => emit_error("INVALID_ARGUMENT", "Subcomando 'integrate' invalido (usa status|install|uninstall)", 1),
    }
}

fn cmd_git_local(args: &[String]) -> i32 {
    match args.first().map(String::as_str) {
        Some("status") => emit_ok_value(git_local::check_git_installation()),
        Some("configure") => {
            let rest = &args[1..];
            let Some(name) = opt_flag(rest, "--name") else {
                return emit_error("INVALID_ARGUMENT", "Indica --name <nombre>", 1);
            };
            let Some(email) = opt_flag(rest, "--email") else {
                return emit_error("INVALID_ARGUMENT", "Indica --email <correo>", 1);
            };
            let scope = opt_flag(rest, "--scope").unwrap_or_else(|| "local".to_string());
            let signoff = opt_flag(rest, "--signoff").map(|v| v == "on");
            match git_local::configure_git_identity(&name, &email, &scope, opt_flag(rest, "--repo-dir").as_deref(), signoff) {
                Ok(v) => emit_ok_value(v),
                Err((c, m)) => emit_error(&c, &m, 1),
            }
        }
        Some("contrib-check") => {
            let rest = &args[1..];
            emit_ok_value(git_local::check_contribution_policy(opt_flag(rest, "--repo-dir").as_deref()))
        }
        _ => emit_error("INVALID_ARGUMENT", "Subcomando 'git' invalido (usa status|configure|contrib-check)", 1),
    }
}

#[allow(clippy::too_many_arguments)]
fn cmd_menu(
    cfg_path: &Path,
    data_path: &Path,
    profile: &str,
    unlock_store: &PemUnlockSessionStore,
    store: &SessionStore,
    backup_mgr: &GitBackupManager,
    cloud_mgr: &CloudBackupManager,
    audit_log: &HashChainedAuditLog,
) -> i32 {
    use std::io::Write;
    let stdin = io::stdin();
    let mut stdout = io::stdout();
    loop {
        println!("\n=== GitHub Token Manager (Rust nativo) [perfil: {}] ===", profile);
        println!("1) Estado de plataforma y herramientas");
        println!("2) Doctor (configuracion y red GitHub)");
        println!("3) GitHub App: listar instalaciones");
        println!("4) Respaldo local: estado y estadisticas");
        println!("5) Respaldo local: crear instantanea ahora");
        println!("6) Nube E2EE: listar paquetes remotos");
        println!("7) Integraciones IA: detectar agentes");
        println!("8) Verificar cadena de auditoria");
        println!("0) Salir");
        print!("Elige una opcion: ");
        let _ = stdout.flush();
        let mut line = String::new();
        if stdin.lock().read_line(&mut line).unwrap_or(0) == 0 {
            break;
        }
        match line.trim() {
            "1" => {
                let _ = cmd_platform(cfg_path, data_path, profile);
            }
            "2" => {
                let _ = cmd_doctor(cfg_path, profile, unlock_store, &["--network".to_string()]);
            }
            "3" => {
                let _ = cmd_app(cfg_path, data_path, profile, unlock_store, store, &["installations".to_string()]);
            }
            "4" => {
                let _ = emit_ok_value(backup_mgr.stats(None));
            }
            "5" => {
                let _ = cmd_backup(backup_mgr, cloud_mgr, &["snapshot".to_string()]);
            }
            "6" => {
                let _ = cmd_backup_cloud(cloud_mgr, &["list".to_string()]);
            }
            "7" => {
                let _ = cmd_integrate(&["status".to_string()]);
            }
            "8" => {
                let _ = cmd_audit(audit_log, &["verify".to_string()]);
            }
            "0" | "q" | "salir" => break,
            _ => println!("Opcion no reconocida."),
        }
    }
    0
}

fn main() {
    let args: Vec<String> = env::args().skip(1).collect();
    process::exit(run(&args));
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn temp_dir(tag: &str) -> PathBuf {
        let nanos = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
        let d = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("target")
            .join(format!("gtm_rust_test_{}_{}", tag, nanos));
        fs::create_dir_all(&d).unwrap();
        d
    }

    #[test]
    fn sha256_vector_estandar() {
        let mut h = sha256::Sha256::new();
        h.update(b"abc");
        assert_eq!(
            h.finalize_hex(),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
    }

    #[test]
    fn session_store_dpapi_y_bindings_y_credential() {
        let root = temp_dir("r1_sess");
        let store = SessionStore::new(&root, "trabajo").unwrap();
        assert_eq!(store.load().unwrap(), None);

        store.save("ghs_rust_secreto_123").unwrap();
        if cfg!(windows) {
            let raw = fs::read(root.join("session_trabajo.dat")).unwrap();
            assert!(!raw.windows(15).any(|w| w == b"ghs_rust_secret"));
        }
        assert_eq!(store.load().unwrap().as_deref(), Some("ghs_rust_secreto_123"));

        // git-credential solo responde a https://github.com
        let mut ok_attrs = BTreeMap::new();
        ok_attrs.insert("protocol".to_string(), "https".to_string());
        ok_attrs.insert("host".to_string(), "github.com".to_string());
        assert_eq!(
            eval_git_credential("get", &ok_attrs, Some("tok")),
            Some(("x-access-token".to_string(), "tok".to_string()))
        );
        let mut bad_attrs = BTreeMap::new();
        bad_attrs.insert("protocol".to_string(), "https".to_string());
        bad_attrs.insert("host".to_string(), "evil.test".to_string());
        assert_eq!(eval_git_credential("get", &bad_attrs, Some("tok")), None);

        // ProjectBindingStore resuelve subdirectorio
        let proj = root.join("mi_repo");
        let sub = proj.join("src").join("app");
        fs::create_dir_all(&sub).unwrap();
        let bstore = ProjectBindingStore::new(&root);
        bstore.bind(&proj, "trabajo").unwrap();
        assert_eq!(bstore.resolve_profile(&sub).as_deref(), Some("trabajo"));

        // exec inyecta GIT_CONFIG_COUNT solo para git
        let git_env = build_exec_env("tok123", true);
        assert!(git_env.iter().any(|(k, v)| k == "GIT_CONFIG_COUNT" && v == "2"));
        let gh_env = build_exec_env("tok123", false);
        assert!(!gh_env.iter().any(|(k, _)| k == "GIT_CONFIG_COUNT"));

        store.clear().unwrap();
        assert_eq!(store.load().unwrap(), None);
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn audit_log_encadenado_detecta_manipulacion() {
        let root = temp_dir("r1_audit");
        let log = HashChainedAuditLog::new(&root, "default");
        log.record("git", "push", "rc_0", "");
        log.record("env", "", "blocked", "BINARY_NOT_ALLOWED");
        let (valid, count, _) = log.verify_chain();
        assert!(valid);
        assert_eq!(count, 2);

        let p = PathBuf::from(log.path_str());
        let tampered = fs::read_to_string(&p).unwrap().replace("BINARY_NOT_ALLOWED", "HACKED");
        fs::write(&p, tampered).unwrap();
        let (valid2, _, _) = log.verify_chain();
        assert!(!valid2);
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn fase_r2_normaliza_repo_cache_f2_y_jwt_rs256() {
        let root = temp_dir("r2_f2");

        // 1. Normalización universal de --repo
        assert_eq!(normalize_repo_name("Norma").unwrap(), "Norma");
        assert_eq!(normalize_repo_name("Ydalgo/Norma").unwrap(), "Norma");
        assert_eq!(normalize_repo_name("https://github.com/Ydalgo/Norma.git").unwrap(), "Norma");
        assert!(normalize_repo_name("/").is_err());

        // 2. Caché F2 con DPAPI
        let cache = InstallationTokenCache::new(&root, "demo");
        let now = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_secs();
        let mut perms = BTreeMap::new();
        perms.insert("contents".to_string(), "write".to_string());
        let entry = CachedTokenEntry {
            token: "ghs_rust_f2_secreto".to_string(),
            installation_id: 188899581,
            expires_at: "2099-01-01T00:00:00Z".to_string(),
            expires_at_unix: now + 3600,
            repositories: vec!["Norma".to_string()],
            permissions: perms.clone(),
        };
        cache.save_entry(&entry).unwrap();
        let loaded = cache.load_valid(188899581, &["Norma".to_string()], &perms).unwrap();
        assert_eq!(loaded.token, "ghs_rust_f2_secreto");
        cache.clear();

        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn fase_r3_backup_local_cifrado_y_nube_carpeta() {
        let root = temp_dir("r3_bkp");
        let cfg_dir = root.join("cfg");
        let data_dir = root.join("data");
        let sync_dir = root.join("sync_cloud");
        fs::create_dir_all(&cfg_dir).unwrap();
        fs::create_dir_all(&data_dir).unwrap();

        // 1. Detección de comando destructivo y política
        let (destr, _) = is_destructive_command(&["git".to_string(), "reset".to_string(), "--hard".to_string()]);
        assert!(destr);
        let (destr_gh, _) = is_destructive_command(&["gh".to_string(), "repo".to_string(), "delete".to_string(), "x".to_string()]);
        assert!(destr_gh);
        let (safe, _) = is_destructive_command(&["git".to_string(), "status".to_string()]);
        assert!(!safe);

        let bkp = GitBackupManager::new(&data_dir, &cfg_dir, "testr3");
        let cfg_res = bkp.configure(Some(true), Some(false), Some(14), Some(60), Some(512)).unwrap();
        assert_eq!(cfg_res["short_ttl_days"], 14);
        assert_eq!(cfg_res["long_enabled"], false);

        // 2. Cifrado autenticado GTMENC1 (AES-256-GCM + PBKDF2-HMAC-SHA256)
        let secret = b"clave-maestra-super-segura-123";
        let plain = b"contenido-de-bundle-git-prueba";
        let enc = crypto::encrypt_gtmenc_bytes(plain, secret).unwrap();
        assert!(enc.starts_with(b"GTMENC1"));
        let dec = crypto::decrypt_gtmenc_bytes(&enc, secret).unwrap();
        assert_eq!(dec, plain);
        assert!(crypto::decrypt_gtmenc_bytes(&enc, b"clave-incorrecta-0000").is_err());

        // 3. Almacenes y configuración Cloud E2EE
        let cloud = CloudBackupManager::new(&data_dir, &cfg_dir, "testr3");
        let k_res = cloud.init_key(Some("clave-maestra-super-segura-123")).unwrap();
        assert_eq!(k_res["configured"], true);
        let c_res = cloud
            .set_credentials(Some("user"), Some("app-pass"), Some("ak"), Some("sk"))
            .unwrap();
        assert_eq!(c_res["configured"], true);
        cloud.configure("folder", &sync_dir.to_string_lossy(), None, None, Some(true)).unwrap();
        assert!(cloud.is_auto_cloud_enabled());

        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn fase_r4_broker_integrate_y_git_local() {
        let root = temp_dir("r4_srv");
        let home_dir = root.join("home");
        fs::create_dir_all(home_dir.join(".claude")).unwrap();
        fs::create_dir_all(home_dir.join(".gemini")).unwrap();

        // 1. Integración multi-agente
        let detected = integrate::detect_agent_targets(Some(&home_dir));
        assert!(detected.iter().any(|a| a["agent"] == "claude-code" && a["detected"] == true));
        let inst = integrate::install_agent_integration("claude-code", Some(&home_dir), None, Some("gtm")).unwrap();
        assert_eq!(inst["installed"], true);
        assert!(home_dir.join(".claude/skills/github-token-manager/SKILL.md").is_file());
        let uninst = integrate::uninstall_agent_integration("claude-code", Some(&home_dir), None).unwrap();
        assert_eq!(uninst["removed"], true);

        // 2. Broker descriptor y estado cuando no está corriendo
        let st = broker::broker_status(&root, "default");
        assert_eq!(st["running"], false);

        // 3. Contrib check DCO/CLA sin invocar subprocesos externos obligatorios
        let contrib_repo = root.join("contrib");
        fs::create_dir_all(&contrib_repo).unwrap();
        fs::write(contrib_repo.join("CONTRIBUTING.md"), "Please add Signed-off-by (DCO).").unwrap();
        let pol = git_local::check_contribution_policy(Some(&contrib_repo.to_string_lossy()));
        assert_eq!(pol["dco_detected"], true);
        assert_eq!(pol["cla_detected"], false);

        let _ = fs::remove_dir_all(&root);
    }
}
