//! Cliente HTTPS de GitHub API, configuración de App, caché F2 y OAuth Device Flow (Fase R2).

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::thread;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

use crate::session::{dpapi_or_plain_protect, dpapi_or_plain_unprotect};

pub const OAUTH_FULL_ACCOUNT_WARNING: &str =
    "AVISO DE SEGURIDAD: La sesión OAuth completa otorga permisos sobre TODA tu cuenta de GitHub \
(todos los repositorios). Se recomienda encarecidamente usar una GitHub App acotada por proyecto \
('gtm app token --repo <owner/repo> --perm contents=write') para limitar el radio de impacto.";

pub const DEFAULT_OAUTH_CLIENT_ID: &str = "Ov23liDwghbsuBIYPj8B";

#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct AppConfig {
    pub app_id: String,
    pub private_key_path: String,
    #[serde(default)]
    pub oauth_client_id: Option<String>,
}

pub fn load_app_config(cfg_dir: &Path, profile: &str, override_path: Option<&str>) -> Result<AppConfig, (String, String)> {
    let path = match override_path {
        Some(p) => PathBuf::from(p),
        None => {
            let name = if profile == "default" {
                "config.json".to_string()
            } else {
                format!("config_{}.json", profile)
            };
            cfg_dir.join(name)
        }
    };
    if !path.is_file() {
        return Err((
            "CONFIG_ERROR".to_string(),
            format!("No existe el archivo de configuración: {} (usa 'gtm init')", path.display()),
        ));
    }
    let raw = fs::read_to_string(&path).map_err(|e| ("CONFIG_ERROR".to_string(), format!("Error leyendo config: {}", e)))?;
    let cfg: AppConfig = serde_json::from_str(&raw)
        .map_err(|e| ("CONFIG_ERROR".to_string(), format!("JSON de configuración inválido: {}", e)))?;
    if cfg.app_id.trim().is_empty() || !cfg.app_id.trim().bytes().all(|b| b.is_ascii_digit()) {
        return Err(("CONFIG_ERROR".to_string(), "El campo 'app_id' debe ser numérico".to_string()));
    }
    if cfg.private_key_path.trim().is_empty() {
        return Err(("CONFIG_ERROR".to_string(), "Falta 'private_key_path' en la configuración".to_string()));
    }
    Ok(cfg)
}

pub fn normalize_repo_name(raw: &str) -> Result<String, String> {
    let mut s = raw.trim().trim_end_matches('/').to_string();
    if let Some(stripped) = s.strip_suffix(".git") {
        s = stripped.to_string();
    }
    if let Some((_, tail)) = s.rsplit_once('/') {
        s = tail.to_string();
    }
    if s.is_empty() {
        return Err(format!("Nombre de repositorio inválido: '{}'", raw));
    }
    Ok(s)
}

pub struct InstallationTokenCache {
    path: PathBuf,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CachedTokenEntry {
    pub token: String,
    pub installation_id: u64,
    pub expires_at: String,
    pub expires_at_unix: u64,
    pub repositories: Vec<String>,
    pub permissions: BTreeMap<String, String>,
}

impl InstallationTokenCache {
    pub fn new(data_dir: &Path, profile: &str) -> Self {
        let name = if profile == "default" {
            "app_token_cache.dat".to_string()
        } else {
            format!("app_token_cache_{}.dat", profile)
        };
        Self {
            path: data_dir.join(name),
        }
    }

    pub fn save_entry(&self, entry: &CachedTokenEntry) -> Result<(), String> {
        let raw = serde_json::to_vec(entry).map_err(|e| format!("Error serializando caché: {}", e))?;
        dpapi_or_plain_protect(&raw, &self.path)
    }

