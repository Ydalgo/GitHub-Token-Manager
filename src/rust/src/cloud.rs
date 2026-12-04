//! Respaldo remoto cifrado E2EE en la nube (ADR-0008 + ADR-0010, Fase R3).
//!
//! Soporta carpeta sincronizada (`folder`, `gdrive`, `onedrive`), Nextcloud WebDAV,
//! Cloudflare R2 / AWS S3 (SigV4 nativo) y `rclone`.

use std::collections::BTreeMap;
use std::env;
use std::fs;
use std::io::Read;
use std::path::{Component, Path, PathBuf};
use std::process::Command;
use std::sync::Arc;
use std::time::Duration;

use hmac::{Hmac, Mac};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use sha2::Sha256;

use crate::backup::{canonical_clean, format_utc_compact, format_utc_date, now_epoch_secs};
use crate::crypto::{base64_decode, base64_encode, decrypt_gtmenc_bytes, encrypt_gtmenc_bytes, random_bytes};
use crate::session::{dpapi_or_plain_protect, dpapi_or_plain_unprotect};
use crate::sha256_hex;

const SUPPORTED_PROVIDERS: &[&str] = &["folder", "gdrive", "onedrive", "s3", "r2", "nextcloud", "rclone"];

#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct CloudConfig {
    pub provider: String,
    pub target: String,
    #[serde(default)]
    pub auto_cloud: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub endpoint: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub region: Option<String>,
}

pub struct CloudKeyStore {
    dir: PathBuf,
    profile: String,
    path: PathBuf,
}

impl CloudKeyStore {
    pub fn new(data_dir: &Path, profile: &str) -> Self {
        let suffix = if profile == "default" {
            String::new()
        } else {
            format!("_{}", profile)
        };
        Self {
            dir: data_dir.to_path_buf(),
            profile: profile.to_string(),
            path: data_dir.join(format!("cloud_key{}.dat", suffix)),
        }
    }

    pub fn save_secret(&self, secret: &[u8]) -> Result<Value, (String, String)> {
        if secret.len() < 16 {
            return Err((
                "INVALID_ARGUMENT".to_string(),
                "La clave/frase de cifrado debe tener al menos 16 bytes".to_string(),
            ));
        }
        fs::create_dir_all(&self.dir)
            .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Error creando data_dir: {}", e)))?;
        let b64 = base64_encode(secret);
        dpapi_or_plain_protect(b64.as_bytes(), &self.path)
            .map_err(|e| ("INTERNAL_ERROR".to_string(), e))?;
        let fp = &sha256_hex(secret)[..16];
        Ok(json!({
            "configured": true,
            "profile": self.profile,
            "key_fingerprint": fp,
        }))
    }

    pub fn generate_if_missing(&self) -> Result<Value, (String, String)> {
        if let Some(existing) = self.load_secret()? {
            let fp = &sha256_hex(&existing)[..16];
            return Ok(json!({
                "configured": true,
                "profile": self.profile,
                "already_exists": true,
                "key_fingerprint": fp,
            }));
        }
        let mut raw = [0u8; 32];
        random_bytes(&mut raw).map_err(|e| ("INTERNAL_ERROR".to_string(), e))?;
        let mut val = self.save_secret(&raw)?;
        if let Some(obj) = val.as_object_mut() {
            obj.insert("already_exists".to_string(), json!(false));
        }
        Ok(val)
    }

    pub fn load_secret(&self) -> Result<Option<Vec<u8>>, (String, String)> {
        if !self.path.is_file() {
            return Ok(None);
        }
        let plain = dpapi_or_plain_unprotect(&self.path)
            .map_err(|_| ("CONFIG_ERROR".to_string(), "No se pudo leer la clave maestra de nube del perfil".to_string()))?;
        let b64_str = String::from_utf8(plain)
            .map_err(|_| ("CONFIG_ERROR".to_string(), "No se pudo leer la clave maestra de nube del perfil".to_string()))?;
        let decoded = base64_decode(&b64_str)
            .map_err(|_| ("CONFIG_ERROR".to_string(), "No se pudo leer la clave maestra de nube del perfil".to_string()))?;
        Ok(Some(decoded))
    }
}

pub struct CloudCredentialStore {
    dir: PathBuf,
    profile: String,
    path: PathBuf,
}

impl CloudCredentialStore {
    pub fn new(data_dir: &Path, profile: &str) -> Self {
        let suffix = if profile == "default" {
            String::new()
        } else {
            format!("_{}", profile)
        };
        Self {
            dir: data_dir.to_path_buf(),
            profile: profile.to_string(),
            path: data_dir.join(format!("cloud_creds{}.dat", suffix)),
        }
    }

    pub fn save_credentials(&self, creds: BTreeMap<String, String>) -> Result<Value, (String, String)> {
        let mut clean = BTreeMap::new();
        for (k, v) in creds {
            let t = v.trim().to_string();
            if !t.is_empty() {
                clean.insert(k, t);
            }
        }
        if clean.is_empty() {
            return Err((
                "INVALID_ARGUMENT".to_string(),
                "Debes indicar al menos un campo de credencial cloud".to_string(),
            ));
        }
        fs::create_dir_all(&self.dir)
            .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Error creando data_dir: {}", e)))?;
        let fields: Vec<String> = clean.keys().cloned().collect();
        let raw = serde_json::to_vec(&clean)
            .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Error serializando credenciales: {}", e)))?;
        dpapi_or_plain_protect(&raw, &self.path).map_err(|e| ("INTERNAL_ERROR".to_string(), e))?;
        Ok(json!({
            "configured": true,
            "profile": self.profile,
            "fields": fields,
        }))
    }

