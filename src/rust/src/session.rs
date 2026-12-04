//! Custodia segura de sesión (DPAPI en Windows / 0600 en POSIX), perfiles y enlaces (Fase R1).

use std::collections::BTreeMap;
use std::env;
use std::fs;
use std::io;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

pub fn normalize_profile(raw: &str) -> Result<String, String> {
    let clean = raw.trim();
    if clean.is_empty() || clean.len() > 32 {
        return Err("El nombre de perfil debe tener entre 1 y 32 caracteres [a-z0-9_-]".to_string());
    }
    let mut chars = clean.bytes();
    let first = chars.next().unwrap();
    if !(first.is_ascii_lowercase() || first.is_ascii_digit()) {
        return Err("El perfil debe empezar por letra minúscula o dígito [a-z0-9]".to_string());
    }
    if !chars.all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_' || b == b'-') {
        return Err("El perfil solo puede contener [a-z0-9_-]".to_string());
    }
    Ok(clean.to_string())
}

pub fn base64_encode(input: &[u8]) -> String {
    const TABLE: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity(((input.len() + 2) / 3) * 4);
    for chunk in input.chunks(3) {
        let b0 = chunk[0] as u32;
        let b1 = if chunk.len() > 1 { chunk[1] as u32 } else { 0 };
        let b2 = if chunk.len() > 2 { chunk[2] as u32 } else { 0 };
        let triple = (b0 << 16) | (b1 << 8) | b2;
        out.push(TABLE[((triple >> 18) & 0x3F) as usize] as char);
        out.push(TABLE[((triple >> 12) & 0x3F) as usize] as char);
        out.push(if chunk.len() > 1 { TABLE[((triple >> 6) & 0x3F) as usize] as char } else { '=' });
        out.push(if chunk.len() > 2 { TABLE[(triple & 0x3F) as usize] as char } else { '=' });
    }
    out
}

#[cfg(windows)]
mod win_dpapi {
    use core::ffi::c_void;
    use std::ptr;
    use std::slice;

    #[repr(C)]
    struct DataBlob {
        cb_data: u32,
        pb_data: *mut u8,
    }

    #[link(name = "crypt32")]
    #[allow(dead_code)]
    extern "system" {
        fn CryptProtectData(
            p_data_in: *const DataBlob,
            sz_data_descr: *const u16,
            p_optional_entropy: *const DataBlob,
            pv_reserved: *mut c_void,
            p_prompt_struct: *mut c_void,
            dw_flags: u32,
            p_data_out: *mut DataBlob,
        ) -> i32;

        fn CryptUnprotectData(
            p_data_in: *const DataBlob,
            ppsz_data_descr: *mut *mut u16,
            p_optional_entropy: *const DataBlob,
            pv_reserved: *mut c_void,
            p_prompt_struct: *mut c_void,
            dw_flags: u32,
            p_data_out: *mut DataBlob,
        ) -> i32;
    }

    #[link(name = "kernel32")]
    extern "system" {
        fn LocalFree(h_mem: *mut c_void) -> *mut c_void;
    }

    #[allow(dead_code)]
    pub fn protect(plain: &[u8]) -> Result<Vec<u8>, String> {
        let mut in_buf = plain.to_vec();
        let in_blob = DataBlob {
            cb_data: in_buf.len() as u32,
            pb_data: in_buf.as_mut_ptr(),
        };
        let mut out_blob = DataBlob {
            cb_data: 0,
            pb_data: ptr::null_mut(),
        };
        let ok = unsafe {
            CryptProtectData(
                &in_blob,
                ptr::null(),
                ptr::null(),
                ptr::null_mut(),
                ptr::null_mut(),
                0x01, // CRYPTPROTECT_UI_FORBIDDEN
                &mut out_blob,
            )
        };
        if ok == 0 {
            return Err("CryptProtectData falló al cifrar la sesión".to_string());
        }
        let result = unsafe { slice::from_raw_parts(out_blob.pb_data, out_blob.cb_data as usize).to_vec() };
        unsafe {
            LocalFree(out_blob.pb_data as *mut c_void);
        }
        Ok(result)
    }

