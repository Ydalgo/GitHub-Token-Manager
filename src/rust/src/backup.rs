//! Respaldo local append-only (ADR-0007) y barrera anti-borrado para `gtm exec` (Fase R3).

use std::collections::{BTreeMap, BTreeSet};
use std::env;
use std::fs;
use std::path::{Component, Path, PathBuf};
use std::process::Command;
use std::time::{SystemTime, UNIX_EPOCH};

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

use crate::sha256_hex;

pub const BACKUPS_DISABLED_WARNING: &str =
    "AVISO DE RESPALDO: Has desactivado una o ambas copias de seguridad locales. \
Ante un borrado o sustitución accidental podrías no disponer de recuperación completa.";

const HOOK_MARKER: &str = "# GTM-MANAGED-HOOK";

#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct BackupPolicyConfig {
    #[serde(default = "default_true")]
    pub short_enabled: bool,
    #[serde(default = "default_true")]
    pub long_enabled: bool,
    #[serde(default = "default_short_ttl")]
    pub short_ttl_days: u64,
    #[serde(default = "default_long_ttl")]
    pub long_ttl_days: u64,
    #[serde(default = "default_max_mb")]
    pub max_size_mb: u64,
    #[serde(default = "default_min_free_mb")]
    pub min_free_disk_mb: u64,
}

fn default_true() -> bool {
    true
}
fn default_short_ttl() -> u64 {
    7
}
fn default_long_ttl() -> u64 {
    45
}
fn default_max_mb() -> u64 {
    1024
}
fn default_min_free_mb() -> u64 {
    512
}

impl Default for BackupPolicyConfig {
    fn default() -> Self {
        Self {
            short_enabled: true,
            long_enabled: true,
            short_ttl_days: 7,
            long_ttl_days: 45,
            max_size_mb: 1024,
            min_free_disk_mb: 512,
        }
    }
}

pub fn now_epoch_secs() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs() as i64
}

/// Convierte segundos Unix UTC a (year, month, day, hour, min, sec).
fn civil_from_epoch(secs: i64) -> (i32, u32, u32, u32, u32, u32) {
    let days = secs.div_euclid(86400);
    let rem = secs.rem_euclid(86400) as u32;
    let hour = rem / 3600;
    let min = (rem % 3600) / 60;
    let sec = rem % 60;

    let z = days + 719468;
    let era = if z >= 0 { z } else { z - 146096 } / 146097;
    let doe = (z - era * 146097) as u64;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let y = (yoe as i64) + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = (doy - (153 * mp + 2) / 5 + 1) as u32;
    let m = (if mp < 10 { mp + 3 } else { mp - 9 }) as u32;
    let year = (y + if m <= 2 { 1 } else { 0 }) as i32;
    (year, m, d, hour, min, sec)
}

fn epoch_from_civil(year: i32, month: u32, day: u32, hour: u32, min: u32, sec: u32) -> Option<i64> {
    if !(1..=12).contains(&month) || !(1..=31).contains(&day) || hour > 23 || min > 59 || sec > 59 {
        return None;
    }
    let y = (year as i64) - if month <= 2 { 1 } else { 0 };
    let era = if y >= 0 { y } else { y - 399 } / 400;
    let yoe = (y - era * 400) as u64;
    let m = month as u64;
    let d = day as u64;
    let doy = (153 * (if m > 2 { m - 3 } else { m + 9 }) + 2) / 5 + d - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    let days = era * 146097 + (doe as i64) - 719468;
    Some(days * 86400 + (hour as i64) * 3600 + (min as i64) * 60 + (sec as i64))
}

pub fn format_utc_compact(secs: i64) -> String {
    let (y, m, d, hh, mm, ss) = civil_from_epoch(secs);
    format!("{:04}{:02}{:02}T{:02}{:02}{:02}Z", y, m, d, hh, mm, ss)
}

pub fn format_utc_date(secs: i64) -> String {
    let (y, m, d, _, _, _) = civil_from_epoch(secs);
    format!("{:04}{:02}{:02}", y, m, d)
}

pub fn format_utc_iso(secs: i64) -> String {
    let (y, m, d, hh, mm, ss) = civil_from_epoch(secs);
    format!("{:04}-{:02}-{:02}T{:02}:{:02}:{:02}+00:00", y, m, d, hh, mm, ss)
}

pub fn parse_snapshot_ts(snapshot_id: &str) -> Option<i64> {
    let (ts_part, seq_part) = snapshot_id.split_once('-')?;
    if ts_part.len() != 16 || !ts_part.ends_with('Z') || seq_part.len() < 3 || !seq_part.chars().all(|c| c.is_ascii_digit()) {
        return None;
    }
    if &ts_part[8..9] != "T" {
        return None;
    }
    let y: i32 = ts_part[0..4].parse().ok()?;
    let m: u32 = ts_part[4..6].parse().ok()?;
    let d: u32 = ts_part[6..8].parse().ok()?;
    let hh: u32 = ts_part[9..11].parse().ok()?;
    let mm: u32 = ts_part[11..13].parse().ok()?;
    let ss: u32 = ts_part[13..15].parse().ok()?;
    epoch_from_civil(y, m, d, hh, mm, ss)
}

fn binary_stem(cmd_head: &str) -> String {
    Path::new(cmd_head)
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("")
        .to_ascii_lowercase()
}

pub fn is_destructive_command(command: &[String]) -> (bool, Option<String>) {
    if command.is_empty() {
        return (false, None);
    }
    let bin = binary_stem(&command[0]);
    let args = &command[1..];
    if bin == "git" {
        return is_destructive_git(args);
    }
    if bin == "gh" {
        return is_destructive_gh(args);
    }
    (false, None)
}

fn is_destructive_git(args: &[String]) -> (bool, Option<String>) {
    let mut idx = 0usize;
    while idx < args.len() && args[idx].starts_with('-') {
        if matches!(args[idx].as_str(), "-C" | "-c" | "--git-dir" | "--work-tree" | "--namespace") {
            idx += 2;
        } else {
            idx += 1;
        }
    }
    if idx >= args.len() {
        return (false, None);
    }
    let sub = args[idx].to_ascii_lowercase();
    let rest = &args[idx + 1..];
    let has_flag = |f: &str| rest.iter().any(|a| a == f);

    match sub.as_str() {
        "push" => {
            if ["-f", "--force", "--force-with-lease", "--force-if-includes", "--delete", "-d", "--mirror"]
                .iter()
                .any(|f| has_flag(f))
                || rest.iter().any(|a| a.starts_with("--force-with-lease="))
            {
                return (true, Some("git push con reescritura o borrado remoto".to_string()));
            }
            for item in rest {
                if !item.starts_with('-') && (item.starts_with('+') || item.starts_with(':')) {
                    return (true, Some("git push con refspec de sustitución o borrado".to_string()));
                }
            }
        }
        "branch" => {
            if has_flag("-D") || has_flag("--delete") || has_flag("-d") {
                return (true, Some("git branch borrado de rama".to_string()));
            }
        }
        "reset" => {
            if has_flag("--hard") {
                return (true, Some("git reset --hard (sustitución del árbol de trabajo)".to_string()));
            }
        }
        "clean" => {
            if has_flag("--force")
                || rest.iter().any(|a| a.starts_with('-') && !a.starts_with("--") && a[1..].contains('f'))
            {
                return (true, Some("git clean forzado (borrado de archivos locales)".to_string()));
            }
        }
        "checkout" => {
            if has_flag("-f") || has_flag("--force") || has_flag("--") {
                return (true, Some("git checkout con posible sustitución de archivos".to_string()));
            }
        }
        "restore" => {
            if !has_flag("--staged") || has_flag("--worktree") || has_flag(".") {
                return (true, Some("git restore (sustitución de archivos en disco)".to_string()));
            }
        }
        "tag" => {
            if has_flag("-d") || has_flag("--delete") {
                return (true, Some("git tag borrado de etiqueta".to_string()));
            }
        }
        _ => {}
    }
    (false, None)
}