    pub fn load_credentials(&self) -> Result<BTreeMap<String, String>, (String, String)> {
        if !self.path.is_file() {
            return Ok(BTreeMap::new());
        }
        let plain = dpapi_or_plain_unprotect(&self.path)
            .map_err(|_| ("CONFIG_ERROR".to_string(), "No se pudieron leer las credenciales cloud".to_string()))?;
        serde_json::from_slice(&plain)
            .map_err(|_| ("CONFIG_ERROR".to_string(), "Credenciales cloud dañadas".to_string()))
    }
}

pub struct CloudConfigStore {
    dir: PathBuf,
    path: PathBuf,
}

impl CloudConfigStore {
    pub fn new(config_dir: &Path, profile: &str) -> Self {
        let suffix = if profile == "default" {
            String::new()
        } else {
            format!("_{}", profile)
        };
        Self {
            dir: config_dir.to_path_buf(),
            path: config_dir.join(format!("cloud{}.json", suffix)),
        }
    }

    pub fn load(&self) -> Result<Option<CloudConfig>, (String, String)> {
        if !self.path.is_file() {
            return Ok(None);
        }
        let raw = fs::read_to_string(&self.path)
            .map_err(|_| ("CONFIG_ERROR".to_string(), format!("Configuración de nube dañada: {}", self.path.display())))?;
        let cfg: CloudConfig = serde_json::from_str(&raw)
            .map_err(|_| ("CONFIG_ERROR".to_string(), format!("Configuración de nube dañada: {}", self.path.display())))?;
        Ok(Some(cfg))
    }

    pub fn save(
        &self,
        provider: &str,
        target: &str,
        endpoint: Option<&str>,
        region: Option<&str>,
        auto_cloud: Option<bool>,
    ) -> Result<CloudConfig, (String, String)> {
        let clean_provider = provider.trim().to_ascii_lowercase();
        let clean_target = target.trim().to_string();
        if !SUPPORTED_PROVIDERS.contains(&clean_provider.as_str()) {
            return Err(("INVALID_ARGUMENT".to_string(), format!("Proveedor no soportado: {}", provider)));
        }
        if clean_target.is_empty() {
            return Err((
                "INVALID_ARGUMENT".to_string(),
                "Debes indicar la ruta, URL o bucket destino (--target)".to_string(),
            ));
        }
        let existing = self.load()?.unwrap_or(CloudConfig {
            provider: clean_provider.clone(),
            target: clean_target.clone(),
            auto_cloud: false,
            endpoint: None,
            region: None,
        });
        let ep = if let Some(e) = endpoint {
            let t = e.trim();
            if !t.is_empty() {
                Some(validate_https_url(t, &clean_provider)?)
            } else {
                None
            }
        } else if clean_provider == "r2" || clean_provider == "s3" {
            existing.endpoint
        } else {
            None
        };
        let reg = if let Some(r) = region {
            let t = r.trim();
            if !t.is_empty() { Some(t.to_string()) } else { None }
        } else if clean_provider == "r2" {
            Some("auto".to_string())
        } else if clean_provider == "s3" {
            Some(existing.region.unwrap_or_else(|| "us-east-1".to_string()))
        } else {
            None
        };
        let cfg = CloudConfig {
            provider: clean_provider,
            target: clean_target,
            auto_cloud: auto_cloud.unwrap_or(existing.auto_cloud),
            endpoint: ep,
            region: reg,
        };
        fs::create_dir_all(&self.dir)
            .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Error creando config_dir: {}", e)))?;
        let text = serde_json::to_string_pretty(&cfg)
            .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Error serializando cloud.json: {}", e)))?;
        fs::write(&self.path, format!("{}\n", text))
            .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Error escribiendo cloud.json: {}", e)))?;
        Ok(cfg)
    }
}

fn validate_https_url(url: &str, label: &str) -> Result<String, (String, String)> {
    let trimmed = url.trim().trim_end_matches('/');
    let lower = trimmed.to_ascii_lowercase();
    let is_local = lower.starts_with("http://127.0.0.1") || lower.starts_with("http://localhost");
    if !lower.starts_with("https://") && !is_local {
        return Err((
            "INVALID_ARGUMENT".to_string(),
            format!("El endpoint de {} debe usar HTTPS (recibido: '{}')", label, url),
        ));
    }
    Ok(trimmed.to_string())
}

fn parse_url_host_path(url: &str) -> Result<(String, String), (String, String)> {
    let after_scheme = url
        .split_once("://")
        .map(|(_, rest)| rest)
        .ok_or_else(|| ("INVALID_ARGUMENT".to_string(), format!("URL inválida: {}", url)))?;
    match after_scheme.split_once('/') {
        Some((host, path)) => Ok((host.to_string(), format!("/{}", path.trim_end_matches('/')))),
        None => Ok((after_scheme.to_string(), String::new())),
    }
}

