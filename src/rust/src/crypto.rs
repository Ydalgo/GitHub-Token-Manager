//! Custodia .pem (Nivel 1 DPAPI/0600, Nivel 2 AES-256-GCM) y firma JWT RS256 (Fase R2).

use std::fs;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use aes_gcm::aead::{Aead, Payload};
use aes_gcm::{Aes256Gcm, KeyInit, Nonce};
use hmac::Hmac;
use pbkdf2::pbkdf2;
use sha2::Sha256;

use crate::session::{dpapi_or_plain_protect, dpapi_or_plain_unprotect};

const DPAPI_PREFIX: &[u8] = b"GTMPEM_DPAPI1:";
const POSIX_PREFIX: &[u8] = b"GTMPEM_POSIX1:";
const GTMENC_MAGIC: &[u8] = b"GTMENC1";

pub fn base64url_encode(input: &[u8]) -> String {
    const TABLE: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
    let mut out = String::with_capacity(((input.len() + 2) / 3) * 4);
    for chunk in input.chunks(3) {
        let b0 = chunk[0] as u32;
        let b1 = if chunk.len() > 1 { chunk[1] as u32 } else { 0 };
        let b2 = if chunk.len() > 2 { chunk[2] as u32 } else { 0 };
        let triple = (b0 << 16) | (b1 << 8) | b2;
        out.push(TABLE[((triple >> 18) & 0x3F) as usize] as char);
        out.push(TABLE[((triple >> 12) & 0x3F) as usize] as char);
        if chunk.len() > 1 {
            out.push(TABLE[((triple >> 6) & 0x3F) as usize] as char);
        }
        if chunk.len() > 2 {
            out.push(TABLE[(triple & 0x3F) as usize] as char);
        }
    }
    out
}

pub fn base64_decode(input: &str) -> Result<Vec<u8>, String> {
    fn val(b: u8) -> Option<u32> {
        match b {
            b'A'..=b'Z' => Some((b - b'A') as u32),
            b'a'..=b'z' => Some((b - b'a' + 26) as u32),
            b'0'..=b'9' => Some((b - b'0' + 52) as u32),
            b'+' => Some(62),
            b'/' => Some(63),
            _ => None,
        }
    }
    let clean: Vec<u8> = input.bytes().filter(|b| !b.is_ascii_whitespace()).collect();
    if clean.len() % 4 != 0 {
        return Err("Base64 con longitud inválida".to_string());
    }
    let mut out = Vec::with_capacity((clean.len() / 4) * 3);
    for chunk in clean.chunks(4) {
        let a = val(chunk[0]).ok_or("Carácter Base64 inválido")?;
        let b = val(chunk[1]).ok_or("Carácter Base64 inválido")?;
        let c = if chunk[2] == b'=' { 0 } else { val(chunk[2]).ok_or("Carácter Base64 inválido")? };
        let d = if chunk[3] == b'=' { 0 } else { val(chunk[3]).ok_or("Carácter Base64 inválido")? };
        let triple = (a << 18) | (b << 12) | (c << 6) | d;
        out.push(((triple >> 16) & 0xFF) as u8);
        if chunk[2] != b'=' {
            out.push(((triple >> 8) & 0xFF) as u8);
        }
        if chunk[3] != b'=' {
            out.push((triple & 0xFF) as u8);
        }
    }
    Ok(out)
}