    pub fn load_valid(
        &self,
        installation_id: u64,
        repos: &[String],
        perms: &BTreeMap<String, String>,
    ) -> Option<CachedTokenEntry> {
        if !self.path.is_file() {
            return None;
        }
        let plain = dpapi_or_plain_unprotect(&self.path).ok()?;
        let entry: CachedTokenEntry = serde_json::from_slice(&plain).ok()?;
        if entry.installation_id != installation_id {
            return None;
        }
        let mut r1 = entry.repositories.clone();
        let mut r2 = repos.to_vec();
        r1.sort();
        r2.sort();
        if r1 != r2 || &entry.permissions != perms {
            return None;
        }
        let now = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
        if entry.expires_at_unix <= now + 300 {
            return None;
        }
        Some(entry)
    }

    pub fn load_any(&self) -> Option<CachedTokenEntry> {
        if !self.path.is_file() {
            return None;
        }
        let plain = dpapi_or_plain_unprotect(&self.path).ok()?;
        serde_json::from_slice(&plain).ok()
    }

    pub fn clear(&self) {
        let _ = fs::remove_file(&self.path);
    }
}

pub struct GitHubClient {
    api_base: String,
    oauth_base: String,
    agent: ureq::Agent,
}

impl GitHubClient {
    fn build_agent() -> ureq::Agent {
        let builder = ureq::AgentBuilder::new().timeout(Duration::from_secs(20));
        if let Ok(tls) = native_tls::TlsConnector::new() {
            builder.tls_connector(Arc::new(tls)).build()
        } else {
            builder.build()
        }
    }

    pub fn new() -> Self {
        Self {
            api_base: "https://api.github.com".to_string(),
            oauth_base: "https://github.com".to_string(),
            agent: Self::build_agent(),
        }
    }

    #[allow(dead_code)]
    pub fn with_bases(api_base: &str, oauth_base: &str) -> Self {
        Self {
            api_base: api_base.trim_end_matches('/').to_string(),
            oauth_base: oauth_base.trim_end_matches('/').to_string(),
            agent: Self::build_agent(),
        }
    }

    fn map_err(err: ureq::Error) -> (String, String) {
        match err {
            ureq::Error::Status(401, _) => ("AUTH_ERROR".to_string(), "GitHub rechazó la autenticación (HTTP 401)".to_string()),
            ureq::Error::Status(403, _) => ("FORBIDDEN".to_string(), "Permisos insuficientes en GitHub (HTTP 403)".to_string()),
            ureq::Error::Status(code, resp) => {
                let body = resp.into_string().unwrap_or_default();
                let short: String = body.chars().take(160).collect();
                ("API_ERROR".to_string(), format!("GitHub devolvió HTTP {}: {}", code, short))
            }
            ureq::Error::Transport(t) => ("NETWORK_ERROR".to_string(), format!("Error de red con GitHub: {}", t)),
        }
    }

    fn get_json(&self, path: &str, bearer: &str) -> Result<Value, (String, String)> {
        let url = format!("{}{}", self.api_base, path);
        let resp = self
            .agent
            .get(&url)
            .set("Authorization", &format!("Bearer {}", bearer))
            .set("Accept", "application/vnd.github+json")
            .set("User-Agent", "GitHub-Token-Manager-Rust/0.1")
            .set("X-GitHub-Api-Version", "2022-11-28")
            .call()
            .map_err(Self::map_err)?;
        resp.into_json::<Value>()
            .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Respuesta JSON inválida de GitHub: {}", e)))
    }

    pub fn get_app(&self, jwt: &str) -> Result<Value, (String, String)> {
        self.get_json("/app", jwt)
    }

    pub fn get_installations(&self, jwt: &str) -> Result<Value, (String, String)> {
        self.get_json("/app/installations", jwt)
    }

    pub fn get_user(&self, token: &str) -> Result<Value, (String, String)> {
        self.get_json("/user", token)
    }