fn percent_encode(input: &str, keep_slash: bool) -> String {
    let mut out = String::new();
    for b in input.as_bytes() {
        let keep = b.is_ascii_alphanumeric()
            || matches!(b, b'-' | b'_' | b'.' | b'~')
            || (keep_slash && *b == b'/');
        if keep {
            out.push(*b as char);
        } else {
            out.push_str(&format!("%{:02X}", b));
        }
    }
    out
}

fn percent_decode(input: &str) -> String {
    let bytes = input.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i] == b'%' && i + 2 < bytes.len() {
            if let (Some(h), Some(l)) = (
                (bytes[i + 1] as char).to_digit(16),
                (bytes[i + 2] as char).to_digit(16),
            ) {
                out.push(((h << 4) | l) as u8);
                i += 3;
                continue;
            }
        }
        out.push(bytes[i]);
        i += 1;
    }
    String::from_utf8_lossy(&out).to_string()
}

fn build_http_agent() -> ureq::Agent {
    let builder = ureq::AgentBuilder::new().timeout(Duration::from_secs(30));
    if let Ok(tls) = native_tls::TlsConnector::new() {
        builder.tls_connector(Arc::new(tls)).build()
    } else {
        builder.build()
    }
}

fn read_response_bytes(resp: ureq::Response) -> Result<Vec<u8>, (String, String)> {
    let mut buf = Vec::new();
    resp.into_reader()
        .read_to_end(&mut buf)
        .map_err(|e| ("NETWORK_ERROR".to_string(), format!("Error leyendo respuesta HTTP: {}", e)))?;
    Ok(buf)
}

fn extract_xml_tag_texts(xml: &str, tag_suffix: &str) -> Vec<String> {
    let mut results = Vec::new();
    let lower = xml.to_ascii_lowercase();
    let needle_close = format!("{}>", tag_suffix.to_ascii_lowercase());
    let mut pos = 0;
    while let Some(open_rel) = lower[pos..].find('<') {
        let open = pos + open_rel;
        let Some(gt_rel) = lower[open..].find('>') else {
            break;
        };
        let gt = open + gt_rel;
        let tag_inner = lower[open + 1..gt].trim();
        if !tag_inner.starts_with('/') && tag_inner.split_whitespace().next().unwrap_or("").ends_with(&tag_suffix.to_ascii_lowercase()) {
            if let Some(end_rel) = lower[gt + 1..].find(&needle_close) {
                let close_start = lower[gt + 1..gt + 1 + end_rel].rfind("</");
                if let Some(cs) = close_start {
                    results.push(xml[gt + 1..gt + 1 + cs].trim().to_string());
                    pos = gt + 1 + end_rel + needle_close.len();
                    continue;
                }
            }
        }
        pos = gt + 1;
    }
    results
}

enum ActiveProvider {
    LocalFolder { root: PathBuf, label: String },
    Nextcloud { base: String, auth: String, agent: ureq::Agent },
    S3 { endpoint: String, bucket: String, access_key: String, secret_key: String, region: String, label: String, agent: ureq::Agent },
    Rclone { remote_base: String, label: String },
}

impl ActiveProvider {
    fn name(&self) -> &str {
        match self {
            Self::LocalFolder { label, .. } => label,
            Self::Nextcloud { .. } => "nextcloud",
            Self::S3 { label, .. } => label,
            Self::Rclone { label, .. } => label,
        }
    }