fn is_destructive_gh(args: &[String]) -> (bool, Option<String>) {
    let tokens: Vec<String> = args
        .iter()
        .filter(|a| !a.starts_with('-'))
        .map(|a| a.to_ascii_lowercase())
        .collect();
    if tokens.len() >= 2 && tokens[0] == "repo" && matches!(tokens[1].as_str(), "delete" | "archive" | "rename") {
        return (true, Some(format!("gh repo {}", tokens[1])));
    }
    if tokens.len() >= 2 && matches!(tokens[0].as_str(), "release" | "issue" | "pr") && tokens[1] == "delete" {
        return (true, Some(format!("gh {} delete", tokens[0])));
    }
    if tokens.len() >= 2 && tokens[0] == "api" && args.iter().any(|a| a.eq_ignore_ascii_case("DELETE")) {
        return (true, Some("gh api DELETE".to_string()));
    }
    (false, None)
}

#[cfg(windows)]
fn free_disk_bytes(path: &Path) -> u64 {
    #[link(name = "kernel32")]
    extern "system" {
        fn GetDiskFreeSpaceExW(
            lpDirectoryName: *const u16,
            lpFreeBytesAvailableToCaller: *mut u64,
            lpTotalNumberOfBytes: *mut u64,
            lpTotalNumberOfFreeBytes: *mut u64,
        ) -> i32;
    }
    use std::os::windows::ffi::OsStrExt;
    let wide: Vec<u16> = path.as_os_str().encode_wide().chain(std::iter::once(0)).collect();
    let mut avail: u64 = 0;
    let mut total: u64 = 0;
    let mut free: u64 = 0;
    let ok = unsafe { GetDiskFreeSpaceExW(wide.as_ptr(), &mut avail, &mut total, &mut free) };
    if ok != 0 { avail } else { 0 }
}

#[cfg(unix)]
fn free_disk_bytes(path: &Path) -> u64 {
    use std::ffi::CString;
    use std::os::unix::ffi::OsStrExt;
    #[repr(C)]
    struct StatVfs {
        f_bsize: libc_ulong,
        f_frsize: libc_ulong,
        f_blocks: u64,
        f_bfree: u64,
        f_bavail: u64,
        _rest: [u64; 8],
    }
    #[allow(non_camel_case_types)]
    type libc_ulong = usize;
    extern "C" {
        fn statvfs(path: *const i8, buf: *mut StatVfs) -> i32;
    }
    let Ok(c_path) = CString::new(path.as_os_str().as_bytes()) else {
        return 0;
    };
    let mut st: StatVfs = unsafe { std::mem::zeroed() };
    let rc = unsafe { statvfs(c_path.as_ptr(), &mut st) };
    if rc == 0 {
        (st.f_bavail as u64).saturating_mul(st.f_frsize as u64)
    } else {
        0
    }
}

fn dir_size_bytes(root: &Path) -> u64 {
    if !root.exists() {
        return 0;
    }
    let mut total = 0u64;
    let mut stack = vec![root.to_path_buf()];
    while let Some(dir) = stack.pop() {
        if let Ok(entries) = fs::read_dir(&dir) {
            for entry in entries.flatten() {
                let p = entry.path();
                if p.is_dir() {
                    stack.push(p);
                } else if let Ok(meta) = entry.metadata() {
                    total = total.saturating_add(meta.len());
                }
            }
        }
    }
    total
}

/// SHA-1 puro para derivar el sufijo de 8 hex del repo_slug igual que Python `hashlib.sha1`.
fn sha1_hex_8(input: &[u8]) -> String {
    let mut h0: u32 = 0x67452301;
    let mut h1: u32 = 0xEFCDAB89;
    let mut h2: u32 = 0x98BADCFE;
    let mut h3: u32 = 0x10325476;
    let mut h4: u32 = 0xC3D2E1F0;

    let bit_len = (input.len() as u64) * 8;
    let mut msg = input.to_vec();
    msg.push(0x80);
    while (msg.len() % 64) != 56 {
        msg.push(0);
    }
    msg.extend_from_slice(&bit_len.to_be_bytes());

    for chunk in msg.chunks_exact(64) {
        let mut w = [0u32; 80];
        for i in 0..16 {
            w[i] = u32::from_be_bytes([chunk[4 * i], chunk[4 * i + 1], chunk[4 * i + 2], chunk[4 * i + 3]]);
        }
        for i in 16..80 {
            w[i] = (w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16]).rotate_left(1);
        }
        let (mut a, mut b, mut c, mut d, mut e) = (h0, h1, h2, h3, h4);
        for (i, &wi) in w.iter().enumerate() {
            let (f, k) = match i {
                0..=19 => ((b & c) | ((!b) & d), 0x5A827999u32),
                20..=39 => (b ^ c ^ d, 0x6ED9EBA1u32),
                40..=59 => ((b & c) | (b & d) | (c & d), 0x8F1BBCDCu32),
                _ => (b ^ c ^ d, 0xCA62C1D6u32),
            };
            let temp = a
                .rotate_left(5)
                .wrapping_add(f)
                .wrapping_add(e)
                .wrapping_add(k)
                .wrapping_add(wi);
            e = d;
            d = c;
            c = b.rotate_left(30);
            b = a;
            a = temp;
        }
        h0 = h0.wrapping_add(a);
        h1 = h1.wrapping_add(b);
        h2 = h2.wrapping_add(c);
        h3 = h3.wrapping_add(d);
        h4 = h4.wrapping_add(e);
    }
    format!("{:08x}{:08x}", h0, h1)[..8].to_string()
}

fn sanitize_slug(label: &str) -> String {
    let mut out = String::new();
    let mut prev_us = false;
    for ch in label.chars() {
        if ch.is_ascii_alphanumeric() || ch == '.' || ch == '_' || ch == '-' {
            out.push(ch);
            prev_us = false;
        } else if !prev_us {
            out.push('_');
            prev_us = true;
        }
    }
    let trimmed = out.trim_matches('_');
    let clipped: String = trimmed.chars().take(48).collect();
    if clipped.is_empty() { "repo".to_string() } else { clipped }
}

