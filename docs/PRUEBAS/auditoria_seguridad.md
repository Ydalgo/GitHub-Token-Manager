# Auditoría de seguridad — GitHub Token Manager

> **Estado:** Verificada mediante pruebas automatizadas (`83` pruebas en verde en Windows y CI multiplataforma Ubuntu/Windows).

## 1. Controles verificados

| Área auditada | Control implementado | Prueba que lo verifica | Resultado |
|---|---|---|---|
| **Cifrado en reposo** | Sesión y caché F2 cifradas con **Windows DPAPI** (`CryptProtectData`) o permisos `0600` en POSIX, fuera del repositorio | `FileSessionStoreTest.test_save_y_load_y_clear`, `SecurityAndF2Test.test_auditoria_seguridad_perfiles_hosts_y_urls` | **Aprobado** |
| **Caducidad automática (TTL)** | Sesión local con TTL de **1 hora** (`3600 s`), limpieza automática de `session.dat` al caducar | `FileSessionStoreTest.test_sesion_caduca_tras_ttl_y_se_limpia` | **Aprobado** |
| **Cero secretos en salidas** | Tokens, JWT y claves PEM nunca aparecen en `stdout`, `stderr`, JSON ni excepciones `AppError` | `test_installation_token_acotado_no_filtra_secreto_en_json`, `test_no_devuelve_el_token`, `test_401_se_mapea_a_auth_error_sin_filtrar_jwt` | **Aprobado** |
| **Inyección mínima en `exec`** | Token pasado solo por entorno; `GIT_CONFIG_*` inyectado únicamente cuando el binario es `git` | `SecurityAndF2Test.test_exec_solo_inyecta_config_git_para_binario_git` | **Aprobado** |
| **Aislamiento de host/protocolo** | `git-credential` rechaza cualquier protocolo distinto de `https` o host distinto de `github.com` | `SecurityAndF2Test.test_auditoria_seguridad_perfiles_hosts_y_urls` | **Aprobado** |
| **Validación de perfiles** | `normalize_profile` rechaza `../`, `/`, `\`, espacios y caracteres no ASCII (anti path-traversal) | `SecurityAndF2Test.test_auditoria_seguridad_perfiles_hosts_y_urls` | **Aprobado** |
| **Integridad de descargas** | `tools install` exige HTTPS, verifica SHA-256 antes de instalar y bloquea `ZipSlip` / `TarSlip` | `ToolsAndIntegrityTest.test_download_and_install_zip_sha256_y_zipslip` | **Aprobado** |
| **Separación de capas** | `domain` y `application` aislados de `infrastructure` y `presentation` | `ArchitectureBoundaryTest.test_no_imports_entre_capas_prohibidas` | **Aprobado** |

## 2. Reproducción

```powershell
$env:PYTHONPATH = "src"
$env:NO_PROXY = "127.0.0.1,localhost"
python -m unittest discover -s tests -v
```