    fn upload(&self, enc_path: &Path, remote_key: &str) -> Result<Value, (String, String)> {
        let payload = fs::read(enc_path)
            .map_err(|_| ("NOT_FOUND".to_string(), format!("No existe el paquete cifrado: {}", enc_path.display())))?;
        let digest = sha256_hex(&payload);
        let clean_key = remote_key.trim().trim_start_matches(|c| c == '/' || c == '\\');
        match self {
            Self::LocalFolder { root, label } => {
                if Path::new(clean_key).components().any(|c| matches!(c, Component::ParentDir | Component::RootDir)) {
                    return Err(("INVALID_ARGUMENT".to_string(), "Clave remota fuera de la carpeta de sincronización".to_string()));
                }
                let dst = root.join(clean_key);
                if dst.exists() {
                    return Err((
                        "INVALID_ARGUMENT".to_string(),
                        format!("El paquete remoto '{}' ya existe (modo append-only)", clean_key),
                    ));
                }
                if let Some(p) = dst.parent() {
                    fs::create_dir_all(p)
                        .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Error creando carpeta destino: {}", e)))?;
                }
                fs::write(&dst, &payload)
                    .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Error copiando paquete: {}", e)))?;
                let file_name = dst.file_name().and_then(|s| s.to_str()).unwrap_or("bundle.gtmenc");
                let sha_path = PathBuf::from(format!("{}.sha256", dst.display()));
                let _ = fs::write(sha_path, format!("{}  {}\n", digest, file_name));
                Ok(json!({
                    "uploaded": true,
                    "provider": label,
                    "remote_key": clean_key,
                    "sha256": digest,
                    "size_bytes": payload.len(),
                }))
            }
            Self::Nextcloud { base, auth, agent } => {
                let parts: Vec<&str> = clean_key.split('/').filter(|p| !p.is_empty()).collect();
                let mut acc = base.clone();
                for part in parts.iter().take(parts.len().saturating_sub(1)) {
                    acc = format!("{}/{}", acc, percent_encode(part, false));
                    let req = agent
                        .request("MKCOL", &acc)
                        .set("Authorization", auth)
                        .set("User-Agent", "GitHub-Token-Manager");
                    match req.call() {
                        Ok(_) => {}
                        Err(ureq::Error::Status(code, _)) if matches!(code, 301 | 405 | 409) => {}
                        Err(ureq::Error::Status(code, _)) => {
                            return Err(("NETWORK_ERROR".to_string(), format!("Nextcloud MKCOL falló (HTTP {})", code)));
                        }
                        Err(ureq::Error::Transport(t)) => {
                            return Err(("NETWORK_ERROR".to_string(), format!("Error de red en Nextcloud MKCOL ({})", t)));
                        }
                    }
                }
                let url = format!("{}/{}", base, percent_encode(clean_key, true));
                agent
                    .put(&url)
                    .set("Authorization", auth)
                    .set("User-Agent", "GitHub-Token-Manager")
                    .set("Content-Type", "application/octet-stream")
                    .send_bytes(&payload)
                    .map_err(|e| ("NETWORK_ERROR".to_string(), format!("Error subiendo a Nextcloud: {}", e)))?;
                Ok(json!({
                    "uploaded": true,
                    "provider": "nextcloud",
                    "remote_key": clean_key,
                    "sha256": digest,
                    "size_bytes": payload.len(),
                }))
            }
            Self::S3 { endpoint, bucket, access_key, secret_key, region, label, agent } => {
                Self::s3_request(agent, endpoint, bucket, access_key, secret_key, region, label, "PUT", clean_key, "", &payload)?;
                Ok(json!({
                    "uploaded": true,
                    "provider": label,
                    "remote_key": clean_key,
                    "sha256": digest,
                    "size_bytes": payload.len(),
                }))
            }
            Self::Rclone { remote_base, label } => {
                let target = format!("{}/{}", remote_base, clean_key);
                let out = Command::new("rclone")
                    .args(["copyto", &enc_path.to_string_lossy(), &target])
                    .output()
                    .map_err(|e| ("NETWORK_ERROR".to_string(), format!("Error ejecutando rclone: {}", e)))?;
                if !out.status.success() {
                    return Err((
                        "NETWORK_ERROR".to_string(),
                        format!("Error al subir con rclone ({}): {}", label, String::from_utf8_lossy(&out.stderr).trim()),
                    ));
                }
                Ok(json!({
                    "uploaded": true,
                    "provider": label,
                    "remote_key": clean_key,
                }))
            }
        }
    }

    fn list(&self, prefix: &str) -> Result<Vec<Value>, (String, String)> {
        let clean_prefix = prefix.trim().trim_start_matches(|c| c == '/' || c == '\\');
        match self {
            Self::LocalFolder { root, .. } => {
                if !root.is_dir() {
                    return Ok(Vec::new());
                }
                let mut found = Vec::new();
                let mut stack = vec![root.clone()];
                while let Some(dir) = stack.pop() {
                    if let Ok(entries) = fs::read_dir(&dir) {
                        for entry in entries.flatten() {
                            let p = entry.path();
                            if p.is_dir() {
                                stack.push(p);
                            } else if p.extension().and_then(|s| s.to_str()) == Some("gtmenc") {
                                if let Ok(rel) = p.strip_prefix(root) {
                                    let rel_posix = rel.to_string_lossy().replace('\\', "/");
                                    if clean_prefix.is_empty() || rel_posix.starts_with(clean_prefix) {
                                        let sz = entry.metadata().map(|m| m.len()).unwrap_or(0);
                                        found.push((rel_posix.clone(), json!({"remote_key": rel_posix, "size_bytes": sz})));
                                    }
                                }
                            }
                        }
                    }
                }
                found.sort_by(|a, b| b.0.cmp(&a.0));
                Ok(found.into_iter().map(|x| x.1).collect())
            }
            Self::Nextcloud { base, auth, agent } => {
                let target = if clean_prefix.is_empty() {
                    base.clone()
                } else {
                    format!("{}/{}", base, percent_encode(clean_prefix, true))
                };
                let resp = agent
                    .request("PROPFIND", &target)
                    .set("Authorization", auth)
                    .set("User-Agent", "GitHub-Token-Manager")
                    .set("Depth", "infinity")
                    .call()
                    .map_err(|e| ("NETWORK_ERROR".to_string(), format!("Error listando Nextcloud: {}", e)))?;
                let body = String::from_utf8_lossy(&read_response_bytes(resp)?).to_string();
                let (_, base_path) = parse_url_host_path(base)?;
                let mut items = Vec::new();
                for href in extract_xml_tag_texts(&body, "href") {
                    let raw_path = href.split_once("://").and_then(|(_, r)| r.split_once('/')).map(|(_, p)| format!("/{}", p)).unwrap_or(href);
                    let decoded = percent_decode(&raw_path);
                    if decoded.ends_with(".gtmenc") {
                        let rel = decoded
                            .strip_prefix(&base_path)
                            .unwrap_or(&decoded)
                            .trim_start_matches('/')
                            .to_string();
                        items.push(json!({"remote_key": rel}));
                    }
                }
                Ok(items)
            }
            Self::S3 { endpoint, bucket, access_key, secret_key, region, label, agent } => {
                let q = if clean_prefix.is_empty() {
                    "list-type=2".to_string()
                } else {
                    format!("list-type=2&prefix={}", percent_encode(clean_prefix, false))
                };
                let bytes = Self::s3_request(agent, endpoint, bucket, access_key, secret_key, region, label, "GET", "", &q, &[])?;
                let xml = String::from_utf8_lossy(&bytes).to_string();
                let keys = extract_xml_tag_texts(&xml, "Key");
                let sizes = extract_xml_tag_texts(&xml, "Size");
                let mut items = Vec::new();
                for (i, k) in keys.into_iter().enumerate() {
                    if k.ends_with(".gtmenc") {
                        let sz: u64 = sizes.get(i).and_then(|s| s.parse().ok()).unwrap_or(0);
                        items.push(json!({"remote_key": k, "size_bytes": sz}));
                    }
                }
                Ok(items)
            }
            Self::Rclone { remote_base, .. } => {
                let target = if clean_prefix.is_empty() {
                    remote_base.clone()
                } else {
                    format!("{}/{}", remote_base, clean_prefix)
                };
                let Ok(out) = Command::new("rclone").args(["lsjson", &target]).output() else {
                    return Ok(Vec::new());
                };
                if !out.status.success() {
                    return Ok(Vec::new());
                }
                let Ok(entries) = serde_json::from_slice::<Vec<Value>>(&out.stdout) else {
                    return Ok(Vec::new());
                };
                let mut items = Vec::new();
                for e in entries {
                    let name = e.get("Name").and_then(|v| v.as_str()).unwrap_or("");
                    if name.ends_with(".gtmenc") {
                        let key = e.get("Path").and_then(|v| v.as_str()).unwrap_or(name);
                        let sz = e.get("Size").and_then(|v| v.as_u64()).unwrap_or(0);
                        items.push(json!({"remote_key": key, "size_bytes": sz}));
                    }
                }
                Ok(items)
            }
        }
    }

