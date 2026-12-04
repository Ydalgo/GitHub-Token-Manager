# ADR-0009: Custodia cifrada del archivo .pem, alta de dispositivos y revocación reforzada

> **Estado:** Aprobado e implementado
> **Fecha:** 2026-12-04
> **Ámbito:** `infrastructure/pem_store.py`, `infrastructure/storage.py`, `infrastructure/app_manifest.py`, `application/use_cases.py`, `presentation/cli.py`, `presentation/menu.py`, `infrastructure/agent_integrator.py`

---

## 1. Qué es

Conjunto de mecanismos opcionales y explicados al usuario para proteger la clave privada (`.pem`) de la GitHub App en disco, simplificar el alta de segundos ordenadores sin exponer claves en claro y reducir al mínimo la ventana de vida de los tokens temporales F2.

---

## 2. Por qué existe

Aunque los tokens de sesión (`session.dat`), caché F2 (`app_token_cache.dat`) y claves de nube (`cloud_key.dat`) ya se cifraban con Windows DPAPI / `0600` (`ADR-0006` y `ADR-0008`), el archivo `.pem` de la GitHub App permanecía en texto plano en disco (`config.json -> private_key_path`). Un proceso o copia no autorizada con acceso de lectura al perfil podría leerlo. Además:
- Los usuarios no avanzados necesitan poder añadir un segundo ordenador (con clave independiente en GitHub o importando un respaldo cifrado) sin manipular rutas manualmente.
- Quienes deseen máxima contención para agentes de IA pueden optar por revocar el token F2 inmediatamente tras terminar cada comando o sesión de menú.

---

## 3. Alternativas evaluadas

| Alternativa | Ventajas | Motivo de descarte / elección |
|---|---|---|
| Exigir llave física USB (YubiKey / FIDO2) | Máxima protección física | Descartada como requisito general: rompe la usabilidad en flujos portables y con agentes |
| Automatizar navegador headless para crear `.pem` en GitHub | Cero clics | Descartada: requiere entregar cookies/2FA web completos al script y añade cientos de MB |
| **Niveles opcionales explicados: DPAPI por defecto + Jornada/Broker opcionales + navegador del usuario con captura en `Descargas`** | **Sin dependencias pesadas; transparente para agentes; usuario informado antes de elegir** | **Elegida** |

---

## 4. Decisión elegida

1. **Niveles opcionales de protección del `.pem` (el usuario elige viendo bondades y defectos en `gtm setup`):**
   - **Nivel 1 — Portable Estándar (por defecto, sin Admin ni PIN):** el `.pem` se sella cifrado con **DPAPI** (`app_<perfil>.pem.dat`) en Windows o `0600` en POSIX, eliminando el `.pem` en claro tras importarlo. `FileKeyProvider` soporta tanto `.pem.dat` cifrado como `.pem` clásico por compatibilidad.
   - **Nivel 2 — Portable Reforzado por Jornada (opcional, sin Admin):** añade cifrado AES-256-GCM con clave de jornada desbloqueada temporalmente (ej. 1–2 h) para evitar uso silencioso fuera de horario sin frenar cada `git push` del agente.
   - **Nivel 3 — Servicio Aislado `gtm-broker` (documentado como opción avanzada con Admin):** separación de privilegios bajo cuenta dedicada del sistema.
2. **Alta asistida de segundo ordenador (`gtm setup --add-device`) y respaldo exportable:**
   - GitHub permite múltiples claves privadas activas por App (una por ordenador, sin borrar las de otros PCs en uso).
   - `gtm setup --add-device` abre `https://github.com/settings/apps/<slug>` en el navegador habitual del usuario, detecta el `.pem` recién descargado en `Descargas`, lo sella cifrado y borra el `.pem` en claro de `Descargas`.
   - Opcionalmente, `gtm setup --export-key` / `--import-key` permite exportar/importar un paquete cifrado `.gtmenc`.