    pub fn unprotect(cipher: &[u8]) -> Result<Vec<u8>, String> {
        let mut in_buf = cipher.to_vec();
        let in_blob = DataBlob {
            cb_data: in_buf.len() as u32,
            pb_data: in_buf.as_mut_ptr(),
        };
        let mut out_blob = DataBlob {
            cb_data: 0,
            pb_data: ptr::null_mut(),
        };
        let ok = unsafe {
            CryptUnprotectData(
                &in_blob,
                ptr::null_mut(),
                ptr::null(),
                ptr::null_mut(),
                ptr::null_mut(),
                0x01,
                &mut out_blob,
            )
        };
        if ok == 0 {
            return Err("CryptUnprotectData falló: sesión dañada o de otro usuario".to_string());
        }
        let result = unsafe { slice::from_raw_parts(out_blob.pb_data, out_blob.cb_data as usize).to_vec() };
        unsafe {
            LocalFree(out_blob.pb_data as *mut c_void);
        }
        Ok(result)
    }
}

#[allow(dead_code)]
pub fn dpapi_or_plain_protect(plain: &[u8], path: &Path) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("No se pudo crear directorio: {}", e))?;
    }
    #[cfg(windows)]
    {
        let enc = win_dpapi::protect(plain)?;
        fs::write(path, enc).map_err(|e| format!("Error escribiendo sesión: {}", e))?;
        Ok(())
    }
    #[cfg(not(windows))]
    {
        use std::os::unix::fs::PermissionsExt;
        fs::write(path, plain).map_err(|e| format!("Error escribiendo sesión: {}", e))?;
        fs::set_permissions(path, fs::Permissions::from_mode(0o600))
            .map_err(|e| format!("Error fijando permisos 0600: {}", e))?;
        Ok(())
    }
}

pub fn dpapi_or_plain_unprotect(path: &Path) -> Result<Vec<u8>, String> {
    let raw = fs::read(path).map_err(|e| format!("No se pudo leer archivo de sesión: {}", e))?;
    #[cfg(windows)]
    {
        match win_dpapi::unprotect(&raw) {
            Ok(plain) => Ok(plain),
            Err(orig_err) => {
                if let Ok(text) = std::str::from_utf8(&raw) {
                    if let Ok(decoded) = crate::crypto::base64_decode(text.trim()) {
                        if let Ok(plain) = win_dpapi::unprotect(&decoded) {
                            return Ok(plain);
                        }
                    }
                }
                Err(orig_err)
            }
        }
    }
    #[cfg(not(windows))]
    {
        Ok(raw)
    }
}

fn unix_now() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0)
}

fn session_ttl_secs() -> u64 {
    env::var("GTM_SESSION_TTL")
        .ok()
        .and_then(|v| v.parse::<u64>().ok())
        .filter(|&n| n > 0)
        .unwrap_or(3600)
}

pub struct SessionStore {
    path: PathBuf,
}

impl SessionStore {
    pub fn new(data_dir: &Path, profile: &str) -> Result<Self, String> {
        let prof = normalize_profile(profile)?;
        let name = if prof == "default" {
            "session.dat".to_string()
        } else {
            format!("session_{}.dat", prof)
        };
        Ok(Self {
            path: data_dir.join(name),
        })
    }

    #[allow(dead_code)]
    pub fn save(&self, token: &str) -> Result<(), String> {
        let clean = token.trim();
        if clean.is_empty() {
            return Err("El token de sesión no puede estar vacío".to_string());
        }
        let payload = format!("{{\"token\":\"{}\",\"saved_at\":{}}}", clean, unix_now());
        dpapi_or_plain_protect(payload.as_bytes(), &self.path)
    }

    pub fn load(&self) -> Result<Option<String>, String> {
        if !self.path.is_file() {
            return Ok(None);
        }
        let plain_bytes = dpapi_or_plain_unprotect(&self.path)?;
        let text = String::from_utf8(plain_bytes).map_err(|_| "Sesión corrupta (UTF-8 inválido)".to_string())?;
        let trimmed = text.trim();
        if trimmed.starts_with('{') {
            if let Ok(val) = serde_json::from_str::<serde_json::Value>(trimmed) {
                let tok = val
                    .get("token")
                    .and_then(|v| v.as_str())
                    .map(str::trim)
                    .filter(|s| !s.is_empty())
                    .ok_or_else(|| "Sesión JSON sin campo 'token'".to_string())?
                    .to_string();
                if let Some(saved_at) = val.get("saved_at").and_then(|v| v.as_u64()) {
                    if unix_now().saturating_sub(saved_at) >= session_ttl_secs() {
                        let _ = fs::remove_file(&self.path);
                        return Ok(None);
                    }
                }
                return Ok(Some(tok));
            }
            let tok = extract_json_str(trimmed, "token")
                .ok_or_else(|| "Sesión JSON sin campo 'token'".to_string())?;
            if let Some(saved_at) = extract_json_u64(trimmed, "saved_at") {
                if unix_now().saturating_sub(saved_at) >= session_ttl_secs() {
                    let _ = fs::remove_file(&self.path);
                    return Ok(None);
                }
            }
            return Ok(Some(tok));
        }
        if trimmed.is_empty() {
            return Ok(None);
        }
        Ok(Some(trimmed.to_string()))
    }

