# ADR-0010: Conectores nube nativos (Nextcloud WebDAV, Cloudflare R2, S3) y respaldo automático

> **Estado:** Aprobado e implementado
> **Fecha:** 2026-12-04
> **Ámbito:** `infrastructure/cloud_crypto.py`, `infrastructure/cloud_providers.py`, `application/use_cases.py`, `presentation/cli.py`, `presentation/menu.py`, `__main__.py`

---

## 1. Qué es

Ampliación de `ADR-0008` para incorporar conectores nativos en Python (sin depender de `rclone` ni clientes de escritorio) para **Nextcloud (WebDAV HTTPS)**, **Cloudflare R2** y **AWS S3** (firma AWS SigV4), junto con custodia cifrada de credenciales cloud por perfil, gestión desde el menú interactivo y subida automática opcional ante comandos destructivos.

---

## 2. Por qué existe

En `ADR-0008`, el respaldo cifrado en nube dependía de una carpeta sincronizada local o de `rclone` externo. Muchos usuarios autoalojan **Nextcloud** o usan **Cloudflare R2** (compatible S3 sin costes de egreso) y necesitan poder subir, listar y restaurar paquetes `.gtmenc` directamente desde `gtm` sin instalar herramientas adicionales, manteniendo las credenciales cloud aisladas de los tokens de GitHub.

---

## 3. Alternativas evaluadas

| Alternativa | Ventajas | Motivo de descarte / elección |
|---|---|---|
| Exigir `boto3` o SDKs de terceros | Menos código HTTP | Descartada: añade dependencias pesadas frente a la filosofía portable (`ADR-0002`) |
| Delegar todo en `rclone` externo | Soporta muchos proveedores | Mantenida como opción para Google Drive/OneDrive, insuficiente para soporte nativo cero-dependencias de Nextcloud y Cloudflare R2 |
| **Clientes nativos WebDAV (Nextcloud) + SigV4 (Cloudflare R2 / S3) en stdlib** | **Cero dependencias externas; compatible con cualquier servidor Nextcloud, R2 o S3** | **Elegida** |

---

## 4. Decisión elegida

1. **Conector nativo Nextcloud (`NextcloudWebDavCloudProvider`):**
   - Opera mediante WebDAV sobre HTTPS (`MKCOL`, `PUT`, `PROPFIND`, `GET`), validando que el endpoint sea `https://` (permitiendo `127.0.0.1`/`localhost` solo en pruebas locales).
2. **Conector nativo Cloudflare R2 y AWS S3 (`S3CompatibleCloudProvider`):**
   - Implementa firma **AWS Signature Version 4 (SigV4)** con `hmac` y `hashlib.sha256` de la biblioteca estándar de Python.
   - Soporta `endpoint_url` personalizado (para `https://<account>.r2.cloudflarestorage.com` con `region="auto"`, o cualquier endpoint S3 compatible).
3. **Custodia aislada de credenciales (`CloudCredentialStore`):**
   - Almacena usuario/app-password de Nextcloud o `access_key_id`/`secret_access_key` de R2/S3 en `cloud_creds_<perfil>.dat` cifrado con Windows DPAPI (`0600` en POSIX), totalmente separado de las credenciales de GitHub.
4. **Respaldo automático opcional en nube y menú interactivo:**
   - Opción `auto_cloud` en `gtm backup cloud configure --auto on|off` para replicar en la nube tras `ensure_backup_before_destructive` (útil cuando el usuario desactiva copias locales por falta de espacio).
   - Submenú visual de nube cifrada dentro de la opción `13` de `gtm menu`.

---

## 5. Cómo funciona realmente

1. El usuario genera la clave E2EE (`gtm backup cloud init-key`), guarda credenciales (`gtm backup cloud set-credentials ...`) y configura el destino (`--provider nextcloud|r2|s3 --target <url_o_bucket>`).
2. `CloudBackupUseCase` empaqueta el repo con `git bundle`, cifra el bundle con `AES-256-GCM` (`cloud_crypto.py`) y lo sube mediante el proveedor nativo elegido.
3. Si `auto_cloud` está activo, `ExecWithSessionUseCase` dispara la subida cifrada tras el respaldo local antes de operaciones destructivas.

---

## 6. Algoritmos y reglas

- Firma AWS SigV4: `kDate -> kRegion -> kService -> kSigning` con `HMAC-SHA256` y payload hash `SHA-256`.
- Modo *append-only* en Nextcloud y R2/S3: cada paquete usa clave única con marca temporal `<repo>/<YYYYMMDDTHHMMSSZ>.gtmenc`.
- Rechazo de URLs no HTTPS para destinos remotos (prevención de envío de credenciales en claro).

---

## 7. Tecnología empleada

- Python 3.12 (`urllib.request`, `hmac`, `hashlib`, `xml.etree.ElementTree`, `base64`, `json`).
- Cifrado E2EE `AES-256-GCM` (`cloud_crypto.py`) y DPAPI/`0600` para credenciales.

---

## 8. Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|---|---|---|
| Credenciales cloud en texto plano | Acceso al almacenamiento remoto | Cifrado DPAPI/`0600` en `CloudCredentialStore` + validación estricta HTTPS |
| Fallo de red al subir en `auto_cloud` | Demora o bloqueo en `exec` | Timeout acotado; aviso explícito si falla |

---

## 9. Pruebas requeridas / verificadas

- Pruebas en `tests/unit/test_cloud_backup.py`:
  - Subida, listado (`PROPFIND`) y descarga (`GET`) sobre servidor WebDAV local simulado (Nextcloud).
  - Subida, listado (`list-type=2`) y descarga sobre servidor S3/R2 local simulado verificando cabeceras `AWS4-HMAC-SHA256` y `x-amz-content-sha256`.
  - Protección DPAPI en `CloudCredentialStore`.

---

## 10. Evolución

- **2026-12-04:** Creación e implementación de `ADR-0010`.