    fn download(&self, remote_key: &str, dest_path: &Path) -> Result<Value, (String, String)> {
        let clean_key = remote_key.trim().trim_start_matches(|c| c == '/' || c == '\\');
        match self {
            Self::LocalFolder { root, .. } => {
                if Path::new(clean_key).components().any(|c| matches!(c, Component::ParentDir | Component::RootDir)) {
                    return Err(("NOT_FOUND".to_string(), format!("No se encontró el paquete remoto '{}'", clean_key)));
                }
                let src = root.join(clean_key);
                if !src.is_file() {
                    return Err(("NOT_FOUND".to_string(), format!("No se encontró el paquete remoto '{}'", clean_key)));
                }
                let bytes = fs::read(&src)
                    .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Error leyendo {}: {}", src.display(), e)))?;
                let actual_sha = sha256_hex(&bytes);
                let sha_file = PathBuf::from(format!("{}.sha256", src.display()));
                if sha_file.is_file() {
                    if let Ok(txt) = fs::read_to_string(&sha_file) {
                        if let Some(expected) = txt.split_whitespace().next() {
                            if !expected.eq_ignore_ascii_case(&actual_sha) {
                                return Err((
                                    "CONFIG_ERROR".to_string(),
                                    format!("Integridad SHA-256 comprometida en '{}'", clean_key),
                                ));
                            }
                        }
                    }
                }
                if let Some(p) = dest_path.parent() {
                    let _ = fs::create_dir_all(p);
                }
                fs::write(dest_path, &bytes)
                    .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Error escribiendo destino: {}", e)))?;
                Ok(json!({
                    "downloaded": true,
                    "remote_key": clean_key,
                    "local_path": dest_path.to_string_lossy(),
                    "sha256": actual_sha,
                }))
            }
            Self::Nextcloud { base, auth, agent } => {
                let url = format!("{}/{}", base, percent_encode(clean_key, true));
                let resp = agent
                    .get(&url)
                    .set("Authorization", auth)
                    .set("User-Agent", "GitHub-Token-Manager")
                    .call()
                    .map_err(|e| ("NETWORK_ERROR".to_string(), format!("Error descargando desde Nextcloud: {}", e)))?;
                let data = read_response_bytes(resp)?;
                if let Some(p) = dest_path.parent() {
                    let _ = fs::create_dir_all(p);
                }
                fs::write(dest_path, &data)
                    .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Error escribiendo paquete: {}", e)))?;
                Ok(json!({
                    "downloaded": true,
                    "remote_key": clean_key,
                    "local_path": dest_path.to_string_lossy(),
                    "sha256": sha256_hex(&data),
                }))
            }
            Self::S3 { endpoint, bucket, access_key, secret_key, region, label, agent } => {
                let data = Self::s3_request(agent, endpoint, bucket, access_key, secret_key, region, label, "GET", clean_key, "", &[])?;
                if let Some(p) = dest_path.parent() {
                    let _ = fs::create_dir_all(p);
                }
                fs::write(dest_path, &data)
                    .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Error escribiendo paquete: {}", e)))?;
                Ok(json!({
                    "downloaded": true,
                    "remote_key": clean_key,
                    "local_path": dest_path.to_string_lossy(),
                    "sha256": sha256_hex(&data),
                }))
            }
            Self::Rclone { remote_base, label } => {
                let target = format!("{}/{}", remote_base, clean_key);
                let out = Command::new("rclone")
                    .args(["copyto", &target, &dest_path.to_string_lossy()])
                    .output()
                    .map_err(|e| ("NETWORK_ERROR".to_string(), format!("Error ejecutando rclone: {}", e)))?;
                if !out.status.success() {
                    return Err((
                        "NETWORK_ERROR".to_string(),
                        format!("Error al descargar con rclone ({}): {}", label, String::from_utf8_lossy(&out.stderr).trim()),
                    ));
                }
                Ok(json!({
                    "downloaded": true,
                    "remote_key": clean_key,
                    "local_path": dest_path.to_string_lossy(),
                }))
            }
        }
    }

