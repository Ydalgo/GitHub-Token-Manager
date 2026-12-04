# ADR-0008: Respaldo remoto cifrado en la nube (Google Drive, AWS S3, OneDrive)

> **Estado:** Aprobado e implementado
> **Fecha:** 2026-12-04
> **Ámbito:** `application/ports.py` (`CloudBackupProvider`), `infrastructure/` (conectores futuros), seguridad criptográfica

---

## 1. Qué es

Diseño de seguridad y contrato de puerto (`CloudBackupProvider`) para replicar opcionalmente los paquetes de instantáneas Git de `ADR-0007` hacia proveedores de almacenamiento en la nube (Google Drive, AWS S3, OneDrive) mediante **cifrado de extremo a extremo en cliente (E2EE)**.

---

## 2. Por qué existe

Los usuarios con discos locales pequeños que desactiven `short.git` o `long.git` (o quienes necesiten protección ante pérdida física del equipo) requieren una copia externa. Subir repositorios Git en claro a la nube expondría código privado, historial y configuración a un proveedor externo.

---

## 3. Alternativas evaluadas

| Alternativa | Ventajas | Motivo de descarte / elección |
|---|---|---|
| Subir repositorios `.git` sin cifrar | Simple | Descartada: expone código privado al proveedor cloud |
| Confiar solo en el cifrado en reposo del proveedor | Cero gestión de claves local | Descartada: el proveedor posee las claves |
| **Cifrado autenticado en origen (AEAD) + `CloudBackupProvider`** | **Zero-knowledge para el proveedor; desacoplado de GitHub** | **Elegida** |

---

## 4. Decisión elegida

1. **Puerto `CloudBackupProvider` en `application/ports.py`:** desacopla la lógica de respaldo de cualquier SDK concreto (`gdrive`, `s3`, `onedrive`).
2. **Cifrado obligatorio en cliente antes de subir:** ningún paquete sale de la máquina sin cifrado autenticado (`AES-256-GCM` o `ChaCha20-Poly1305`) y verificación de integridad (SHA-256).
3. **Aislamiento de credenciales:** las credenciales del proveedor cloud se almacenan separadas de los tokens de GitHub y nunca se inyectan en subprocesos `git`/`gh`.
4. **Inmutabilidad remota:** donde el proveedor lo soporte (ej. S3 *Object Lock*), los paquetes se marcan en modo solo añadir durante su TTL.

---

## 5. Cómo funciona realmente

1. `GitBackupManager` genera un `git bundle` de la instantánea.
2. El módulo criptográfico cifra el bundle en un archivo temporal con la clave derivada del perfil y calcula su SHA-256.
3. `CloudBackupProvider.upload_encrypted_bundle(...)` sube el artefacto cifrado.
4. Para restaurar, `download_encrypted_bundle(...)` descarga, verifica SHA-256, descifra en local y pasa el bundle a `GitBackupManager`.

---

## 6. Algoritmos y reglas

- Derivación de clave con `PBKDF2-HMAC-SHA256` / `scrypt` desde frase o clave maestra custodiada por DPAPI / `0600`.
- Cifrado autenticado AEAD con *nonce* único por paquete.

---

## 7. Tecnología empleada

- Python 3.12 (`cryptography` opcional o `rclone`/`age` verificados por SHA-256 en `binarios/`).

---

## 8. Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|---|---|---|
| Pérdida de la clave de cifrado por el usuario | Respaldo remoto irrecuperable | Exportación explícita de clave de recuperación en `gtm setup` |
| Compromiso de token cloud | Lectura de blobs cifrados (sin descifrado) o borrado remoto | Cifrado en origen + S3 Object Lock / permisos mínimos de subida |

---

## 9. Pruebas requeridas / verificadas

- Pruebas de arquitectura verificando que `CloudBackupProvider` reside en `application/ports.py` sin importar SDKs externos.
- Pruebas futuras de ciclo completo cifrar -> subir (mock) -> descargar -> verificar hash -> descifrar -> restaurar.

---

## 10. Evolución

- **2026-12-04:** Propuesta inicial de ADR-0008 y definición del puerto `CloudBackupProvider` en `ports.py` a partir de `IDEA-002`.