pub fn canonical_clean(p: &Path) -> PathBuf {
    let c = fs::canonicalize(p).unwrap_or_else(|_| p.to_path_buf());
    #[cfg(windows)]
    {
        let s = c.to_string_lossy();
        if let Some(stripped) = s.strip_prefix(r"\\?\") {
            return PathBuf::from(stripped);
        }
    }
    c
}

pub struct GitBackupManager {
    data_dir: PathBuf,
    config_dir: PathBuf,
    profile: String,
    config_path: PathBuf,
    backups_root: PathBuf,
}

impl GitBackupManager {
    pub fn new(data_dir: &Path, config_dir: &Path, profile: &str) -> Self {
        Self {
            data_dir: data_dir.to_path_buf(),
            config_dir: config_dir.to_path_buf(),
            profile: profile.to_string(),
            config_path: config_dir.join(format!("backup_{}.json", profile)),
            backups_root: data_dir.join("respaldos").join(profile),
        }
    }

    fn run_git(&self, args: &[&str], cwd: Option<&Path>, extra_env: Option<&BTreeMap<String, String>>) -> (i32, String, String, Vec<u8>) {
        let mut cmd = Command::new("git");
        cmd.args(args);
        if let Some(dir) = cwd {
            cmd.current_dir(dir);
        }
        cmd.env("GIT_TERMINAL_PROMPT", "0");
        if let Some(env_map) = extra_env {
            for (k, v) in env_map {
                cmd.env(k, v);
            }
        }
        match cmd.output() {
            Ok(out) => (
                out.status.code().unwrap_or(1),
                String::from_utf8_lossy(&out.stdout).to_string(),
                String::from_utf8_lossy(&out.stderr).to_string(),
                out.stdout,
            ),
            Err(e) => (1, String::new(), e.to_string(), Vec::new()),
        }
    }

    pub fn load_policy(&self) -> BackupPolicyConfig {
        let Ok(raw) = fs::read_to_string(&self.config_path) else {
            return BackupPolicyConfig::default();
        };
        let mut cfg: BackupPolicyConfig = serde_json::from_str(&raw).unwrap_or_default();
        cfg.short_ttl_days = cfg.short_ttl_days.max(1);
        cfg.long_ttl_days = cfg.long_ttl_days.max(1);
        cfg.max_size_mb = cfg.max_size_mb.max(1);
        cfg.min_free_disk_mb = cfg.min_free_disk_mb.max(1);
        cfg
    }