    fn hmac_sha256(key: &[u8], msg: &[u8]) -> Result<Vec<u8>, (String, String)> {
        let mut mac = <Hmac<Sha256> as Mac>::new_from_slice(key)
            .map_err(|_| ("INTERNAL_ERROR".to_string(), "Error HMAC-SHA256".to_string()))?;
        mac.update(msg);
        Ok(mac.finalize().into_bytes().to_vec())
    }

    fn hex_lower(bytes: &[u8]) -> String {
        let mut s = String::with_capacity(bytes.len() * 2);
        for b in bytes {
            s.push_str(&format!("{:02x}", b));
        }
        s
    }

    #[allow(clippy::too_many_arguments)]
    fn s3_request(
        agent: &ureq::Agent,
        endpoint: &str,
        bucket: &str,
        access_key: &str,
        secret_key: &str,
        region: &str,
        label: &str,
        method: &str,
        key: &str,
        query: &str,
        payload: &[u8],
    ) -> Result<Vec<u8>, (String, String)> {
        let now = now_epoch_secs();
        let amz_date = format_utc_compact(now);
        let date_stamp = format_utc_date(now);
        let (host, base_path) = parse_url_host_path(endpoint)?;
        let clean_key = key.trim().trim_start_matches('/');
        let path = if clean_key.is_empty() {
            format!("{}/{}", base_path, bucket)
        } else {
            format!("{}/{}/{}", base_path, bucket, percent_encode(clean_key, true))
        };
        let mut url = if clean_key.is_empty() {
            format!("{}/{}", endpoint, bucket)
        } else {
            format!("{}/{}/{}", endpoint, bucket, percent_encode(clean_key, true))
        };
        if !query.is_empty() {
            url = format!("{}?{}", url, query);
        }

        let payload_hash = sha256_hex(payload);
        let canonical_headers = format!("host:{}\nx-amz-content-sha256:{}\nx-amz-date:{}\n", host, payload_hash, amz_date);
        let signed_headers = "host;x-amz-content-sha256;x-amz-date";
        let canonical_request = format!(
            "{}\n{}\n{}\n{}\n{}\n{}",
            method, path, query, canonical_headers, signed_headers, payload_hash
        );
        let scope = format!("{}/{}/s3/aws4_request", date_stamp, region);
        let string_to_sign = format!(
            "AWS4-HMAC-SHA256\n{}\n{}\n{}",
            amz_date,
            scope,
            sha256_hex(canonical_request.as_bytes())
        );
        let k_date = Self::hmac_sha256(format!("AWS4{}", secret_key).as_bytes(), date_stamp.as_bytes())?;
        let k_region = Self::hmac_sha256(&k_date, region.as_bytes())?;
        let k_service = Self::hmac_sha256(&k_region, b"s3")?;
        let k_signing = Self::hmac_sha256(&k_service, b"aws4_request")?;
        let sig = Self::hex_lower(&Self::hmac_sha256(&k_signing, string_to_sign.as_bytes())?);
        let auth = format!(
            "AWS4-HMAC-SHA256 Credential={}/{}, SignedHeaders={}, Signature={}",
            access_key, scope, signed_headers, sig
        );

        let req = agent
            .request(method, &url)
            .set("Host", &host)
            .set("x-amz-date", &amz_date)
            .set("x-amz-content-sha256", &payload_hash)
            .set("Authorization", &auth)
            .set("User-Agent", "GitHub-Token-Manager");

        let resp = if method == "PUT" {
            req.send_bytes(payload)
        } else {
            req.call()
        };
        match resp {
            Ok(r) => read_response_bytes(r),
            Err(ureq::Error::Status(code, _)) => Err((
                "NETWORK_ERROR".to_string(),
                format!("{} devolvió HTTP {} en {}", label.to_ascii_uppercase(), code, method),
            )),
            Err(ureq::Error::Transport(t)) => Err((
                "NETWORK_ERROR".to_string(),
                format!("Error de red conectando a {} ({})", label.to_ascii_uppercase(), t),
            )),
        }
    }
}

pub struct CloudBackupManager {
    key_store: CloudKeyStore,
    cred_store: CloudCredentialStore,
    config_store: CloudConfigStore,
}

impl CloudBackupManager {
    pub fn new(data_dir: &Path, config_dir: &Path, profile: &str) -> Self {
        Self {
            key_store: CloudKeyStore::new(data_dir, profile),
            cred_store: CloudCredentialStore::new(data_dir, profile),
            config_store: CloudConfigStore::new(config_dir, profile),
        }
    }

    pub fn is_auto_cloud_enabled(&self) -> bool {
        self.config_store
            .load()
            .ok()
            .flatten()
            .map(|c| c.auto_cloud)
            .unwrap_or(false)
    }

