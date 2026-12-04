//! Reglas puras de política de seguridad y anti-prompt-injection (ADR-0007 + ADR-0009).

use std::path::Path;

pub fn binary_stem(cmd_head: &str) -> String {
    Path::new(cmd_head)
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("")
        .to_lowercase()
}

pub fn is_allowed_exec_binary(cmd_head: &str) -> bool {
    matches!(binary_stem(cmd_head).as_str(), "git" | "gh")
}

pub fn is_protected_branch_force_push(args: &[String]) -> Option<String> {
    if args.is_empty() || binary_stem(&args[0]) != "git" {
        return None;
    }
    let rest: Vec<String> = args[1..].iter().map(|s| s.to_lowercase()).collect();
    if !rest.iter().any(|a| a == "push") {
        return None;
    }
    let has_force = rest.iter().any(|a| {
        a == "-f"
            || a == "--force"
            || a == "--force-with-lease"
            || a.starts_with("--force-with-lease=")
            || a == "--delete"
            || a == "-d"
            || a == "--mirror"
            || (!a.starts_with('-') && (a.starts_with('+') || a.starts_with(':')))
    });
    if !has_force {
        return None;
    }
    for item in &rest {
        if item.starts_with('-') {
            continue;
        }
        let trimmed = item.trim_start_matches(['+', ':']);
        let branch = trimmed.rsplit(':').next().unwrap_or(trimmed).trim_start_matches("refs/heads/");
        if branch == "main" || branch == "master" || branch.starts_with("release/") {
            return Some(format!("push destructivo sobre rama protegida '{}'", branch));
        }
    }
    None
}