    pub fn clear(&self) -> io::Result<()> {
        if self.path.is_file() {
            fs::remove_file(&self.path)?;
        }
        Ok(())
    }
}

fn extract_json_str(json: &str, key: &str) -> Option<String> {
    let needle = format!("\"{}\":\"", key);
    let start = json.find(&needle)? + needle.len();
    let rest = &json[start..];
    let end = rest.find('"')?;
    Some(rest[..end].to_string())
}

fn extract_json_u64(json: &str, key: &str) -> Option<u64> {
    let needle = format!("\"{}\":", key);
    let start = json.find(&needle)? + needle.len();
    let rest = json[start..].trim_start();
    let digits: String = rest.chars().take_while(|c| c.is_ascii_digit()).collect();
    digits.parse::<u64>().ok()
}

pub struct ProjectBindingStore {
    path: PathBuf,
}

impl ProjectBindingStore {
    pub fn new(data_dir: &Path) -> Self {
        Self {
            path: data_dir.join("bindings.json"),
        }
    }

    pub fn list(&self) -> BTreeMap<String, String> {
        let mut map = BTreeMap::new();
        let Ok(raw) = fs::read_to_string(&self.path) else {
            return map;
        };
        // Parseo seguro de objeto plano {"ruta": "perfil", ...} (soporta ':' en rutas Windows C:\...)
        for line in raw.lines() {
            let t = line.trim().trim_end_matches(',');
            if let Some((k, v)) = t.split_once("\": \"") {
                let k_clean = k.trim().trim_start_matches('"').replace("\\\\", "\\").replace("\\\"", "\"");
                let v_clean = v.trim().trim_end_matches('"').to_string();
                if !k_clean.is_empty() && !v_clean.is_empty() {
                    map.insert(k_clean, v_clean);
                }
            }
        }
        map
    }

    fn write_map(&self, map: &BTreeMap<String, String>) -> Result<(), String> {
        if let Some(parent) = self.path.parent() {
            fs::create_dir_all(parent).map_err(|e| format!("Error creando directorio: {}", e))?;
        }
        let mut lines = Vec::new();
        for (k, v) in map {
            let esc_k = k.replace('\\', "\\\\").replace('"', "\\\"");
            lines.push(format!("  \"{}\": \"{}\"", esc_k, v));
        }
        let content = format!("{{\n{}\n}}\n", lines.join(",\n"));
        fs::write(&self.path, content).map_err(|e| format!("Error guardando bindings.json: {}", e))
    }

    pub fn bind(&self, dir: &Path, profile: &str) -> Result<(String, String), String> {
        let prof = normalize_profile(profile)?;
        let abs = fs::canonicalize(dir).unwrap_or_else(|_| dir.to_path_buf());
        let key = abs.to_string_lossy().into_owned();
        let mut map = self.list();
        map.insert(key.clone(), prof.clone());
        self.write_map(&map)?;
        Ok((key, prof))
    }

    pub fn unbind(&self, dir: &Path) -> Result<bool, String> {
        let abs = fs::canonicalize(dir).unwrap_or_else(|_| dir.to_path_buf());
        let key = abs.to_string_lossy().into_owned();
        let mut map = self.list();
        let removed = map.remove(&key).is_some();
        if removed {
            self.write_map(&map)?;
        }
        Ok(removed)
    }

    pub fn resolve_profile(&self, dir: &Path) -> Option<String> {
        let map = self.list();
        if map.is_empty() {
            return None;
        }
        let mut cur = fs::canonicalize(dir).unwrap_or_else(|_| dir.to_path_buf());
        loop {
            let key = cur.to_string_lossy().into_owned();
            if let Some(prof) = map.get(&key) {
                return Some(prof.clone());
            }
            if !cur.pop() {
                break;
            }
        }
        None
    }
}