3. **Revocación reforzada opcional:**
   - `gtm exec --revoke-after -- <comando>` (o `auto_revoke_after_exec: true` en perfil) revoca el token F2 en GitHub inmediatamente al finalizar el comando en un bloque `try ... finally`.
   - `gtm menu` revoca automáticamente el token F2 activo al salir (`0. Salir` o cierre de consola).
   - La API REST de GitHub no cobra ni banea por estas llamadas (límite habitual de 5.000 req/h sobre HTTPS).

---

## 5. Cómo funciona realmente

1. Al ejecutar `gtm setup` (CLI o menú), se muestra la tabla comparativa de niveles (requisitos, bondades y defectos) antes de que el usuario elija.
2. Si usa `--manifest` o `--add-device`, el `.pem` recibido se cifra inmediatamente en `app_<perfil>.pem.dat` y no queda en claro en `Descargas`.
3. `FileKeyProvider.load(path)` detecta si la ruta apunta a un `.pem.dat` cifrado (por extensión o cabecera) y lo descifra en memoria con DPAPI solo durante la firma del JWT.
4. Si `exec` se lanza con `--revoke-after` o `auto_revoke_after_exec`, al terminar el subproceso se llama a `revoke_installation_token` y se limpia la caché/sesión.

---

## 6. Algoritmos y reglas

- Sellado local Nivel 1: DPAPI (`CryptProtectData`) en Windows / `0600` en POSIX.
- Exportación portable y Nivel 2: `AES-256-GCM` + `PBKDF2-HMAC-SHA256` (200.000 iteraciones) heredado de `cloud_crypto.py`.
- Compatibilidad retroactiva: si `private_key_path` apunta a un `.pem` en claro existente, `FileKeyProvider` lo sigue leyendo sin romper configuraciones previas.

---

## 7. Tecnologia empleada

- Python 3.12 (`ctypes` DPAPI, `pathlib`, `webbrowser`, `time`).
- `cryptography` (opcional, para exportación `.gtmenc` y Nivel 2).

---

## 8. Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|---|---|---|
| Quedar `.pem` en claro olvidado en `Descargas` | Exposición local | Borrado automático del `.pem` original en `Descargas` tras sellarlo en `app.pem.dat` |
| Olvidar frase de exportación `.gtmenc` | Pérdida de esa copia | Se puede generar siempre una clave independiente nueva en GitHub sin afectar a otros PCs |
| Interrupción brusca de terminal sin `app revoke` | Token vigente ≤ 1 h | Token acotado a 1 repo + revocación automática en `menu` y opción `--revoke-after` en `exec` |

---

## 9. Pruebas requeridas / verificadas

- Pruebas unitarias en `tests/unit/test_pem_vault_and_revoke.py`:
  - Sellado y lectura de `.pem.dat` vía `FileKeyProvider` sin exponer texto plano en disco en Windows.
  - Exportación e importación cifrada `.gtmenc`.
  - Detección de `.pem` en carpeta simulada de `Descargas` con sellado y eliminación del archivo en claro.
  - `--revoke-after` en `ExecWithSessionUseCase` y auto-revocación al salir de `run_menu`.

---

## 10. Evolución

- **2026-12-04:** Creación e implementación inicial de `ADR-0009`.
- **2026-12-04:** Añadidas rutas personalizables independientes del código fuente (`--data-dir` / `GTM_DATA_DIR`, `--config-dir` / `GTM_CONFIG_DIR`, `--vault-dir`) y sellado en cualquier momento (`gtm setup --seal-existing --delete-plaintext`).
- **2026-12-04:** Implementados motores completos de Nivel 2 (`PemUnlockSessionStore`, `.pem.l2` AES-256-GCM, `gtm app unlock|lock`) y Nivel 3 (`infrastructure/broker.py`, `GtmBrokerServer`, `BrokerTokenSigner`, `gtm broker start|status`).
