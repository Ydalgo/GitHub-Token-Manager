//! Binario nativo de GitHub Token Manager (`gtm/v1`, ADR-0002 + Fase R1).

mod audit;
mod policy;
mod session;
mod sha256;

use std::collections::BTreeMap;
use std::env;
use std::io::{self, BufRead};
use std::path::{Path, PathBuf};
use std::process::{self, Command};

use audit::HashChainedAuditLog;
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

fn cmd_exec(store: &SessionStore, audit_log: &HashChainedAuditLog, args: &[String]) -> i32 {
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

    if rest.is_empty() {
        return emit_error("INVALID_ARGUMENT", "Argumentos invalidos: falta subcomando", 1);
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

    match rest[0].as_str() {
        "platform" => cmd_platform(&cfg_path, &data_path, &profile),
        "tools" => match rest.get(1).map(String::as_str) {
            Some("status") => cmd_tools_status(),
            Some("verify") => cmd_tools_verify(&rest[2..]),
            _ => emit_error("INVALID_ARGUMENT", "Subcomando 'tools' invalido (usa status o verify)", 1),
        },
        "logout" => cmd_logout(&store),
        "bind" => cmd_bind(&bindings, &rest[1..]),
        "unbind" => cmd_unbind(&bindings, &rest[1..]),
        "bindings" => cmd_bindings(&bindings),
        "git-credential" => cmd_git_credential(&store, &rest[1..]),
        "exec" => cmd_exec(&store, &audit_log, &rest[1..]),
        "audit" => cmd_audit(&audit_log, &rest[1..]),
        other => emit_error("INVALID_ARGUMENT", &format!("Subcomando desconocido: {}", other), 1),
    }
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
}
