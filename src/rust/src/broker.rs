//! Servicio local aislado gtm-broker para custodia Nivel 3 del .pem (ADR-0009, Fase R4).

use std::fs;
use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::time::Duration;

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

use crate::crypto::{load_pem_from_path, random_bytes, sign_app_jwt};
use crate::session::{dpapi_or_plain_protect, dpapi_or_plain_unprotect};
use crate::sha256::constant_time_eq;

#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct BrokerDescriptor {
    pub host: String,
    pub port: u16,
    pub auth_secret: String,
}

pub struct BrokerDescriptorStore {
    dir: PathBuf,
    path: PathBuf,
}

impl BrokerDescriptorStore {
    pub fn new(data_dir: &Path, profile: &str) -> Self {
        let suffix = if profile == "default" {
            String::new()
        } else {
            format!("_{}", profile)
        };
        Self {
            dir: data_dir.to_path_buf(),
            path: data_dir.join(format!("broker{}.dat", suffix)),
        }
    }

    pub fn save(&self, desc: &BrokerDescriptor) -> Result<(), (String, String)> {
        fs::create_dir_all(&self.dir)
            .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Error creando data_dir: {}", e)))?;
        let raw = serde_json::to_vec(desc)
            .map_err(|e| ("INTERNAL_ERROR".to_string(), format!("Error serializando broker: {}", e)))?;
        dpapi_or_plain_protect(&raw, &self.path).map_err(|e| ("INTERNAL_ERROR".to_string(), e))?;
        Ok(())
    }

    pub fn load(&self) -> Option<BrokerDescriptor> {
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

fn hex_lower(bytes: &[u8]) -> String {
    let mut s = String::with_capacity(bytes.len() * 2);
    for b in bytes {
        s.push_str(&format!("{:02x}", b));
    }
    s
}

pub fn query_broker(desc: &BrokerDescriptor, payload: &Value) -> Result<Value, String> {
    let addr = format!("{}:{}", desc.host, desc.port);
    let mut stream = TcpStream::connect(&addr).map_err(|e| format!("No se pudo conectar al broker: {}", e))?;
    let _ = stream.set_read_timeout(Some(Duration::from_secs(5)));
    let _ = stream.set_write_timeout(Some(Duration::from_secs(5)));
    let body = serde_json::to_vec(payload).map_err(|e| e.to_string())?;
    stream.write_all(&body).map_err(|e| e.to_string())?;
    let _ = stream.shutdown(std::net::Shutdown::Write);
    let mut buf = Vec::new();
    stream.read_to_end(&mut buf).map_err(|e| e.to_string())?;
    serde_json::from_slice(&buf).map_err(|e| e.to_string())
}

pub fn broker_status(data_dir: &Path, profile: &str) -> Value {
    let store = BrokerDescriptorStore::new(data_dir, profile);
    let Some(desc) = store.load() else {
        return json!({"running": false});
    };
    let req = json!({"auth": desc.auth_secret, "action": "status"});
    match query_broker(&desc, &req) {
        Ok(val) if val.get("ok").and_then(|v| v.as_bool()) == Some(true) => {
            json!({"running": true, "host": desc.host, "port": desc.port})
        }
        _ => json!({"running": false}),
    }
}

#[allow(dead_code)]
pub fn broker_sign_jwt(data_dir: &Path, profile: &str, app_id: &str) -> Option<String> {
    let store = BrokerDescriptorStore::new(data_dir, profile);
    let desc = store.load()?;
    let req = json!({"auth": desc.auth_secret, "action": "sign_jwt", "app_id": app_id});
    let resp = query_broker(&desc, &req).ok()?;
    if resp.get("ok").and_then(|v| v.as_bool()) == Some(true) {
        resp.get("jwt").and_then(|v| v.as_str()).map(ToString::to_string)
    } else {
        None
    }
}

pub fn handle_broker_stream(
    mut stream: TcpStream,
    pem_path: &Path,
    auth_secret: &str,
    port: u16,
) {
    let mut buf = [0u8; 8192];
    let n = match stream.read(&mut buf) {
        Ok(n) if n > 0 => n,
        _ => return,
    };
    let resp = match serde_json::from_slice::<Value>(&buf[..n]) {
        Ok(req) => {
            let auth = req.get("auth").and_then(|v| v.as_str()).unwrap_or("");
            if !constant_time_eq(auth, auth_secret) {
                json!({"ok": false, "error": "UNAUTHORIZED"})
            } else {
                match req.get("action").and_then(|v| v.as_str()) {
                    Some("status") => json!({"ok": true, "status": "running", "port": port}),
                    Some("sign_jwt") => {
                        let app_id = req.get("app_id").and_then(|v| v.as_str()).unwrap_or("").trim();
                        if app_id.is_empty() {
                            json!({"ok": false, "error": "MISSING_APP_ID"})
                        } else {
                            match load_pem_from_path(pem_path, None)
                                .and_then(|pem| sign_app_jwt(app_id, &pem))
                            {
                                Ok(jwt) => json!({"ok": true, "jwt": jwt}),
                                Err(e) => json!({"ok": false, "error": e}),
                            }
                        }
                    }
                    _ => json!({"ok": false, "error": "UNKNOWN_ACTION"}),
                }
            }
        }
        Err(_) => json!({"ok": false, "error": "INVALID_JSON"}),
    };
    if let Ok(out) = serde_json::to_vec(&resp) {
        let _ = stream.write_all(&out);
    }
}

pub fn broker_start_foreground(
    data_dir: &Path,
    profile: &str,
    pem_path: &Path,
    port: u16,
) -> Result<(), (String, String)> {
    if !pem_path.is_file() {
        return Err(("NOT_FOUND".to_string(), format!("No existe la clave .pem: {}", pem_path.display())));
    }
    let mut secret_bytes = [0u8; 32];
    random_bytes(&mut secret_bytes).map_err(|e| ("INTERNAL_ERROR".to_string(), e))?;
    let auth_secret = hex_lower(&secret_bytes);

    let listener = TcpListener::bind(("127.0.0.1", port))
        .map_err(|e| ("CONFIG_ERROR".to_string(), format!("No se pudo abrir puerto {}: {}", port, e)))?;
    let actual_port = listener
        .local_addr()
        .map_err(|e| ("INTERNAL_ERROR".to_string(), e.to_string()))?
        .port();

    let store = BrokerDescriptorStore::new(data_dir, profile);
    store.save(&BrokerDescriptor {
        host: "127.0.0.1".to_string(),
        port: actual_port,
        auth_secret: auth_secret.clone(),
    })?;

    let banner = json!({
        "schema": "gtm/v1",
        "ok": true,
        "data": {
            "running": true,
            "host": "127.0.0.1",
            "port": actual_port,
            "profile": profile,
        }
    });
    println!("{}", serde_json::to_string_pretty(&banner).unwrap_or_else(|_| "{}".to_string()));

    for conn in listener.incoming().flatten() {
        handle_broker_stream(conn, pem_path, &auth_secret, actual_port);
    }
    store.clear();
    Ok(())
}
