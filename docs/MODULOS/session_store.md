# Módulo: Almacenamiento de sesión y caché (`infrastructure/session_store.py`)

## 1. Qué es

Adaptador de infraestructura que implementa los puertos `SessionStore` e `InstallationTokenCache` para guardar de forma segura el token de sesión del usuario y la caché de tokens temporales de instalación.

---

## 2. Por qué existe

Centraliza la persistencia local de credenciales fuera del repositorio (`data_dir`) evitando archivos en texto plano en Windows y aislando credenciales por perfil (`--profile`).

---

## 3. Alternativas evaluadas

Se evaluó usar `keyring` frente a DPAPI nativo con `ctypes` en Windows y archivos `0600` en POSIX. Se eligió la implementación nativa para no introducir dependencias externas (ver [ADR-0006](../DECISIONES/ADR-0006-almacenamiento-sesion-y-perfiles.md)).

---

## 4. Responsabilidades e interfaces

| Clase / Función | Responsabilidad |
|---|---|
| `normalize_profile(profile)` | Valida nombres de perfil (`^[a-z0-9][a-z0-9_-]{0,31}$`) |
| `FileSessionStore(data_dir, profile)` | `save(token)`, `load() -> str \| None`, `clear()` |
| `FileInstallationTokenCache(data_dir, profile)` | `save_entry(entry)`, `load_entry() -> dict \| None`, `clear()` |

---

## 5. Cómo funciona realmente

- **Windows (`os.name == "nt"`):** cifra con `CryptProtectData` (`CRYPTPROTECT_UI_FORBIDDEN = 0x01`), codifica en Base64 y escribe `session[.dat|_perfil.dat]` o `app_token_cache[.dat|_perfil.dat]`. Al leer descifra con `CryptUnprotectData` y libera el búfer nativo con `LocalFree`.
- **POSIX:** crea/trunca el archivo con `os.open(..., 0o600)` y reafirma `os.chmod(..., 0o600)`.

---

## 6. Algoritmos y reglas

- Validación estricta de nombres de perfil para impedir path traversal (`..`, `/`, `\`).
- Token vacío rechazado con `UsageError("CONFIG_ERROR", ...)`.

---

## 7. Tecnología

Python 3.10+ (`ctypes`, `ctypes.wintypes`, `base64`, `json`, `os`, `pathlib`).

---

## 8. Riesgos y limitaciones

- En Windows el cifrado DPAPI está ligado al usuario actual del sistema operativo; si otro usuario intenta leer el archivo falla con `UsageError` sin mostrar el contenido.
- En Linux los secretos dependen de permisos `0600` del sistema de archivos hasta evaluar `libsecret`.

---

## 9. Pruebas

Verificadas en [test_session_store.py](../../tests/unit/test_session_store.py) y [test_security.py](../../tests/unit/test_security.py).

---

## 10. Evolución

| Fecha | Cambio |
|---|---|
| 2026-12-04 | Creación de `FileSessionStore` con DPAPI |
| 2026-12-04 | Añadidos `normalize_profile` y `FileInstallationTokenCache` |
