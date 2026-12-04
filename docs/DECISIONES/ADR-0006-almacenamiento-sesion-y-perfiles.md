# ADR-0006: Almacenamiento seguro de sesión, caché F2 y perfiles multi-proyecto

> **Estado:** Aprobado e implementado
> **Fecha:** 2026-12-04
> **Ámbito:** `application/ports.py`, `infrastructure/session_store.py`, `infrastructure/storage.py`, `application/use_cases.py`, `presentation/cli.py`

---

## 1. Qué es

Mecanismo multiplataforma para custodiar el token de sesión del usuario y la caché de tokens temporales de instalación (F2), aislado por perfil (`--profile` / `GTM_PROFILE`), y entregarlo en memoria a subprocesos (`gtm exec` y `gtm git-credential`).

---

## 2. Por qué existe

`gtm login` y `gtm app token` obtenían tokens válidos pero, sin persistencia segura, se perdían al cerrar el proceso y obligaban a reautenticar en cada operación o a exponer tokens en variables/archivos en claro. Además, trabajar en varios repositorios o cuentas requiere separar configuraciones y sesiones por perfil.

---

## 3. Alternativas evaluadas

| Alternativa | Ventajas | Motivo de descarte / elección |
|---|---|---|
| Archivo JSON en texto plano | Simple en cualquier SO | Descartada en Windows por exponer secretos en disco sin cifrado |
| Dependencia externa (`keyring`) | API unificada | Descartada por añadir dependencia externa frente a DPAPI nativo con `ctypes` |
| **DPAPI en Windows + archivo `0600` en POSIX** | Cero dependencias externas; cifrado vinculado al usuario en Windows | **Elegida** |

---

## 4. Decisión elegida

1. Puerto `SessionStore` (`save`, `load`, `clear`) e `InstallationTokenCache` (`save_entry`, `load_entry`, `clear`).
2. `FileSessionStore` y `FileInstallationTokenCache` en `data_dir` (fuera del repositorio), cifrando con Windows DPAPI (`CryptProtectData` / `CryptUnprotectData` vía `ctypes`) y guardando con `0600` en POSIX.
3. Perfiles validados (`^[a-z0-9][a-z0-9_-]{0,31}$`) para aislar `config_<perfil>.json`, `session_<perfil>.dat` y `app_token_cache_<perfil>.dat`.
4. Entrega en memoria a subprocesos con `gtm exec` (`GITHUB_TOKEN`, `GH_TOKEN` y `GIT_CONFIG_COUNT` solo si el binario es `git`).

---

## 5. Cómo funciona realmente

- Al autenticar (`login` / `start`), el token se cifra y guarda en `session[.dat|_perfil.dat]`.
- `app token` comprueba `FileInstallationTokenCache` antes de llamar a GitHub; si coincide `(installation_id, repositories, permissions)` y faltan más de 5 minutos para `expires_at`, reutiliza el token sin peticiones de red.
- `app revoke` envía `DELETE /installation/token` y limpia la caché y la sesión si coinciden.
- `exec` resuelve el token en memoria y lo pasa al hijo por entorno sin argumentos CLI ni escritura en `.git/config`.

---

## 6. Algoritmos y reglas

- **Margen de renovación F2:** `expires_at <= now_utc + 5 min` fuerza renovación.
- **Inyección Git (`GIT_CONFIG_COUNT`):** solo cuando `Path(cmd[0]).stem.lower() == "git"`, añade `credential.helper=""` y `http.https://github.com/.extraheader=AUTHORIZATION: basic <base64>` sumando sobre `GIT_CONFIG_COUNT` previo.

---

## 7. Tecnología utilizada

- Biblioteca estándar de Python (`ctypes`, `ctypes.wintypes`, `base64`, `json`, `os`, `pathlib`, `subprocess`).
- Sin dependencias de terceros adicionales.

---

## 8. Seguridad y riesgos

- En Windows el token nunca se escribe en texto plano en disco.
- En POSIX depende de los permisos `0600` del usuario del sistema operativo (futura mejora: integración opcional con `libsecret`).
- Ningún error de lectura, descifrado o API incluye el contenido del token ni del archivo corrupto.

---

## 9. Pruebas

- `tests/unit/test_session_store.py`: ciclo DPAPI (`save`/`load`/`clear`), rechazo de token vacío, errores ante archivo corrupto sin filtrar contenido, `whoami`, `logout`, `git-credential`, `exec`, `start` y `menu`.
- `tests/unit/test_security.py`: caché/renovación/revocación F2, aislamiento de perfiles, no exposición de secretos en JSON y restricción de `GIT_CONFIG_*` solo a `git`.

---

## 10. Evolución

| Fecha | Versión | Cambio |
|---|---|---|
| 2026-12-04 | 0.1.0 | Implementación inicial de `FileSessionStore` (DPAPI), `FileInstallationTokenCache`, `exec`, `git-credential` y perfiles |