    pub fn create_installation_token(
        &self,
        jwt: &str,
        installation_id: u64,
        repositories: &[String],
        permissions: &BTreeMap<String, String>,
    ) -> Result<Value, (String, String)> {
        let url = format!("{}/app/installations/{}/access_tokens", self.api_base, installation_id);
        let mut body = serde_json::Map::new();
        if !repositories.is_empty() {
            body.insert("repositories".to_string(), json!(repositories));
        }
        if !permissions.is_empty() {
            body.insert("permissions".to_string(), json!(permissions));
        }
        let resp = self
            .agent
            .post(&url)
            .set("Authorization", &format!("Bearer {}", jwt))
            .set("Accept", "application/vnd.github+json")
            .set("User-Agent", "GitHub-Token-Manager-Rust/0.1")
            .set("X-GitHub-Api-Version", "2022-11-28")
            .send_json(Value::Object(body))
            .map_err(Self::map_err)?;
        resp.into_json::<Value>()
            .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Respuesta JSON inválida: {}", e)))
    }

    pub fn revoke_installation_token(&self, token: &str) -> Result<(), (String, String)> {
        let url = format!("{}/installation/token", self.api_base);
        self.agent
            .delete(&url)
            .set("Authorization", &format!("Bearer {}", token))
            .set("Accept", "application/vnd.github+json")
            .set("User-Agent", "GitHub-Token-Manager-Rust/0.1")
            .set("X-GitHub-Api-Version", "2022-11-28")
            .call()
            .map_err(Self::map_err)?;
        Ok(())
    }

    pub fn oauth_device_flow(&self, client_id: &str, scope: &str) -> Result<String, (String, String)> {
        eprintln!("{}", OAUTH_FULL_ACCOUNT_WARNING);
        let code_url = format!("{}/login/device/code", self.oauth_base);
        let code_resp = self
            .agent
            .post(&code_url)
            .set("Accept", "application/json")
            .set("User-Agent", "GitHub-Token-Manager-Rust/0.1")
            .send_form(&[("client_id", client_id), ("scope", scope)])
            .map_err(Self::map_err)?;
        let code_val: Value = code_resp
            .into_json()
            .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Respuesta no JSON en device code: {}", e)))?;
        let device_code = code_val
            .get("device_code")
            .and_then(|v| v.as_str())
            .ok_or_else(|| ("AUTH_ERROR".to_string(), "Falta device_code en respuesta de GitHub".to_string()))?
            .to_string();
        let user_code = code_val.get("user_code").and_then(|v| v.as_str()).unwrap_or("");
        let uri = code_val
            .get("verification_uri")
            .and_then(|v| v.as_str())
            .unwrap_or("https://github.com/login/device");
        let interval = code_val.get("interval").and_then(|v| v.as_u64()).unwrap_or(5).max(5);
        let expires_in = code_val.get("expires_in").and_then(|v| v.as_u64()).unwrap_or(600);

        eprintln!("Abre: {}", uri);
        eprintln!("Código: {}", user_code);
        eprintln!("Esperando tu autorización en el navegador...");

        let token_url = format!("{}/login/oauth/access_token", self.oauth_base);
        let deadline = SystemTime::now() + Duration::from_secs(expires_in);
        loop {
            thread::sleep(Duration::from_secs(interval));
            if SystemTime::now() > deadline {
                return Err(("AUTH_ERROR".to_string(), "El código de autorización ha caducado".to_string()));
            }
            let poll_resp = self
                .agent
                .post(&token_url)
                .set("Accept", "application/json")
                .set("User-Agent", "GitHub-Token-Manager-Rust/0.1")
                .send_form(&[
                    ("client_id", client_id),
                    ("device_code", &device_code),
                    ("grant_type", "urn:ietf:params:oauth:grant-type:device_code"),
                ])
                .map_err(Self::map_err)?;
            let val: Value = poll_resp
                .into_json()
                .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Respuesta no JSON en access_token: {}", e)))?;
            if let Some(tok) = val.get("access_token").and_then(|v| v.as_str()) {
                return Ok(tok.to_string());
            }
            if let Some(err) = val.get("error").and_then(|v| v.as_str()) {
                if err == "access_denied" || err == "expired_token" {
                    return Err(("AUTH_ERROR".to_string(), format!("Autorización rechazada ({})", err)));
                }
            }
        }
    }
}