    fn save_policy(&self, policy: &BackupPolicyConfig) -> Result<(), (String, String)> {
        fs::create_dir_all(&self.config_dir)
            .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("No se pudo crear config_dir: {}", e)))?;
        let text = serde_json::to_string_pretty(policy)
            .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Error serializando política: {}", e)))?;
        fs::write(&self.config_path, text)
            .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("No se pudo guardar política: {}", e)))?;
        Ok(())
    }

    fn warnings_for_policy(&self, policy: &BackupPolicyConfig) -> Vec<Value> {
        let mut warnings = Vec::new();
        if !policy.short_enabled && !policy.long_enabled {
            warnings.push(json!({"code": "ALL_BACKUPS_DISABLED", "message": BACKUPS_DISABLED_WARNING}));
        } else if !policy.short_enabled {
            warnings.push(json!({
                "code": "SHORT_BACKUP_DISABLED",
                "message": "La copia corta está desactivada; solo se mantiene la copia de retención larga."
            }));
        } else if !policy.long_enabled {
            warnings.push(json!({
                "code": "LONG_BACKUP_DISABLED",
                "message": "La copia larga está desactivada; solo se mantiene la copia de retención corta."
            }));
        }
        warnings
    }

    fn disk_warnings(&self, policy: &BackupPolicyConfig, total_size_bytes: u64) -> (Vec<Value>, u64) {
        let mut warnings = Vec::new();
        let probe = if self.backups_root.exists() {
            &self.backups_root
        } else {
            &self.data_dir
        };
        let _ = fs::create_dir_all(probe);
        let free_bytes = free_disk_bytes(probe);
        if free_bytes < policy.min_free_disk_mb * 1024 * 1024 {
            warnings.push(json!({
                "code": "LOW_DISK_SPACE",
                "message": format!("Espacio libre en disco bajo ({} MB disponibles).", free_bytes / (1024 * 1024))
            }));
        }
        if total_size_bytes > policy.max_size_mb * 1024 * 1024 {
            warnings.push(json!({
                "code": "BACKUP_QUOTA_EXCEEDED",
                "message": format!(
                    "El tamaño de las copias ({} MB) supera la cuota configurada ({} MB).",
                    total_size_bytes / (1024 * 1024),
                    policy.max_size_mb
                )
            }));
        }
        (warnings, free_bytes)
    }

    pub fn resolve_repo_root(&self, repo_dir: Option<&str>) -> PathBuf {
        let base = repo_dir
            .map(PathBuf::from)
            .unwrap_or_else(|| env::current_dir().unwrap_or_else(|_| PathBuf::from(".")));
        let abs = canonical_clean(&base);
        let (rc, out, _, _) = self.run_git(&["rev-parse", "--show-toplevel"], Some(&abs), None);
        if rc == 0 {
            let trimmed = out.trim();
            if !trimmed.is_empty() {
                return canonical_clean(Path::new(trimmed));
            }
        }
        abs
    }

    pub fn repo_slug(&self, repo_root: &Path) -> String {
        let (rc, out, _, _) = self.run_git(&["config", "--get", "remote.origin.url"], Some(repo_root), None);
        let origin_url = if rc == 0 { out.trim().to_string() } else { String::new() };
        let mut label = repo_root
            .file_name()
            .and_then(|s| s.to_str())
            .unwrap_or("repo")
            .to_string();
        if !origin_url.is_empty() {
            let stripped = origin_url.trim_end_matches('/').trim_end_matches(".git");
            let parts: Vec<&str> = stripped.split('/').collect();
            if parts.len() >= 2 {
                let a = parts[parts.len() - 2];
                let b = parts[parts.len() - 1];
                if !a.is_empty() && !b.is_empty() {
                    label = format!("{}_{}", a, b);
                }
            }
        }
        let clean = sanitize_slug(&label);
        let digest = sha1_hex_8(repo_root.to_string_lossy().as_bytes());
        format!("{}_{}", clean, digest)
    }

    fn tier_dir(&self, repo_slug: &str, tier: &str) -> PathBuf {
        self.backups_root.join(repo_slug).join(format!("{}.git", tier))
    }

    fn ensure_bare_repo(&self, bare_dir: &Path) -> Result<(), (String, String)> {
        if !bare_dir.join("HEAD").is_file() {
            fs::create_dir_all(bare_dir)
                .map_err(|e| ("CONFIG_ERROR".to_string(), format!("No se pudo crear {}: {}", bare_dir.display(), e)))?;
            let bare_str = bare_dir.to_string_lossy().to_string();
            let (rc, _, err, _) = self.run_git(&["init", "--bare", &bare_str], None, None);
            if rc != 0 {
                return Err((
                    "CONFIG_ERROR".to_string(),
                    format!("No se pudo inicializar copia local en {}: {}", bare_dir.display(), err.trim()),
                ));
            }
        }
        let _ = self.run_git(&["config", "gc.auto", "0"], Some(bare_dir), None);
        Ok(())
    }

    fn list_tier_snapshot_ids(&self, bare_dir: &Path) -> Vec<String> {
        if !bare_dir.join("HEAD").is_file() {
            return Vec::new();
        }
        let (rc, out, _, _) = self.run_git(&["for-each-ref", "--format=%(refname)", "refs/backups/"], Some(bare_dir), None);
        if rc != 0 {
            return Vec::new();
        }
        let mut ids = BTreeSet::new();
        for line in out.lines() {
            let parts: Vec<&str> = line.trim().split('/').collect();
            if parts.len() >= 3 && parts[0] == "refs" && parts[1] == "backups" {
                ids.insert(parts[2].to_string());
            }
        }
        ids.into_iter().rev().collect()
    }

    fn next_snapshot_id(&self, short_dir: &Path, long_dir: &Path) -> String {
        let prefix = format_utc_compact(now_epoch_secs());
        let mut existing: BTreeSet<String> = self.list_tier_snapshot_ids(short_dir).into_iter().collect();
        for id in self.list_tier_snapshot_ids(long_dir) {
            existing.insert(id);
        }
        let mut seq = 1u32;
        loop {
            let cand = format!("{}-{:03}", prefix, seq);
            if !existing.contains(&cand) {
                return cand;
            }
            seq += 1;
        }
    }

    fn capture_worktree_commit(&self, repo_root: &Path) -> Option<String> {
        let (rc, out, _, _) = self.run_git(&["status", "--porcelain"], Some(repo_root), None);
        if rc != 0 || out.trim().is_empty() {
            return None;
        }
        let idx_path = env::temp_dir().join(format!("gtm_idx_{}_{}.idx", std::process::id(), now_epoch_secs()));
        let _ = fs::remove_file(&idx_path);
        let mut env_map = BTreeMap::new();
        env_map.insert("GIT_INDEX_FILE".to_string(), idx_path.to_string_lossy().to_string());
        let (add_rc, _, _, _) = self.run_git(&["add", "-A"], Some(repo_root), Some(&env_map));
        let result = if add_rc == 0 {
            let (t_rc, t_out, _, _) = self.run_git(&["write-tree"], Some(repo_root), Some(&env_map));
            let tree_sha = t_out.trim().to_string();
            if t_rc == 0 && !tree_sha.is_empty() {
                let (h_rc, h_out, _, _) = self.run_git(&["rev-parse", "--verify", "HEAD"], Some(repo_root), None);
                let head_sha = h_out.trim().to_string();
                let mut c_args = vec!["commit-tree", &tree_sha, "-m", "GTM snapshot worktree"];
                if h_rc == 0 && !head_sha.is_empty() {
                    c_args.push("-p");
                    c_args.push(&head_sha);
                }
                let (c_rc, c_out, _, _) = self.run_git(&c_args, Some(repo_root), Some(&env_map));
                if c_rc == 0 && !c_out.trim().is_empty() {
                    Some(c_out.trim().to_string())
                } else {
                    None
                }
            } else {
                None
            }
        } else {
            None
        };
        let _ = fs::remove_file(&idx_path);
        result
    }

    fn transfer_local_refs_via_bundle(
        &self,
        src_repo: &Path,
        dst_repo: &Path,
        bundle_patterns: &[String],
        refspecs: &[String],
    ) -> (i32, String, String) {
        let bnd_path = env::temp_dir().join(format!("gtm_bnd_{}_{}.bundle", std::process::id(), now_epoch_secs()));
        let _ = fs::remove_file(&bnd_path);
        let bnd_str = bnd_path.to_string_lossy().to_string();

        let mut create_args: Vec<&str> = vec!["bundle", "create", &bnd_str];
        for p in bundle_patterns {
            create_args.push(p);
        }
        let (c_rc, c_out, c_err, _) = self.run_git(&create_args, Some(src_repo), None);
        if c_rc != 0 {
            let _ = fs::remove_file(&bnd_path);
            return (c_rc, c_out, c_err);
        }
        let mut fetch_args: Vec<&str> = vec!["fetch", "--no-tags", &bnd_str];
        for r in refspecs {
            fetch_args.push(r);
        }
        let (f_rc, f_out, f_err, _) = self.run_git(&fetch_args, Some(dst_repo), None);
        let _ = fs::remove_file(&bnd_path);
        (f_rc, f_out, f_err)
    }

    fn fetch_into_bare(
        &self,
        bare_dir: &Path,
        repo_root: &Path,
        snapshot_id: &str,
        extra_env: Option<&BTreeMap<String, String>>,
        require_remote: bool,
        worktree_sha: Option<&str>,
    ) -> Result<Value, (String, String)> {
        self.ensure_bare_repo(bare_dir)?;
        let mut fetched_local = false;
        let mut fetched_remote = false;

        let (sr_rc, sr_out, _, _) = self.run_git(&["show-ref"], Some(repo_root), None);
        if sr_rc == 0 && !sr_out.trim().is_empty() {
            let has_heads = sr_out.lines().any(|l| l.contains(" refs/heads/"));
            let has_tags = sr_out.lines().any(|l| l.contains(" refs/tags/"));
            let mut patterns = Vec::new();
            let mut refspecs = Vec::new();
            if has_heads {
                patterns.push("--branches".to_string());
                refspecs.push(format!("refs/heads/*:refs/backups/{}/local/heads/*", snapshot_id));
            }
            if has_tags {
                patterns.push("--tags".to_string());
                refspecs.push(format!("refs/tags/*:refs/backups/{}/local/tags/*", snapshot_id));
            }
            if !patterns.is_empty() {
                let (rc, _, err) = self.transfer_local_refs_via_bundle(repo_root, bare_dir, &patterns, &refspecs);
                if rc != 0 {
                    return Err((
                        "CONFIG_ERROR".to_string(),
                        format!("Error al respaldar estado local en {}: {}", bare_dir.display(), err.trim()),
                    ));
                }
                fetched_local = true;
            }
        }

        if let Some(wt_sha) = worktree_sha {
            let tmp_ref = format!("refs/gtm_wt_{}", snapshot_id);
            let _ = self.run_git(&["update-ref", &tmp_ref, wt_sha], Some(repo_root), None);
            let (rc, _, _) = self.transfer_local_refs_via_bundle(
                repo_root,
                bare_dir,
                &[tmp_ref.clone()],
                &[format!("{}:refs/backups/{}/worktree", tmp_ref, snapshot_id)],
            );
            let _ = self.run_git(&["update-ref", "-d", &tmp_ref], Some(repo_root), None);
            if rc == 0 {
                fetched_local = true;
            }
        }

        let (o_rc, o_out, _, _) = self.run_git(&["config", "--get", "remote.origin.url"], Some(repo_root), None);
        let origin_url = if o_rc == 0 { o_out.trim().to_string() } else { String::new() };
        if !origin_url.is_empty() {
            let r_heads = format!("refs/heads/*:refs/backups/{}/remote/heads/*", snapshot_id);
            let r_tags = format!("refs/tags/*:refs/backups/{}/remote/tags/*", snapshot_id);
            let (p_rc, _, p_err, _) = self.run_git(
                &["fetch", "--no-tags", &origin_url, &r_heads, &r_tags],
                Some(bare_dir),
                extra_env,
            );
            if p_rc == 0 {
                fetched_remote = true;
            } else if require_remote {
                return Err((
                    "NETWORK_ERROR".to_string(),
                    format!(
                        "No se pudo sincronizar el remoto '{}' antes de la operación destructiva: {}",
                        origin_url,
                        p_err.trim()
                    ),
                ));
            }
        }

        if !fetched_local && !fetched_remote {
            return Err((
                "CONFIG_ERROR".to_string(),
                "El repositorio no tiene commits ni referencias que respaldar.".to_string(),
            ));
        }

        Ok(json!({
            "snapshot_id": snapshot_id,
            "local_synced": fetched_local,
            "remote_synced": fetched_remote,
        }))
    }

    fn prune_expired(&self, bare_dir: &Path, ttl_days: u64, keep_at_least_one: bool) -> u64 {
        let ids = self.list_tier_snapshot_ids(bare_dir);
        if ids.is_empty() {
            return 0;
        }
        let cutoff = now_epoch_secs() - (ttl_days as i64) * 86400;
        let mut to_remove = Vec::new();
        for (idx, snap_id) in ids.iter().enumerate() {
            if keep_at_least_one && idx == 0 {
                continue;
            }
            if let Some(ts) = parse_snapshot_ts(snap_id) {
                if ts < cutoff {
                    to_remove.push(snap_id.clone());
                }
            }
        }
        let mut removed = 0u64;
        for snap_id in to_remove {
            let prefix = format!("refs/backups/{}/", snap_id);
            let (rc, out, _, _) = self.run_git(&["for-each-ref", "--format=%(refname)", &prefix], Some(bare_dir), None);
            if rc == 0 {
                for line in out.lines() {
                    let r = line.trim();
                    if !r.is_empty() {
                        let _ = self.run_git(&["update-ref", "-d", r], Some(bare_dir), None);
                    }
                }
                removed += 1;
            }
        }
        removed
    }

    pub fn ensure_backup_before_destructive(
        &self,
        repo_dir: Option<&str>,
        reason: &str,
        extra_env: Option<&BTreeMap<String, String>>,
        require_remote: bool,
    ) -> Result<Value, (String, String)> {
        let policy = self.load_policy();
        let mut warnings = self.warnings_for_policy(&policy);
        if !policy.short_enabled && !policy.long_enabled {
            return Ok(json!({
                "backed_up": false,
                "reason": reason,
                "warnings": warnings,
            }));
        }
        let repo_root = self.resolve_repo_root(repo_dir);
        if !repo_root.join(".git").exists() {
            warnings.push(json!({
                "code": "NOT_A_GIT_REPO",
                "message": format!("{} no es un repositorio Git.", repo_root.display())
            }));
            return Ok(json!({
                "backed_up": false,
                "reason": reason,
                "warnings": warnings,
            }));
        }

        let slug = self.repo_slug(&repo_root);
        let short_dir = self.tier_dir(&slug, "short");
        let long_dir = self.tier_dir(&slug, "long");
        let snapshot_id = self.next_snapshot_id(&short_dir, &long_dir);
        let worktree_sha = self.capture_worktree_commit(&repo_root);

        let mut short_result = Value::Null;
        let mut long_result = Value::Null;

        if policy.short_enabled {
            short_result = self.fetch_into_bare(
                &short_dir,
                &repo_root,
                &snapshot_id,
                extra_env,
                require_remote,
                worktree_sha.as_deref(),
            )?;
            self.prune_expired(&short_dir, policy.short_ttl_days, true);
        }

        if policy.long_enabled {
            let long_ids = self.list_tier_snapshot_ids(&long_dir);
            let mut should_consolidate = long_ids.is_empty();
            if let Some(latest) = long_ids.first() {
                match parse_snapshot_ts(latest) {
                    None => should_consolidate = true,
                    Some(ts) if now_epoch_secs() - ts >= 86400 => should_consolidate = true,
                    _ => {}
                }
            }
            if should_consolidate {
                long_result = self.fetch_into_bare(
                    &long_dir,
                    &repo_root,
                    &snapshot_id,
                    extra_env,
                    require_remote,
                    worktree_sha.as_deref(),
                )?;
                self.prune_expired(&long_dir, policy.long_ttl_days, true);
            }
        }

        Ok(json!({
            "backed_up": true,
            "snapshot_id": snapshot_id,
            "repo_slug": slug,
            "reason": reason,
            "short": short_result,
            "long": long_result,
            "warnings": warnings,
        }))
    }

    pub fn configure(
        &self,
        short_enabled: Option<bool>,
        long_enabled: Option<bool>,
        short_ttl_days: Option<u64>,
        long_ttl_days: Option<u64>,
        max_size_mb: Option<u64>,
    ) -> Result<Value, (String, String)> {
        let mut cur = self.load_policy();
        if let Some(v) = short_enabled {
            cur.short_enabled = v;
        }
        if let Some(v) = long_enabled {
            cur.long_enabled = v;
        }
        if let Some(v) = short_ttl_days {
            if v < 1 {
                return Err(("INVALID_ARGUMENT".to_string(), "short_ttl_days debe ser >= 1".to_string()));
            }
            cur.short_ttl_days = v;
        }
        if let Some(v) = long_ttl_days {
            if v < 1 {
                return Err(("INVALID_ARGUMENT".to_string(), "long_ttl_days debe ser >= 1".to_string()));
            }
            cur.long_ttl_days = v;
        }
        if let Some(v) = max_size_mb {
            if v < 1 {
                return Err(("INVALID_ARGUMENT".to_string(), "max_size_mb debe ser >= 1".to_string()));
            }
            cur.max_size_mb = v;
        }
        self.save_policy(&cur)?;
        let warnings = self.warnings_for_policy(&cur);
        Ok(json!({
            "short_enabled": cur.short_enabled,
            "long_enabled": cur.long_enabled,
            "short_ttl_days": cur.short_ttl_days,
            "long_ttl_days": cur.long_ttl_days,
            "max_size_mb": cur.max_size_mb,
            "min_free_disk_mb": cur.min_free_disk_mb,
            "warnings": warnings,
        }))
    }

    pub fn status(&self, repo_dir: Option<&str>) -> Value {
        let policy = self.load_policy();
        let repo_root = self.resolve_repo_root(repo_dir);
        let slug = self.repo_slug(&repo_root);
        let short_ids = self.list_tier_snapshot_ids(&self.tier_dir(&slug, "short"));
        let long_ids = self.list_tier_snapshot_ids(&self.tier_dir(&slug, "long"));
        let mut warnings = self.warnings_for_policy(&policy);
        if policy.short_enabled && short_ids.is_empty() {
            warnings.push(json!({"code": "NO_SHORT_SNAPSHOTS", "message": "Aún no hay instantáneas en la copia corta."}));
        }
        if policy.long_enabled && long_ids.is_empty() {
            warnings.push(json!({"code": "NO_LONG_SNAPSHOTS", "message": "Aún no hay instantáneas en la copia larga."}));
        }
        json!({
            "repo_dir": repo_root.to_string_lossy(),
            "repo_slug": slug,
            "short_enabled": policy.short_enabled,
            "long_enabled": policy.long_enabled,
            "short_ttl_days": policy.short_ttl_days,
            "long_ttl_days": policy.long_ttl_days,
            "short_count": short_ids.len(),
            "long_count": long_ids.len(),
            "warnings": warnings,
        })
    }

    fn tier_summary(&self, bare_dir: &Path, enabled: bool, ttl_days: u64) -> (Value, u64) {
        let ids = self.list_tier_snapshot_ids(bare_dir);
        let size = dir_size_bytes(bare_dir);
        let latest_at = ids.first().and_then(|id| parse_snapshot_ts(id)).map(format_utc_iso);
        let next_exp = ids
            .last()
            .and_then(|id| parse_snapshot_ts(id))
            .map(|ts| format_utc_iso(ts + (ttl_days as i64) * 86400));
        (
            json!({
                "enabled": enabled,
                "ttl_days": ttl_days,
                "path": bare_dir.to_string_lossy(),
                "snapshot_count": ids.len(),
                "size_bytes": size,
                "latest_snapshot": ids.first().cloned(),
                "latest_at": latest_at,
                "next_expiration_at": next_exp,
            }),
            size,
        )
    }

    pub fn stats(&self, repo_dir: Option<&str>) -> Value {
        let policy = self.load_policy();
        let repo_root = self.resolve_repo_root(repo_dir);
        let slug = self.repo_slug(&repo_root);
        let (short_info, short_sz) = self.tier_summary(&self.tier_dir(&slug, "short"), policy.short_enabled, policy.short_ttl_days);
        let (long_info, long_sz) = self.tier_summary(&self.tier_dir(&slug, "long"), policy.long_enabled, policy.long_ttl_days);
        let total_size = short_sz + long_sz;
        let (disk_warnings, free_bytes) = self.disk_warnings(&policy, total_size);
        let mut warnings = self.warnings_for_policy(&policy);
        warnings.extend(disk_warnings);
        json!({
            "repo_dir": repo_root.to_string_lossy(),
            "repo_slug": slug,
            "total_size_bytes": total_size,
            "max_size_mb": policy.max_size_mb,
            "free_disk_bytes": free_bytes,
            "short": short_info,
            "long": long_info,
            "warnings": warnings,
        })
    }

    pub fn list_snapshots(&self, repo_dir: Option<&str>, tier: Option<&str>) -> Result<Value, (String, String)> {
        if let Some(t) = tier {
            if t != "short" && t != "long" {
                return Err(("INVALID_ARGUMENT".to_string(), "tier debe ser 'short' o 'long'".to_string()));
            }
        }
        let repo_root = self.resolve_repo_root(repo_dir);
        let slug = self.repo_slug(&repo_root);
        let policy = self.load_policy();
        let tiers: Vec<&str> = match tier {
            Some(t) => vec![t],
            None => vec!["short", "long"],
        };
        let mut items: Vec<(String, String, Value)> = Vec::new();
        for t in tiers {
            let bare_dir = self.tier_dir(&slug, t);
            let ttl = if t == "short" { policy.short_ttl_days } else { policy.long_ttl_days };
            for snap_id in self.list_tier_snapshot_ids(&bare_dir) {
                let ts = parse_snapshot_ts(&snap_id);
                let created_at = ts.map(format_utc_iso);
                let expires_at = ts.map(|v| format_utc_iso(v + (ttl as i64) * 86400));
                items.push((
                    snap_id.clone(),
                    t.to_string(),
                    json!({
                        "snapshot_id": snap_id,
                        "tier": t,
                        "created_at": created_at,
                        "expires_at": expires_at,
                    }),
                ));
            }
        }
        items.sort_by(|a, b| (b.0.clone(), b.1.clone()).cmp(&(a.0.clone(), a.1.clone())));
        let snapshots: Vec<Value> = items.into_iter().map(|x| x.2).collect();
        Ok(json!({
            "repo_slug": slug,
            "count": snapshots.len(),
            "snapshots": snapshots,
        }))
    }

    fn locate_snapshot(&self, repo_slug: &str, snapshot_id: &str) -> Result<(PathBuf, String), (String, String)> {
        for t in ["short", "long"] {
            let bare_dir = self.tier_dir(repo_slug, t);
            if self.list_tier_snapshot_ids(&bare_dir).iter().any(|id| id == snapshot_id) {
                return Ok((bare_dir, t.to_string()));
            }
        }
        Err((
            "NOT_FOUND".to_string(),
            format!("No existe la instantánea '{}' en las copias locales", snapshot_id),
        ))
    }

    fn snapshot_refs(&self, bare_dir: &Path, snapshot_id: &str) -> Vec<String> {
        let prefix = format!("refs/backups/{}/", snapshot_id);
        let (rc, out, _, _) = self.run_git(&["for-each-ref", "--format=%(refname)", &prefix], Some(bare_dir), None);
        if rc != 0 {
            return Vec::new();
        }
        out.lines()
            .map(|l| l.trim().to_string())
            .filter(|l| !l.is_empty())
            .collect()
    }

    fn primary_ref_for_snapshot(&self, refs: &[String]) -> String {
        if let Some(r) = refs.iter().find(|r| r.ends_with("/worktree")) {
            return r.clone();
        }
        for pref in ["/local/heads/main", "/local/heads/master", "/remote/heads/main", "/remote/heads/master"] {
            if let Some(r) = refs.iter().find(|r| r.ends_with(pref)) {
                return r.clone();
            }
        }
        if let Some(r) = refs.iter().find(|r| r.contains("/heads/")) {
            return r.clone();
        }
        refs[0].clone()
    }

    pub fn inspect_snapshot(&self, snapshot_id: &str, repo_dir: Option<&str>) -> Result<Value, (String, String)> {
        let repo_root = self.resolve_repo_root(repo_dir);
        let slug = self.repo_slug(&repo_root);
        let (bare_dir, tier) = self.locate_snapshot(&slug, snapshot_id)?;
        let refs = self.snapshot_refs(&bare_dir, snapshot_id);
        if refs.is_empty() {
            return Err((
                "NOT_FOUND".to_string(),
                format!("La instantánea '{}' no contiene referencias", snapshot_id),
            ));
        }
        let primary = self.primary_ref_for_snapshot(&refs);
        let (rc, out, _, _) = self.run_git(&["log", "-1", "--format=%H|%s|%ai", &primary], Some(&bare_dir), None);
        let head_commit = if rc == 0 && !out.trim().is_empty() {
            let parts: Vec<&str> = out.trim().splitn(3, '|').collect();
            json!({
                "sha": parts.first().copied().unwrap_or(""),
                "subject": parts.get(1).copied().unwrap_or(""),
                "date": parts.get(2).copied().unwrap_or(""),
            })
        } else {
            Value::Null
        };
        Ok(json!({
            "snapshot_id": snapshot_id,
            "tier": tier,
            "repo_slug": slug,
            "primary_ref": primary,
            "refs": refs,
            "head_commit": head_commit,
        }))
    }

    pub fn diff_snapshot(&self, snapshot_id: &str, path: Option<&str>, repo_dir: Option<&str>) -> Result<Value, (String, String)> {
        let repo_root = self.resolve_repo_root(repo_dir);
        let slug = self.repo_slug(&repo_root);
        let (bare_dir, tier) = self.locate_snapshot(&slug, snapshot_id)?;
        let refs = self.snapshot_refs(&bare_dir, snapshot_id);
        if refs.is_empty() {
            return Err(("NOT_FOUND".to_string(), format!("La instantánea '{}' no contiene referencias", snapshot_id)));
        }
        let primary = self.primary_ref_for_snapshot(&refs);
        let (h_rc, h_out, _, _) = self.run_git(&["rev-parse", "--verify", "HEAD"], Some(&repo_root), None);
        let current_sha = if h_rc == 0 { h_out.trim().to_string() } else { String::new() };
        let mut changes = Vec::new();
        if !current_sha.is_empty() {
            let _ = self.transfer_local_refs_via_bundle(&repo_root, &bare_dir, &["HEAD".to_string()], &[]);
            let mut d_args = vec!["diff", "--name-status", &primary, &current_sha];
            if let Some(p) = path {
                d_args.push("--");
                d_args.push(p);
            }
            let (d_rc, d_out, _, _) = self.run_git(&d_args, Some(&bare_dir), None);
            if d_rc == 0 {
                for line in d_out.lines() {
                    if !line.trim().is_empty() {
                        changes.push(line.to_string());
                    }
                }
            }
        }
        Ok(json!({
            "snapshot_id": snapshot_id,
            "tier": tier,
            "primary_ref": primary,
            "path_filter": path,
            "changes": changes,
        }))
    }

    pub fn restore_snapshot(
        &self,
        snapshot_id: &str,
        target_dir: Option<&str>,
        path: Option<&str>,
        branch: Option<&str>,
        push_to: Option<&str>,
        repo_dir: Option<&str>,
        extra_env: Option<&BTreeMap<String, String>>,
    ) -> Result<Value, (String, String)> {
        let repo_root = self.resolve_repo_root(repo_dir);
        let slug = self.repo_slug(&repo_root);
        let (bare_dir, tier) = self.locate_snapshot(&slug, snapshot_id)?;
        let refs = self.snapshot_refs(&bare_dir, snapshot_id);
        if refs.is_empty() {
            return Err(("NOT_FOUND".to_string(), format!("La instantánea '{}' está vacía", snapshot_id)));
        }

        if let Some(rel_path) = path {
            let dest_root = target_dir
                .map(|t| fs::canonicalize(t).unwrap_or_else(|_| PathBuf::from(t)))
                .unwrap_or_else(|| repo_root.clone());
            fs::create_dir_all(&dest_root)
                .map_err(|e| ("CONFIG_ERROR".to_string(), format!("No se pudo crear {}: {}", dest_root.display(), e)))?;
            let mut ref_name = self.primary_ref_for_snapshot(&refs);
            if let Some(b) = branch {
                let suffix = format!("/heads/{}", b);
                ref_name = refs
                    .iter()
                    .find(|r| r.ends_with(&suffix))
                    .cloned()
                    .ok_or_else(|| ("NOT_FOUND".to_string(), format!("No se encontró la rama '{}' en '{}'", b, snapshot_id)))?;
            }
            let (ls_rc, ls_out, _, _) = self.run_git(&["ls-tree", "-r", "--name-only", &ref_name, "--", rel_path], Some(&bare_dir), None);
            if ls_rc != 0 || ls_out.trim().is_empty() {
                return Err(("NOT_FOUND".to_string(), format!("La ruta '{}' no existe en '{}'", rel_path, snapshot_id)));
            }
            let mut restored_files = Vec::new();
            for line in ls_out.lines() {
                let rel_file = line.trim();
                if rel_file.is_empty() {
                    continue;
                }
                if Path::new(rel_file).components().any(|c| matches!(c, Component::ParentDir | Component::RootDir)) {
                    return Err(("INVALID_ARGUMENT".to_string(), "Ruta de salida fuera del directorio destino".to_string()));
                }
                let spec = format!("{}:{}", ref_name, rel_file);
                let (b_rc, _, _, blob) = self.run_git(&["show", &spec], Some(&bare_dir), None);
                if b_rc != 0 {
                    return Err(("CONFIG_ERROR".to_string(), format!("No se pudo extraer '{}' de '{}'", rel_file, snapshot_id)));
                }
                let out_file = dest_root.join(rel_file);
                if let Some(parent) = out_file.parent() {
                    let _ = fs::create_dir_all(parent);
                }
                fs::write(&out_file, &blob)
                    .map_err(|e| ("CONFIG_ERROR".to_string(), format!("Error escribiendo {}: {}", out_file.display(), e)))?;
                restored_files.push(rel_file.to_string());
            }
            return Ok(json!({
                "restored": true,
                "mode": "partial_files",
                "snapshot_id": snapshot_id,
                "tier": tier,
                "target_dir": dest_root.to_string_lossy(),
                "files": restored_files,
                "snapshot_preserved": true,
            }));
        }

        if let Some(remote) = push_to {
            let mut pushed_refs = Vec::new();
            if let Some(b) = branch {
                let suffix = format!("/heads/{}", b);
                let src_ref = refs
                    .iter()
                    .find(|r| r.ends_with(&suffix))
                    .ok_or_else(|| ("NOT_FOUND".to_string(), format!("No se encontró la rama '{}' en '{}'", b, snapshot_id)))?;
                let refspec = format!("{}:refs/heads/{}", src_ref, b);
                let (rc, _, err, _) = self.run_git(&["push", remote, &refspec], Some(&bare_dir), extra_env);
                if rc != 0 {
                    return Err(("NETWORK_ERROR".to_string(), format!("No se pudo restaurar la rama '{}' en '{}': {}", b, remote, err.trim())));
                }
                pushed_refs.push(format!("refs/heads/{}", b));
            } else {
                let mut head_map: BTreeMap<String, String> = BTreeMap::new();
                for r in &refs {
                    if let Some((_, bname)) = r.split_once("/remote/heads/") {
                        head_map.insert(bname.to_string(), r.clone());
                    }
                }
                for r in &refs {
                    if let Some((_, bname)) = r.split_once("/local/heads/") {
                        head_map.insert(bname.to_string(), r.clone());
                    }
                }
                for (bname, src_ref) in head_map {
                    let refspec = format!("{}:refs/heads/{}", src_ref, bname);
                    let (rc, _, err, _) = self.run_git(&["push", remote, &refspec], Some(&bare_dir), extra_env);
                    if rc != 0 {
                        return Err(("NETWORK_ERROR".to_string(), format!("Error al empujar '{}' a '{}': {}", bname, remote, err.trim())));
                    }
                    pushed_refs.push(format!("refs/heads/{}", bname));
                }
            }
            return Ok(json!({
                "restored": true,
                "mode": "remote_push",
                "snapshot_id": snapshot_id,
                "tier": tier,
                "push_to": remote,
                "pushed_refs": pushed_refs,
                "snapshot_preserved": true,
            }));
        }

        let target = target_dir.ok_or_else(|| {
            ("INVALID_ARGUMENT".to_string(), "Debes indicar --target <ruta>, --path <fichero> o --push-to <remoto>".to_string())
        })?;
        let dest_root = PathBuf::from(target);
        if dest_root.exists() {
            if let Ok(mut it) = fs::read_dir(&dest_root) {
                if it.next().is_some() {
                    return Err((
                        "INVALID_ARGUMENT".to_string(),
                        format!("El directorio destino '{}' ya existe y no está vacío", dest_root.display()),
                    ));
                }
            }
        }
        fs::create_dir_all(&dest_root)
            .map_err(|e| ("CONFIG_ERROR".to_string(), format!("No se pudo crear {}: {}", dest_root.display(), e)))?;
        let dest_str = dest_root.to_string_lossy().to_string();
        let (init_rc, _, init_err, _) = self.run_git(&["init", &dest_str], None, None);
        if init_rc != 0 {
            return Err(("CONFIG_ERROR".to_string(), format!("No se pudo inicializar '{}': {}", dest_root.display(), init_err.trim())));
        }
        let mut head_map: BTreeMap<String, String> = BTreeMap::new();
        for r in &refs {
            if let Some((_, bname)) = r.split_once("/remote/heads/") {
                head_map.insert(bname.to_string(), r.clone());
            }
        }
        for r in &refs {
            if let Some((_, bname)) = r.split_once("/local/heads/") {
                head_map.insert(bname.to_string(), r.clone());
            }
        }
        let mut restored_branches = Vec::new();
        if !head_map.is_empty() {
            let patterns: Vec<String> = head_map.values().cloned().collect();
            let refspecs: Vec<String> = head_map
                .iter()
                .map(|(bname, src_ref)| format!("{}:refs/heads/{}", src_ref, bname))
                .collect();
            let (f_rc, _, _) = self.transfer_local_refs_via_bundle(&bare_dir, &dest_root, &patterns, &refspecs);
            if f_rc == 0 {
                restored_branches.extend(head_map.keys().cloned());
            }
        }
        if !restored_branches.is_empty() {
            let default_b = if restored_branches.iter().any(|b| b == "main") {
                "main".to_string()
            } else if restored_branches.iter().any(|b| b == "master") {
                "master".to_string()
            } else {
                restored_branches[0].clone()
            };
            let _ = self.run_git(&["checkout", &default_b], Some(&dest_root), None);
        }
        Ok(json!({
            "restored": true,
            "mode": "full_local",
            "snapshot_id": snapshot_id,
            "tier": tier,
            "target_dir": dest_root.to_string_lossy(),
            "branches": restored_branches,
            "snapshot_preserved": true,
        }))
    }

    pub fn install_hooks(&self, repo_dir: Option<&str>, force: bool) -> Result<Value, (String, String)> {
        let repo_root = self.resolve_repo_root(repo_dir);
        if !repo_root.join(".git").exists() {
            return Err(("CONFIG_ERROR".to_string(), format!("{} no es un repositorio Git válido", repo_root.display())));
        }
        let hooks_dir = repo_root.join(".git").join("hooks");
        fs::create_dir_all(&hooks_dir)
            .map_err(|e| ("CONFIG_ERROR".to_string(), format!("No se pudo crear hooks/: {}", e)))?;
        let hook_path = hooks_dir.join("pre-push");
        if hook_path.exists() {
            let content = fs::read_to_string(&hook_path).unwrap_or_default();
            if !content.contains(HOOK_MARKER) && !force {
                return Err((
                    "CONFIG_ERROR".to_string(),
                    format!("Ya existe {} ajeno a GTM. Usa --force si deseas reemplazarlo.", hook_path.display()),
                ));
            }
        }
        let self_exe = env::current_exe()
            .unwrap_or_else(|_| PathBuf::from("gtm"))
            .to_string_lossy()
            .replace('\\', "/");
        let repo_posix = repo_root.to_string_lossy().replace('\\', "/");
        let script = format!(
            "#!/bin/sh\n{}\n\"{}\" --profile \"{}\" backup snapshot --repo-dir \"{}\" >/dev/null 2>&1 || exit 1\n",
            HOOK_MARKER, self_exe, self.profile, repo_posix
        );
        fs::write(&hook_path, script)
            .map_err(|e| ("CONFIG_ERROR".to_string(), format!("No se pudo escribir hook: {}", e)))?;
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let _ = fs::set_permissions(&hook_path, fs::Permissions::from_mode(0o755));
        }
        Ok(json!({
            "installed": true,
            "hook_path": hook_path.to_string_lossy(),
            "repo_dir": repo_root.to_string_lossy(),
        }))
    }

    pub fn uninstall_hooks(&self, repo_dir: Option<&str>) -> Result<Value, (String, String)> {
        let repo_root = self.resolve_repo_root(repo_dir);
        let hook_path = repo_root.join(".git").join("hooks").join("pre-push");
        if !hook_path.is_file() {
            return Ok(json!({
                "uninstalled": false,
                "reason": "No existe hook pre-push",
                "hook_path": hook_path.to_string_lossy(),
            }));
        }
        let content = fs::read_to_string(&hook_path).unwrap_or_default();
        if !content.contains(HOOK_MARKER) {
            return Err((
                "CONFIG_ERROR".to_string(),
                format!("El hook {} no está gestionado por GTM; no se eliminará.", hook_path.display()),
            ));
        }
        fs::remove_file(&hook_path)
            .map_err(|e| ("CONFIG_ERROR".to_string(), format!("No se pudo eliminar hook: {}", e)))?;
        Ok(json!({
            "uninstalled": true,
            "hook_path": hook_path.to_string_lossy(),
        }))
    }

    /// Evita unused warning en sha256_hex si se usa en otros módulos.
    #[allow(dead_code)]
    fn _touch_sha(&self, b: &[u8]) -> String {
        sha256_hex(b)
    }
}