    pub fn init_key(&self, passphrase: Option<&str>) -> Result<Value, (String, String)> {
        match passphrase {
            Some(p) => self.key_store.save_secret(p.as_bytes()),
            None => self.key_store.generate_if_missing(),
        }
    }

    pub fn set_credentials(
        &self,
        username: Option<&str>,
        password: Option<&str>,
        access_key: Option<&str>,
        secret_key: Option<&str>,
    ) -> Result<Value, (String, String)> {
        let mut map = BTreeMap::new();
        if let Some(v) = username {
            map.insert("username".to_string(), v.to_string());
        }
        if let Some(v) = password {
            map.insert("password".to_string(), v.to_string());
        }
        if let Some(v) = access_key {
            map.insert("access_key_id".to_string(), v.to_string());
        }
        if let Some(v) = secret_key {
            map.insert("secret_access_key".to_string(), v.to_string());
        }
        self.cred_store.save_credentials(map)
    }

    pub fn configure(
        &self,
        provider: &str,
        target: &str,
        endpoint: Option<&str>,
        region: Option<&str>,
        auto_cloud: Option<bool>,
    ) -> Result<Value, (String, String)> {
        let cfg = self.config_store.save(provider, target, endpoint, region, auto_cloud)?;
        serde_json::to_value(cfg).map_err(|e| ("INTERNAL_ERROR".to_string(), e.to_string()))
    }

    fn active_provider(&self) -> Result<ActiveProvider, (String, String)> {
        let cfg = self.config_store.load()?.ok_or_else(|| {
            (
                "CONFIG_ERROR".to_string(),
                "Configura primero el destino cloud con 'gtm backup cloud configure'".to_string(),
            )
        })?;
        match cfg.provider.as_str() {
            "folder" | "gdrive" | "onedrive" => Ok(ActiveProvider::LocalFolder {
                root: PathBuf::from(&cfg.target),
                label: cfg.provider,
            }),
            "nextcloud" => {
                let creds = self.cred_store.load_credentials()?;
                let user = creds.get("username").cloned().unwrap_or_default();
                let pass = creds.get("password").cloned().unwrap_or_default();
                if user.is_empty() || pass.is_empty() {
                    return Err((
                        "CONFIG_ERROR".to_string(),
                        "Faltan credenciales de Nextcloud; ejecuta 'gtm backup cloud set-credentials --username ... --password ...'".to_string(),
                    ));
                }
                let base = validate_https_url(&cfg.target, "Nextcloud")?;
                let auth = format!("Basic {}", base64_encode(format!("{}:{}", user, pass).as_bytes()));
                Ok(ActiveProvider::Nextcloud {
                    base,
                    auth,
                    agent: build_http_agent(),
                })
            }
            "r2" | "s3" => {
                let creds = self.cred_store.load_credentials()?;
                let ak = creds.get("access_key_id").cloned().unwrap_or_default();
                let sk = creds.get("secret_access_key").cloned().unwrap_or_default();
                let ep = cfg.endpoint.clone().unwrap_or_default();
                if ak.is_empty() || sk.is_empty() || ep.is_empty() {
                    return Err((
                        "CONFIG_ERROR".to_string(),
                        format!(
                            "Faltan credenciales o endpoint de {}; usa 'set-credentials' y 'configure --endpoint'",
                            cfg.provider.to_ascii_uppercase()
                        ),
                    ));
                }
                let region = cfg.region.unwrap_or_else(|| {
                    if cfg.provider == "r2" { "auto".to_string() } else { "us-east-1".to_string() }
                });
                Ok(ActiveProvider::S3 {
                    endpoint: validate_https_url(&ep, &cfg.provider)?,
                    bucket: cfg.target.trim_matches('/').to_string(),
                    access_key: ak,
                    secret_key: sk,
                    region,
                    label: cfg.provider,
                    agent: build_http_agent(),
                })
            }
            "rclone" => Ok(ActiveProvider::Rclone {
                remote_base: cfg.target.trim_end_matches('/').to_string(),
                label: "rclone".to_string(),
            }),
            other => Err(("INVALID_ARGUMENT".to_string(), format!("Proveedor no soportado: {}", other))),
        }
    }

    fn active_secret(&self) -> Result<Vec<u8>, (String, String)> {
        self.key_store.load_secret()?.ok_or_else(|| {
            (
                "CONFIG_ERROR".to_string(),
                "Falta la clave de cifrado cloud; ejecuta 'gtm backup cloud init-key'".to_string(),
            )
        })
    }