pub fn validate_pem(data: &[u8]) -> Result<(), String> {
    let has_begin = data.windows(10).any(|w| w == b"-----BEGIN");
    let has_key = data.windows(11).any(|w| w == b"PRIVATE KEY");
    if !has_begin || !has_key {
        return Err("El archivo indicado no contiene una clave privada en formato PEM".to_string());
    }
    Ok(())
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
pub fn random_bytes(buf: &mut [u8]) -> Result<(), String> {
    #[link(name = "bcrypt")]
    extern "system" {
        fn BCryptGenRandom(hAlgorithm: *mut std::ffi::c_void, pbBuffer: *mut u8, cbBuffer: u32, dwFlags: u32) -> i32;
    }
    const BCRYPT_USE_SYSTEM_PREFERRED_RNG: u32 = 0x00000002;
    let status = unsafe {
        BCryptGenRandom(
            std::ptr::null_mut(),
            buf.as_mut_ptr(),
            buf.len() as u32,
            BCRYPT_USE_SYSTEM_PREFERRED_RNG,
        )
    };
    if status != 0 {
        return Err(format!("BCryptGenRandom falló (0x{:08x})", status));
    }
    Ok(())
}

#[cfg(unix)]
pub fn random_bytes(buf: &mut [u8]) -> Result<(), String> {
    use std::io::Read;
    let mut f = fs::File::open("/dev/urandom").map_err(|e| format!("No se pudo abrir /dev/urandom: {}", e))?;
    f.read_exact(buf)
        .map_err(|e| format!("Error leyendo /dev/urandom: {}", e))
}

pub fn encrypt_gtmenc_bytes(plaintext: &[u8], master_secret: &[u8]) -> Result<Vec<u8>, String> {
    let mut salt = [0u8; 16];
    let mut nonce_bytes = [0u8; 12];
    random_bytes(&mut salt)?;
    random_bytes(&mut nonce_bytes)?;

    let mut derived = [0u8; 32];
    pbkdf2::<Hmac<Sha256>>(master_secret, &salt, 200_000, &mut derived)
        .map_err(|_| "Error derivando clave PBKDF2".to_string())?;
    let cipher = Aes256Gcm::new_from_slice(&derived).map_err(|_| "Clave AES-256 inválida".to_string())?;
    let nonce = Nonce::from_slice(&nonce_bytes);
    let ciphertext = cipher
        .encrypt(
            nonce,
            Payload {
                msg: plaintext,
                aad: GTMENC_MAGIC,
            },
        )
        .map_err(|_| "Error cifrando paquete GTMENC1".to_string())?;

    let mut out = Vec::with_capacity(GTMENC_MAGIC.len() + 16 + 12 + ciphertext.len());
    out.extend_from_slice(GTMENC_MAGIC);
    out.extend_from_slice(&salt);
    out.extend_from_slice(&nonce_bytes);
    out.extend_from_slice(&ciphertext);
    Ok(out)
}

pub fn decrypt_gtmenc_bytes(raw: &[u8], master_secret: &[u8]) -> Result<Vec<u8>, String> {
    let header_len = GTMENC_MAGIC.len() + 16 + 12;
    if raw.len() <= header_len || !raw.starts_with(GTMENC_MAGIC) {
        return Err("El archivo cifrado no tiene formato GTMENC1 válido".to_string());
    }
    let salt = &raw[GTMENC_MAGIC.len()..GTMENC_MAGIC.len() + 16];
    let nonce_bytes = &raw[GTMENC_MAGIC.len() + 16..header_len];
    let ciphertext = &raw[header_len..];

    let mut derived = [0u8; 32];
    pbkdf2::<Hmac<Sha256>>(master_secret, salt, 200_000, &mut derived)
        .map_err(|_| "Error derivando clave PBKDF2".to_string())?;
    let cipher = Aes256Gcm::new_from_slice(&derived).map_err(|_| "Clave AES-256 inválida".to_string())?;
    let nonce = Nonce::from_slice(nonce_bytes);
    cipher
        .decrypt(
            nonce,
            Payload {
                msg: ciphertext,
                aad: GTMENC_MAGIC,
            },
        )
        .map_err(|_| "No se pudo descifrar el paquete: clave incorrecta o archivo dañado".to_string())
}

pub fn decrypt_gtmenc(raw: &[u8], passphrase: &str) -> Result<Vec<u8>, String> {
    decrypt_gtmenc_bytes(raw, passphrase.as_bytes())
}

pub struct PemUnlockSessionStore {
    path: PathBuf,
}

impl PemUnlockSessionStore {
    pub fn new(data_dir: &Path, profile: &str) -> Self {
        let suffix = if profile == "default" {
            String::new()
        } else {
            format!("_{}", profile)
        };
        Self {
            path: data_dir.join(format!("pem_unlock{}.dat", suffix)),
        }
    }

    pub fn unlock(&self, l2_path: &Path, passphrase: &str, ttl_secs: u64) -> Result<u64, String> {
        if !(60..=43200).contains(&ttl_secs) {
            return Err("El TTL de jornada debe estar entre 60 y 43200 segundos".to_string());
        }
        let raw_l2 = fs::read(l2_path).map_err(|e| format!("No se pudo leer '{}': {}", l2_path.display(), e))?;
        let pem = decrypt_gtmenc(&raw_l2, passphrase)?;
        validate_pem(&pem)?;

        let now = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
        let exp = now + ttl_secs;
        let payload = serde_json::json!({ "passphrase": passphrase, "expires_at_unix": exp }).to_string();
        dpapi_or_plain_protect(payload.as_bytes(), &self.path)?;
        Ok(exp)
    }

    pub fn lock(&self) -> bool {
        let existed = self.path.is_file();
        let _ = fs::remove_file(&self.path);
        existed
    }

    pub fn load_passphrase(&self) -> Option<String> {
        if !self.path.is_file() {
            return None;
        }
        let plain = dpapi_or_plain_unprotect(&self.path).ok()?;
        let val: serde_json::Value = serde_json::from_slice(&plain).ok()?;
        let now = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
        if let Some(exp) = val.get("expires_at_unix").and_then(|v| v.as_u64()) {
            if now >= exp {
                let _ = fs::remove_file(&self.path);
                return None;
            }
        }
        val.get("passphrase").and_then(|v| v.as_str()).map(str::to_string)
    }
}

pub fn load_pem_from_path(path: &Path, unlock_store: Option<&PemUnlockSessionStore>) -> Result<Vec<u8>, String> {
    if !path.is_file() {
        return Err(format!("No se encuentra la clave privada en: {}", path.display()));
    }
    let raw = fs::read(path).map_err(|e| format!("No se pudo leer la clave privada: {}", e))?;
    if path.file_name().and_then(|n| n.to_str()).unwrap_or("").ends_with(".pem.l2") {
        let pass = unlock_store
            .and_then(|s| s.load_passphrase())
            .ok_or_else(|| "Clave Nivel 2 bloqueada o jornada caducada. Usa: gtm app unlock --passphrase ...".to_string())?;
        let plain = decrypt_gtmenc(&raw, &pass)?;
        validate_pem(&plain)?;
        return Ok(plain);
    }
    if raw.starts_with(DPAPI_PREFIX) {
        #[cfg(windows)]
        {
            // Para .pem.dat, usamos win_dpapi sobre el contenido tras el prefijo
            let cipher = &raw[DPAPI_PREFIX.len()..];
            let plain = dpapi_unprotect_slice(cipher)?;
            validate_pem(&plain)?;
            return Ok(plain);
        }
        #[cfg(not(windows))]
        {
            return Err("Este .pem.dat fue cifrado con Windows DPAPI".to_string());
        }
    }
    if raw.starts_with(POSIX_PREFIX) {
        let b64 = std::str::from_utf8(&raw[POSIX_PREFIX.len()..]).map_err(|_| "PEM sellado inválido".to_string())?;
        let plain = base64_decode(b64)?;
        validate_pem(&plain)?;
        return Ok(plain);
    }
    validate_pem(&raw)?;
    Ok(raw)
}

#[cfg(windows)]
fn dpapi_unprotect_slice(cipher: &[u8]) -> Result<Vec<u8>, String> {
    use core::ffi::c_void;
    use std::ptr;
    use std::slice;

    #[repr(C)]
    struct DataBlob {
        cb_data: u32,
        pb_data: *mut u8,
    }
    #[link(name = "crypt32")]
    extern "system" {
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
        CryptUnprotectData(&in_blob, ptr::null_mut(), ptr::null(), ptr::null_mut(), ptr::null_mut(), 0x01, &mut out_blob)
    };
    if ok == 0 {
        return Err("No se pudo descifrar la clave privada DPAPI".to_string());
    }
    let res = unsafe { slice::from_raw_parts(out_blob.pb_data, out_blob.cb_data as usize).to_vec() };
    unsafe {
        LocalFree(out_blob.pb_data as *mut c_void);
    }
    Ok(res)
}

#[cfg(windows)]
fn sign_rs256_platform(pem_bytes: &[u8], signing_input: &[u8]) -> Result<Vec<u8>, String> {
    use core::ffi::c_void;
    use std::ptr;

    const X509_ASN_ENCODING: u32 = 0x00000001;
    const PKCS_7_ASN_ENCODING: u32 = 0x00010000;
    const CRYPT_STRING_BASE64HEADER: u32 = 0x00000000;
    const PKCS_RSA_PRIVATE_KEY: usize = 43;
    const PKCS_PRIVATE_KEY_INFO: usize = 44;
    const PROV_RSA_AES: u32 = 24;
    const CRYPT_VERIFYCONTEXT: u32 = 0xF0000000;
    const CALG_SHA_256: u32 = 0x0000800c;
    const AT_KEYEXCHANGE: u32 = 1;

    #[repr(C)]
    struct CryptAlgorithmIdentifier {
        psz_obj_id: *mut i8,
        parameters: CryptDataBlob,
    }
    #[repr(C)]
    struct CryptDataBlob {
        cb_data: u32,
        pb_data: *mut u8,
    }
    #[repr(C)]
    struct CryptPrivateKeyInfo {
        version: u32,
        algorithm: CryptAlgorithmIdentifier,
        private_key: CryptDataBlob,
        p_attributes: *mut c_void,
    }

    #[link(name = "crypt32")]
    extern "system" {
        fn CryptStringToBinaryA(
            psz_string: *const u8,
            cch_string: u32,
            dw_flags: u32,
            pb_binary: *mut u8,
            pcb_binary: *mut u32,
            pdw_skip: *mut u32,
            pdw_flags: *mut u32,
        ) -> i32;
        fn CryptDecodeObjectEx(
            dw_cert_encoding_type: u32,
            lpsz_struct_type: *const c_void,
            pb_encoded: *const u8,
            cb_encoded: u32,
            dw_flags: u32,
            p_decode_para: *mut c_void,
            pv_struct_info: *mut c_void,
            pcb_struct_info: *mut u32,
        ) -> i32;
    }

    #[link(name = "advapi32")]
    extern "system" {
        fn CryptAcquireContextW(
            ph_prov: *mut usize,
            sz_container: *const u16,
            sz_provider: *const u16,
            dw_prov_type: u32,
            dw_flags: u32,
        ) -> i32;
        fn CryptImportKey(
            h_prov: usize,
            pb_data: *const u8,
            dw_data_len: u32,
            h_pub_key: usize,
            dw_flags: u32,
            ph_key: *mut usize,
        ) -> i32;
        fn CryptCreateHash(
            h_prov: usize,
            algid: u32,
            h_key: usize,
            dw_flags: u32,
            ph_hash: *mut usize,
        ) -> i32;
        fn CryptHashData(h_hash: usize, pb_data: *const u8, dw_data_len: u32, dw_flags: u32) -> i32;
        fn CryptSignHashW(
            h_hash: usize,
            dw_key_spec: u32,
            sz_description: *const u16,
            dw_flags: u32,
            pb_signature: *mut u8,
            pdw_sig_len: *mut u32,
        ) -> i32;
        fn CryptDestroyHash(h_hash: usize) -> i32;
        fn CryptDestroyKey(h_key: usize) -> i32;
        fn CryptReleaseContext(h_prov: usize, dw_flags: u32) -> i32;
    }

    // 1. PEM -> DER
    let mut der_len: u32 = 0;
    let ok1 = unsafe {
        CryptStringToBinaryA(
            pem_bytes.as_ptr(),
            pem_bytes.len() as u32,
            CRYPT_STRING_BASE64HEADER,
            ptr::null_mut(),
            &mut der_len,
            ptr::null_mut(),
            ptr::null_mut(),
        )
    };
    if ok1 == 0 || der_len == 0 {
        return Err("No se pudo decodificar el archivo PEM".to_string());
    }
    let mut der = vec![0u8; der_len as usize];
    let ok2 = unsafe {
        CryptStringToBinaryA(
            pem_bytes.as_ptr(),
            pem_bytes.len() as u32,
            CRYPT_STRING_BASE64HEADER,
            der.as_mut_ptr(),
            &mut der_len,
            ptr::null_mut(),
            ptr::null_mut(),
        )
    };
    if ok2 == 0 {
        return Err("Error extrayendo DER del PEM".to_string());
    }
    der.truncate(der_len as usize);

    // 2. Si es PKCS#8 ("BEGIN PRIVATE KEY"), extraer PKCS#1 interno
    let mut pkcs1_der = der.clone();
    if pem_bytes.windows(21).any(|w| w == b"-----BEGIN PRIVATE KEY") {
        let mut info_len: u32 = 0;
        let ok_p8 = unsafe {
            CryptDecodeObjectEx(
                X509_ASN_ENCODING | PKCS_7_ASN_ENCODING,
                PKCS_PRIVATE_KEY_INFO as *const c_void,
                der.as_ptr(),
                der.len() as u32,
                0,
                ptr::null_mut(),
                ptr::null_mut(),
                &mut info_len,
            )
        };
        if ok_p8 != 0 && info_len > 0 {
            let mut info_buf = vec![0u8; info_len as usize];
            let ok_p8_2 = unsafe {
                CryptDecodeObjectEx(
                    X509_ASN_ENCODING | PKCS_7_ASN_ENCODING,
                    PKCS_PRIVATE_KEY_INFO as *const c_void,
                    der.as_ptr(),
                    der.len() as u32,
                    0,
                    ptr::null_mut(),
                    info_buf.as_mut_ptr() as *mut c_void,
                    &mut info_len,
                )
            };
            if ok_p8_2 != 0 {
                let pki = unsafe { &*(info_buf.as_ptr() as *const CryptPrivateKeyInfo) };
                pkcs1_der = unsafe { std::slice::from_raw_parts(pki.private_key.pb_data, pki.private_key.cb_data as usize).to_vec() };
            }
        }
    }

    // 3. PKCS#1 DER -> PRIVATEKEYBLOB
    let mut blob_len: u32 = 0;
    let ok_dec = unsafe {
        CryptDecodeObjectEx(
            X509_ASN_ENCODING | PKCS_7_ASN_ENCODING,
            PKCS_RSA_PRIVATE_KEY as *const c_void,
            pkcs1_der.as_ptr(),
            pkcs1_der.len() as u32,
            0,
            ptr::null_mut(),
            ptr::null_mut(),
            &mut blob_len,
        )
    };
    if ok_dec == 0 || blob_len == 0 {
        return Err("La clave privada RSA no tiene un formato PKCS#1/PKCS#8 válido".to_string());
    }
    let mut key_blob = vec![0u8; blob_len as usize];
    let ok_dec2 = unsafe {
        CryptDecodeObjectEx(
            X509_ASN_ENCODING | PKCS_7_ASN_ENCODING,
            PKCS_RSA_PRIVATE_KEY as *const c_void,
            pkcs1_der.as_ptr(),
            pkcs1_der.len() as u32,
            0,
            ptr::null_mut(),
            key_blob.as_mut_ptr() as *mut c_void,
            &mut blob_len,
        )
    };
    if ok_dec2 == 0 {
        return Err("Error decodificando PRIVATEKEYBLOB".to_string());
    }

    // 4. Importar clave y firmar SHA-256
    let mut h_prov: usize = 0;
    if unsafe { CryptAcquireContextW(&mut h_prov, ptr::null(), ptr::null(), PROV_RSA_AES, CRYPT_VERIFYCONTEXT) } == 0 {
        return Err("CryptAcquireContextW falló".to_string());
    }
    let mut h_key: usize = 0;
    if unsafe { CryptImportKey(h_prov, key_blob.as_ptr(), blob_len, 0, 0, &mut h_key) } == 0 {
        unsafe { CryptReleaseContext(h_prov, 0) };
        return Err("CryptImportKey falló al importar la clave RSA".to_string());
    }
    let mut h_hash: usize = 0;
    if unsafe { CryptCreateHash(h_prov, CALG_SHA_256, 0, 0, &mut h_hash) } == 0 {
        unsafe {
            CryptDestroyKey(h_key);
            CryptReleaseContext(h_prov, 0);
        }
        return Err("CryptCreateHash falló".to_string());
    }
    let _ = unsafe { CryptHashData(h_hash, signing_input.as_ptr(), signing_input.len() as u32, 0) };
    let mut sig_len: u32 = 0;
    let _ = unsafe { CryptSignHashW(h_hash, AT_KEYEXCHANGE, ptr::null(), 0, ptr::null_mut(), &mut sig_len) };
    let mut sig = vec![0u8; sig_len as usize];
    let ok_sig = unsafe { CryptSignHashW(h_hash, AT_KEYEXCHANGE, ptr::null(), 0, sig.as_mut_ptr(), &mut sig_len) };
    unsafe {
        CryptDestroyHash(h_hash);
        CryptDestroyKey(h_key);
        CryptReleaseContext(h_prov, 0);
    }
    if ok_sig == 0 {
        return Err("CryptSignHashW falló al firmar JWT RS256".to_string());
    }
    sig.truncate(sig_len as usize);
    // CryptoAPI devuelve firma en little-endian; JWT RS256 requiere big-endian
    sig.reverse();
    Ok(sig)
}

#[cfg(not(windows))]
fn sign_rs256_platform(pem_bytes: &[u8], signing_input: &[u8]) -> Result<Vec<u8>, String> {
    use std::io::Write;
    use std::process::{Command, Stdio};
    // En POSIX invocamos `openssl dgst -sha256 -sign` usando stdin/archivo temporal o OpenSSL del sistema
    let mut tmp = tempfile::NamedTempFile::new().map_err(|e| format!("Error creando temporal: {}", e))?;
    tmp.write_all(pem_bytes).map_err(|e| format!("Error escribiendo PEM temporal: {}", e))?;
    let mut child = Command::new("openssl")
        .args(["dgst", "-sha256", "-sign"])
        .arg(tmp.path())
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("No se pudo lanzar openssl: {}", e))?;
    if let Some(mut stdin) = child.stdin.take() {
        let _ = stdin.write_all(signing_input);
    }
    let out = child.wait_with_output().map_err(|e| format!("Error esperando openssl: {}", e))?;
    if !out.status.success() {
        return Err(format!("openssl falló: {}", String::from_utf8_lossy(&out.stderr)));
    }
    Ok(out.stdout)
}

pub fn sign_app_jwt(app_id: &str, pem_bytes: &[u8]) -> Result<String, String> {
    let now = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
    let header = base64url_encode(br#"{"alg":"RS256","typ":"JWT"}"#);
    let claims = format!(
        "{{\"iat\":{},\"exp\":{},\"iss\":\"{}\"}}",
        now.saturating_sub(60),
        now + 540,
        app_id.trim()
    );
    let payload = base64url_encode(claims.as_bytes());
    let signing_input = format!("{}.{}", header, payload);
    let sig = sign_rs256_platform(pem_bytes, signing_input.as_bytes())?;
    Ok(format!("{}.{}", signing_input, base64url_encode(&sig)))
}
