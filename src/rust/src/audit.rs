//! Registro de auditoría local append-only encadenado con SHA-256 (Fase R1).

use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use crate::sha256::Sha256;

const GENESIS_HASH: &str = "0000000000000000000000000000000000000000000000000000000000000000";

pub struct HashChainedAuditLog {
    path: PathBuf,
    profile: String,
}

impl HashChainedAuditLog {
    pub fn new(data_dir: &Path, profile: &str) -> Self {
        let suffix = if profile == "default" {
            String::new()
        } else {
            format!("_{}", profile)
        };
        Self {
            path: data_dir.join(format!("audit_rust{}.jsonl", suffix)),
            profile: profile.to_string(),
        }
    }

    fn compute_hash(core_json: &str) -> String {
        let mut h = Sha256::new();
        h.update(core_json.as_bytes());
        h.finalize_hex()
    }

    fn last_hash(&self) -> String {
        let Ok(raw) = fs::read_to_string(&self.path) else {
            return GENESIS_HASH.to_string();
        };
        let Some(last) = raw.lines().rev().find(|l| !l.trim().is_empty()) else {
            return GENESIS_HASH.to_string();
        };
        extract_field(last, "entry_hash").unwrap_or_else(|| GENESIS_HASH.to_string())
    }

    pub fn record(&self, binary: &str, subcommand: &str, outcome: &str, detail: &str) {
        if let Some(parent) = self.path.parent() {
            let _ = fs::create_dir_all(parent);
        }
        let ts = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
        let bin_stem = Path::new(binary)
            .file_stem()
            .and_then(|s| s.to_str())
            .unwrap_or("")
            .to_lowercase();
        let prev = self.last_hash();
        let core = format!(
            "{{\"ts\":{},\"profile\":\"{}\",\"binary\":\"{}\",\"subcommand\":\"{}\",\"outcome\":\"{}\",\"detail\":\"{}\",\"prev_hash\":\"{}\"}}",
            ts,
            esc(&self.profile),
            esc(&bin_stem),
            esc(&subcommand.chars().take(64).collect::<String>()),
            esc(outcome),
            esc(&detail.chars().take(160).collect::<String>()),
            prev
        );
        let entry_hash = Self::compute_hash(&core);
        let full = format!("{},\"entry_hash\":\"{}\"}}", &core[..core.len() - 1], entry_hash);
        if let Ok(mut f) = OpenOptions::new().create(true).append(true).open(&self.path) {
            let _ = writeln!(f, "{}", full);
        }
    }

    pub fn verify_chain(&self) -> (bool, usize, Option<String>) {
        if !self.path.is_file() {
            return (true, 0, None);
        }
        let Ok(raw) = fs::read_to_string(&self.path) else {
            return (false, 0, Some("No se pudo leer audit log".to_string()));
        };
        let mut expected_prev = GENESIS_HASH.to_string();
        let mut count = 0usize;
        for (idx, line) in raw.lines().filter(|l| !l.trim().is_empty()).enumerate() {
            count += 1;
            let Some(prev) = extract_field(line, "prev_hash") else {
                return (false, count, Some(format!("Falta prev_hash en línea {}", idx + 1)));
            };
            if prev != expected_prev {
                return (false, count, Some(format!("prev_hash no coincide en línea {}", idx + 1)));
            }
            let Some(stored_hash) = extract_field(line, "entry_hash") else {
                return (false, count, Some(format!("Falta entry_hash en línea {}", idx + 1)));
            };
            let needle = format!(",\"entry_hash\":\"{}\"}}", stored_hash);
            if !line.ends_with(&needle) {
                return (false, count, Some(format!("Formato inválido en línea {}", idx + 1)));
            }
            let core = format!("{}}}", &line[..line.len() - needle.len()]);
            if Self::compute_hash(&core) != stored_hash {
                return (false, count, Some(format!("entry_hash manipulado en línea {}", idx + 1)));
            }
            expected_prev = stored_hash;
        }
        (true, count, None)
    }

    pub fn path_str(&self) -> String {
        self.path.to_string_lossy().into_owned()
    }
}

fn esc(s: &str) -> String {
    s.replace('\\', "\\\\").replace('"', "\\\"")
}

fn extract_field(line: &str, key: &str) -> Option<String> {
    let needle = format!("\"{}\":\"", key);
    let start = line.find(&needle)? + needle.len();
    let rest = &line[start..];
    let end = rest.find('"')?;
    Some(rest[..end].to_string())
}