    pub fn push_snapshot(&self, repo_dir: Option<&str>) -> Result<Value, (String, String)> {
        let secret = self.active_secret()?;
        let provider = self.active_provider()?;
        let base = repo_dir
            .map(PathBuf::from)
            .unwrap_or_else(|| env::current_dir().unwrap_or_else(|_| PathBuf::from(".")));
        let mut repo = canonical_clean(&base);
        if let Ok(top) = Command::new("git").args(["rev-parse", "--show-toplevel"]).current_dir(&repo).output() {
            if top.status.success() {
                let s = String::from_utf8_lossy(&top.stdout).trim().to_string();
                if !s.is_empty() {
                    repo = canonical_clean(Path::new(&s));
                }
            }
        }
        let repo_name = repo.file_name().and_then(|s| s.to_str()).unwrap_or("repo");
        let stamp = format_utc_compact(now_epoch_secs());
        let remote_key = format!("{}/{}.gtmenc", repo_name, stamp);

        let tmp_dir = env::temp_dir().join(format!("gtm_cloud_{}_{}", std::process::id(), now_epoch_secs()));
        fs::create_dir_all(&tmp_dir)
            .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Error creando temporal: {}", e)))?;
        let bnd_path = tmp_dir.join("repo.bundle");
        let enc_path = tmp_dir.join("repo.gtmenc");

        let out = Command::new("git")
            .args(["bundle", "create", &bnd_path.to_string_lossy(), "--all"])
            .current_dir(&repo)
            .output()
            .map_err(|e| ("CONFIG_ERROR".to_string(), format!("Error ejecutando git bundle: {}", e)))?;
        if !out.status.success() {
            let _ = fs::remove_dir_all(&tmp_dir);
            return Err((
                "CONFIG_ERROR".to_string(),
                format!("No se pudo empaquetar el repositorio '{}': {}", repo.display(), String::from_utf8_lossy(&out.stderr).trim()),
            ));
        }

        let plain = fs::read(&bnd_path)
            .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Error leyendo bundle: {}", e)))?;
        let encrypted = encrypt_gtmenc_bytes(&plain, &secret).map_err(|e| ("CONFIG_ERROR".to_string(), e))?;
        let enc_sha = sha256_hex(&encrypted);
        if let Err(e) = fs::write(&enc_path, &encrypted) {
            let _ = fs::remove_dir_all(&tmp_dir);
            return Err(("INTERNAL_ERROR".to_string(), format!("Error escribiendo .gtmenc: {}", e)));
        }

        let mut up_info = match provider.upload(&enc_path, &remote_key) {
            Ok(v) => v,
            Err(e) => {
                let _ = fs::remove_dir_all(&tmp_dir);
                return Err(e);
            }
        };
        let _ = fs::remove_dir_all(&tmp_dir);

        if let Some(obj) = up_info.as_object_mut() {
            obj.insert("encrypted_sha256".to_string(), json!(enc_sha));
        }
        Ok(up_info)
    }

    pub fn list_remote(&self, prefix: &str) -> Result<Value, (String, String)> {
        let provider = self.active_provider()?;
        let bundles = provider.list(prefix)?;
        Ok(json!({
            "provider": provider.name(),
            "count": bundles.len(),
            "bundles": bundles,
        }))
    }

    pub fn restore_remote(&self, remote_key: &str, target_dir: &str) -> Result<Value, (String, String)> {
        let secret = self.active_secret()?;
        let provider = self.active_provider()?;
        let dest = PathBuf::from(target_dir);
        if dest.exists() {
            if let Ok(mut it) = fs::read_dir(&dest) {
                if it.next().is_some() {
                    return Err((
                        "INVALID_ARGUMENT".to_string(),
                        format!("El directorio destino '{}' ya existe y no está vacío", dest.display()),
                    ));
                }
            }
        }
        let tmp_dir = env::temp_dir().join(format!("gtm_cloud_res_{}_{}", std::process::id(), now_epoch_secs()));
        fs::create_dir_all(&tmp_dir)
            .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Error creando temporal: {}", e)))?;
        let enc_path = tmp_dir.join("dl.gtmenc");
        let bnd_path = tmp_dir.join("dl.bundle");

        if let Err(e) = provider.download(remote_key, &enc_path) {
            let _ = fs::remove_dir_all(&tmp_dir);
            return Err(e);
        }
        let raw_enc = match fs::read(&enc_path) {
            Ok(b) => b,
            Err(e) => {
                let _ = fs::remove_dir_all(&tmp_dir);
                return Err(("INTERNAL_ERROR".to_string(), format!("Error leyendo paquete descargado: {}", e)));
            }
        };
        let plain = match decrypt_gtmenc_bytes(&raw_enc, &secret) {
            Ok(p) => p,
            Err(e) => {
                let _ = fs::remove_dir_all(&tmp_dir);
                return Err(("CONFIG_ERROR".to_string(), e));
            }
        };
        if let Err(e) = fs::write(&bnd_path, &plain) {
            let _ = fs::remove_dir_all(&tmp_dir);
            return Err(("INTERNAL_ERROR".to_string(), format!("Error escribiendo bundle descifrado: {}", e)));
        }
        if let Err(e) = fs::create_dir_all(&dest) {
            let _ = fs::remove_dir_all(&tmp_dir);
            return Err(("CONFIG_ERROR".to_string(), format!("Error creando destino: {}", e)));
        }
        let out = Command::new("git")
            .args(["clone", &bnd_path.to_string_lossy(), &dest.to_string_lossy()])
            .output();
        let _ = fs::remove_dir_all(&tmp_dir);
        match out {
            Ok(p) if p.status.success() => Ok(json!({
                "restored": true,
                "remote_key": remote_key,
                "target_dir": dest.to_string_lossy(),
            })),
            Ok(p) => Err((
                "CONFIG_ERROR".to_string(),
                format!("No se pudo restaurar el bundle descifrado: {}", String::from_utf8_lossy(&p.stderr).trim()),
            )),
            Err(e) => Err(("CONFIG_ERROR".to_string(), format!("Error ejecutando git clone: {}", e))),
        }
    }
}
