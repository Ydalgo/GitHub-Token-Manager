# Roadmap de portabilidad a binario nativo en Rust

> **Rama de desarrollo:** `feat/rust-port`
> **Crate:** `src/rust/` (`Cargo.toml`)
> **Referencia de arquitectura:** [ADR-0002](DECISIONES/ADR-0002-lenguaje-runtime-portabilidad.md) y [Contrato gtm/v1](PRUEBAS/estrategia_pruebas.md)

---

## 1. Objetivo

Migrar progresivamente la CLI de **GitHub Token Manager** a un único ejecutable nativo en **Rust** (`gtm.exe` en Windows y `gtm` en Linux) que:
- Elimine la dependencia de Python en la máquina destino.
- Impida la modificación en claro de scripts locales (`src/*.py`) para interceptar tokens en memoria.
- Mantenga paridad 100 % con el contrato JSON `gtm/v1` verificado por `tests/conformity/test_contract_v1.py`.

---

## 2. Fases de desarrollo

```mermaid
flowchart LR
    R0["R0: Esqueleto y gtm/v1 (Completada)"] --> R1["R1: DPAPI, Perfiles y Exec (Completada)"]
    R1 --> R2["R2: RS256, TLS nativo y GitHub API (Completada)"]
    R2 --> R3["R3: Respaldo local y Nube E2EE (Completada)"]
    R3 --> R4["R4: Broker, Menu, Firma y Merge a main (Completada)"]
```

### Fase R0 — Esqueleto nativo y contrato `gtm/v1` *(Completada — commit `8e75e19`)*
- Crate `src/rust/` sin dependencias externas (`std` puro).
- Subcomandos: `platform`, `tools status`, `tools verify` (SHA-256 FIPS 180-4 en tiempo constante) y `exec` con reglas anti-*prompt injection* (`git`/`gh` allowlist y bloqueo de ramas protegidas).
- Pruebas unitarias en `cargo test` y prueba de conformidad sobre el `.exe` en `tests/conformity/test_contract_v1.py`.

### Fase R1 — Custodia local, DPAPI nativo, perfiles y `exec` completo *(Completada)*
- **Almacenamiento seguro:** implementar DPAPI (`CryptProtectData` / `CryptUnprotectData` vía FFI `crypt32.dll`) en Windows y permisos `0600` en Linux para `session*.dat`, `app_token_cache*.dat`, `cloud_key*.dat` y `cloud_creds*.dat`.
- **Perfiles y enlaces:** `--profile`, `GTM_PROFILE`, `bind`, `unbind`, `bindings` y rutas personalizables (`--data-dir`, `--config-dir`).
- **Ejecución autenticada:** `logout`, `git-credential` (`get`/`store`/`erase`) y `exec` con inyección en memoria de `GITHUB_TOKEN`, `GH_TOKEN` y `GIT_CONFIG_*` (solo para `git`), más `--revoke-after`.
- **Auditoría:** registro `audit.jsonl` encadenado por SHA-256 y `gtm audit verify`.

### Fase R2 — Criptografía F1/F2 y cliente HTTPS (`native-tls` / RS256 nativo) (Completada)
- **Custodia `.pem` (`ADR-0009`):** lectura de `.pem` clásico, `.pem.dat` (DPAPI/`0600`) y `.pem.l2` (`AES-256-GCM` con `gtm app unlock|lock`).
- **Firma JWT `RS256`:** firma nativa en memoria para GitHub Apps.
- **Cliente HTTPS puro (`rustls`):** cero dependencia de OpenSSL del sistema para `api.github.com` y `github.com`:
  - `app verify`, `app installations`, `app token` (con normalización `owner/repo` -> `repo` y caché 1 h), `app revoke`.
  - `whoami`, `doctor --network`, `login` / `start` (OAuth Device Flow con aviso de cuenta completa) y `setup --manifest` / `--add-device`.

### Fase R3 — Respaldo local *append-only* y nube cifrada E2EE *(Completada)*
- **Respaldo local (`ADR-0007`):** `short.git` (7d) y `long.git` (45d) mediante `git bundle`, barrera previa en `exec`, cuota de disco (`shutil::disk_usage` equivalente), `install-hooks` y recuperación total/parcial (`status`, `stats`, `list`, `inspect`, `diff`, `restore`).
- **Nube cifrada (`ADR-0008` + `ADR-0010`):** `AES-256-GCM` + `PBKDF2-HMAC-SHA256`, carpeta sincronizada, **Nextcloud WebDAV**, **Cloudflare R2** y **AWS S3 (SigV4)**, y subida automática `auto_cloud`.

### Fase R4 — Paridad total, compilación cruzada, firma digital y fusión a `main` *(Completada)*
- **Servicios avanzados:** `gtm-broker` Nivel 3, `integrate` multi-agente, `git` local y `menu` interactivo en terminal.
- **CI y compilación de releases:**
  - Compilación estática para Linux (`x86_64-unknown-linux-musl`) y Windows (`x86_64-pc-windows-msvc`).
  - Firma de código del binario (`signtool.exe` en Windows) y publicación de `.sha256` en GitHub Releases.
  - Sustitución del lanzador Python por el binario nativo manteniendo compatibilidad 100 % con las pruebas de conformidad `gtm/v1` antes de fusionar `feat/rust-port` a `main`.
