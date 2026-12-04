//! Binario nativo de GitHub Token Manager (`gtm/v1`, ADR-0002).

mod policy;
mod sha256;

use std::env;
use std::path::{Path, PathBuf};
use std::process::{self, Command};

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

fn cmd_platform(config_override: Option<&str>, data_override: Option<&str>) -> i32 {
    let (def_cfg, def_data) = default_dirs();
    let cfg = config_override
        .map(str::to_string)
        .or_else(|| env::var("GTM_CONFIG_DIR").ok())
        .unwrap_or(def_cfg);
    let data = data_override
        .map(str::to_string)
        .or_else(|| env::var("GTM_DATA_DIR").ok())
        .unwrap_or(def_data);
    let os_name = if cfg!(windows) { "Windows" } else if cfg!(target_os = "linux") { "Linux" } else { env::consts::OS };
    let arch = env::consts::ARCH;
    let machine = env::var("COMPUTERNAME")
        .or_else(|_| env::var("HOSTNAME"))
        .unwrap_or_else(|_| "unknown".to_string());

    println!(
        "{{\n  \"schema\": \"gtm/v1\",\n  \"ok\": true,\n  \"data\": {{\n    \"os\": {},\n    \"arch\": {},\n    \"machine\": {},\n    \"runtime\": \"rust-native\",\n    \"version\": {},\n    \"config_dir\": {},\n    \"data_dir\": {}\n  }}\n}}",
        json_escape(os_name),
        json_escape(arch),
        json_escape(&machine),
        json_escape(env!("CARGO_PKG_VERSION")),
        json_escape(&cfg),
        json_escape(&data),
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

fn cmd_exec(args: &[String]) -> i32 {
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
    if !allow_any && !policy::is_allowed_exec_binary(&cmd[0]) {
        return emit_error(
            "BINARY_NOT_ALLOWED",
            "Por seguridad ante prompt injection, 'gtm exec' solo permite 'git' y 'gh' (usa --allow-any-binary bajo confirmacion humana)",
            1,
        );
    }
    if let Some(reason) = policy::is_protected_branch_force_push(cmd) {
        if !confirm_destructive {
            return emit_error(
                "PROTECTED_BRANCH_BLOCKED",
                &format!("Operacion bloqueada ({}): repite con --confirm-destructive", reason),
                1,
            );
        }
    }
    match Command::new(&cmd[0]).args(&cmd[1..]).status() {
        Ok(status) => status.code().unwrap_or(1),
        Err(e) => emit_error("CONFIG_ERROR", &format!("No se pudo ejecutar '{}': {}", cmd[0], e), 1),
    }
}

fn run(raw_args: &[String]) -> i32 {
    let mut config_dir: Option<String> = None;
    let mut data_dir: Option<String> = None;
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

    match rest[0].as_str() {
        "platform" => cmd_platform(config_dir.as_deref(), data_dir.as_deref()),
        "tools" => match rest.get(1).map(String::as_str) {
            Some("status") => cmd_tools_status(),
            Some("verify") => cmd_tools_verify(&rest[2..]),
            _ => emit_error("INVALID_ARGUMENT", "Subcomando 'tools' invalido (usa status o verify)", 1),
        },
        "exec" => cmd_exec(&rest[1..]),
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
    fn policy_bloquea_env_y_force_push_main() {
        assert!(!policy::is_allowed_exec_binary("env"));
        assert!(!policy::is_allowed_exec_binary("python.exe"));
        assert!(policy::is_allowed_exec_binary("git"));
        assert!(policy::is_allowed_exec_binary("gh"));

        let cmd: Vec<String> = ["git", "push", "--force", "origin", "main"]
            .iter()
            .map(|s| s.to_string())
            .collect();
        assert!(policy::is_protected_branch_force_push(&cmd).is_some());
    }
}
