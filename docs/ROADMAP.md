# Roadmap — GitHub Token Manager

## 1. Propósito

Plan de evolución por fases del proyecto. Cada fase usa la plantilla [PLANTILLAS/FICHA_ROADMAP.md](PLANTILLAS/FICHA_ROADMAP.md) cuando se desarrolla en detalle. El historial de cambios entregados está en [CHANGELOG.md](../CHANGELOG.md) y la estrategia de pruebas en [PRUEBAS/estrategia_pruebas.md](PRUEBAS/estrategia_pruebas.md).

## 2. Fases

### Fase 0 — Fundamentos y diseno
- [x] Estructura inicial del repositorio, convenciones documentales y plantillas (`FICHA_TECNICA`, `FICHA_IDEA`).
- [x] Decisiones fundacionales: dependencias y aislamiento (ADR-0001), lenguaje/runtime/portabilidad (ADR-0002), arquitectura modular por capas (ADR-0003), firma JWT (ADR-0004).

### Fase 1 — Implementacion funcional (v0.1)
- [x] `FileSessionStore` con DPAPI/`0600` y TTL de sesion ([ADR-0006](DECISIONES/ADR-0006-almacenamiento-sesion-y-perfiles.md)).
- [x] Comandos `start`, `logout`, `git-credential`, `exec` y menu interactivo.
- [x] Ciclo F2 completo de tokens temporales de instalacion (`app token`, cache cifrada, `app revoke`).
- [x] Perfiles multi-proyecto, herramientas con verificacion SHA-256 y CI multiplataforma (`ci.yml`).
- Versión de referencia: **0.1.0 (2026-12-04)** en [CHANGELOG.md](../CHANGELOG.md).

### Fase 2 — Seguridad, respaldo y nube
- [x] Respaldo local append-only con privilegio minimo ([ADR-0007](DECISIONES/ADR-0007-respaldo-local-append-only-y-privilegio-minimo.md)).
- [x] Respaldo remoto cifrado E2EE y conectores nativos ([ADR-0008](DECISIONES/ADR-0008-respaldo-remoto-nube-cifrado.md), [ADR-0010](DECISIONES/ADR-0010-conectores-nube-nativos-nextcloud-r2-s3-y-sincronizacion-automatica.md)).
- [x] Custodia PEM por niveles y revocacion reforzada ([ADR-0009](DECISIONES/ADR-0009-custodia-pem-y-revocacion-reforzada.md)).
- [x] Auditoria de seguridad automatizada en verde ([PRUEBAS/auditoria_seguridad.md](PRUEBAS/auditoria_seguridad.md)).

### Fase 3 — Adopcion del estandar NORMA
- [x] `norma adoptar` aplicado sobre el proyecto: [PR #1](https://github.com/Ydalgo/GitHub-Token-Manager/pull/1) mergeado el 2026-12-10 (merge commit `c256269` en `main`; SPDX en el codigo, `.gitattributes`/`.editorconfig`/`scripts/verificar_dco.py`/`.norma/config.json`).
- [x] Migracion documental a las zonas: documentos obligatorios del estandar (`CHECKLIST`, `GLOSARIO`, `INDICE`, `AREAS`, `SIVP`, `UNIVERSALES/`, `PROCEDIMIENTOS/`, `VERIFICACION/`, `docs/ROADMAP.md`) y arquitectura general en [UNIVERSALES/arquitectura.md](../UNIVERSALES/arquitectura.md).
- [x] Activacion del workflow `verificar.yml` (auditoria documental bloqueante; seguridad asesora por falsos positivos del auditor sobre identificadores `token`/`secret`).
- [ ] Ejecutar el plan de migracion postcuantica declarado en [UNIVERSALES/criptografia.md](../UNIVERSALES/criptografia.md).
- [x] Escaneo de dependencias y vulnerabilidades en el CI (`PyJWT`, `cryptography`) mediante `pip-audit` en `ci.yml`.

### Fase 3.1 — Ciclo de vida global y ahorro de tokens (v0.3.1)
- [x] Instalacion global no-editable (`gtm.exe`), puntero `config.json["project_root"]`, `setup`/`update`/`doctor`/`uninstall` y autoactualizacion con TTL de 24 h.
- [x] Alias `gtm status`, errores `argparse` compactos sin volcado de `usage:`, metricas locales (`gtm stats`) y deteccion afinada de CLA con sugerencias accionables.
- [x] Version de referencia: **0.3.1 (2026-12-25)** en [CHANGELOG.md](../CHANGELOG.md).

### Fase 3.2 — Endurecimiento de seguridad, permisos y simplicidad (Planificada, 2026-12-28)

Roadmap ejecutable basado en la auditoria de los 4 ejes de GTM (tokens efimeros con GitHub App, `exec`/`ship`, DCO/CLA y backups locales append-only).

**Principios rectores:**
- **Reglas deterministas, no prompts:** las referencias externas (**Trail of Bits**, **OWASP Cheat Sheet Series**, **OpenSSF Scorecard**, **GitHub Spec Kit**) se traducen en invariantes de codigo, contratos y pruebas automatizadas, no en politicas duplicadas dentro de `SKILL.md`.
- **Skill operativa unica y minima:** GTM expone una sola puerta de entrada compacta para agentes (`status`, `ship`, `exec -- ...`, `contrib-check`); las areas de seguridad y custodia viven en modulos, ADRs y pruebas, sin proliferar skills.
- **Conformidad `gtm/v1` independiente de implementacion:** los controles P0 (`RM-32-01`..`RM-32-06`) deben expresarse tambien como pruebas de caja negra reutilizables entre Python (`main`) y Rust (`feat/rust-port`).

#### P0 — Seguridad critica en `exec` y permisos (Trail of Bits / OWASP / Defensive AppSec)
- [ ] **RM-32-01 · Endurecer lista blanca de `gtm exec -- ...`** (`domain/backup_policy.py`, `application/use_cases.py`)
  - Bloquear flags que ejecutan comandos arbitrarios heredando el token: `git -c core.sshCommand=...`, `core.pager=...`, `credential.helper=...`, `alias.*=!...`, `gh alias set/create`, `gh extension exec`.
  - Criterio: `ExecWithSessionUseCase` rechaza esos patrones con `USAGE_ERROR` / `SECURITY_BLOCKED` y registra el bloqueo en `audit_log`; pruebas unitarias en `tests/unit/`.
- [ ] **RM-32-02 · No exponer `GITHUB_TOKEN`/`GH_TOKEN` cuando el binario es `git`** (`application/use_cases.py`)
  - En `ExecWithSessionUseCase.build_env`, cuando `is_git=True`, autenticar solo via `GIT_CONFIG_COUNT` + `http.https://github.com/.extraheader` (sin exportar `GITHUB_TOKEN`/`GH_TOKEN` a hooks ni filtros locales de Git).
  - Criterio: prueba unitaria verifica ausencia de `GITHUB_TOKEN`/`GH_TOKEN` en el `env` de `git` y presencia en `gh`.
- [ ] **RM-32-03 · Trazabilidad de fallos de revocacion** (`application/use_cases.py`)
  - Sustituir el `except Exception: pass` al revocar `ephemeral_token` en `finally:` por registro en `audit_log` (`revoke_failed`) y aviso breve por `stderr` (sin exponer el token).
  - Criterio: prueba unitaria simula fallo de red en `revoke_ephemeral_token` y verifica entrada en `audit_log` + mensaje sin secreto.
- [ ] **RM-32-04 · Privilegio minimo en `gh pr`** (`domain/github_command.py`)
  - Separar acciones de PR que solo requieren `pull_requests: write` (`comment`, `review`, `edit`, `close`, `reopen`, `ready`) de las que modifican contenido o refs (`create`, `merge`).
  - Criterio: `infer_permissions_from_command` devuelve solo `{"pull_requests": "write"}` para `comment`/`review`/`edit`/`close`/`reopen`/`ready`; pruebas unitarias actualizadas.
- [ ] **RM-32-05 · Deteccion robusta de cambios en `.github/workflows/`** (`application/use_cases.py`)
  - Ampliar `detect_outgoing_workflow_changes` para cubrir `git push --all` / `--mirror`, normalizar el binario con `_binary_stem` y no ocultar errores inesperados sin dejar traza.
  - Criterio: pruebas unitarias para push sin upstream, cambio en `HEAD~1`, `--all` y ruta Windows `git.exe`.
- [ ] **RM-32-06 · Ampliar archivos sensibles bloqueados en `ship`** (`domain/github_command.py`)
  - Anadir a `find_forbidden_git_status_files` los patrones `*.p12`, `*.pfx`, `*.jks`, `id_rsa*`, `id_ed25519*`, `.npmrc`, `.netrc`, `credentials.json`.
  - Criterio: pruebas unitarias confirman bloqueo en `gtm ship --all` y `gtm status`.

#### P1 — Custodia en memoria, broker local e integridad de auditoria
- [ ] **RM-32-07 · Eliminar temporales `.pem` en claro en disco** (`infrastructure/pem_store.py`, `infrastructure/cloud_crypto.py`)
  - Anadir cifrado/descifrado en memoria (`encrypt_bytes` / `decrypt_bytes`) y usarlos en `seal_pem_level2`, `unseal_pem_level2`, `export_encrypted_pem` e `import_encrypted_pem` sin crear `NamedTemporaryFile` en disco.
  - Criterio: ninguna operacion de Nivel 2 ni export/import crea archivos temporales con `PRIVATE KEY`.
- [ ] **RM-32-08 · Documentar/endurecer `seal_pem` en POSIX** (`infrastructure/pem_store.py`)
  - Sustituir o documentar explicitamente `_POSIX_PREFIX + base64` (ofuscacion, no cifrado) y evaluar integracion con cifrado real/keyring en Ubuntu.
  - Criterio: ADR o comentario tecnico alineado + advertencia si se usa sin Nivel 2 en POSIX.
- [ ] **RM-32-09 · Robustecer `gtm-broker`** (`infrastructure/broker.py`)
  - Anadir timeout de lectura en el socket cliente y framing completo (en lugar de un unico `conn.recv(8192)`); migrar `BrokerDescriptorStore.save` a escritura atomica (`_atomic_write_bytes`) + `base64` en Windows.
  - Criterio: prueba unitaria verifica manejo de cliente lento/truncado sin colgar el servidor y persistencia atomica de `broker.dat`.
- [ ] **RM-32-10 · Consistencia de `audit_log` y `FileInstallationTokenCache`** (`infrastructure/audit_log.py`, `infrastructure/session_store.py`)
  - Usar `retry_on_permission_error` en `FileInstallationTokenCache.load_entry()`.
  - En `HashChainedAuditLog`, evitar reiniciar `_GENESIS_HASH` en silencio ante corrupcion de la ultima linea y optimizar lectura del ultimo hash (seek al final del archivo).
  - Criterio: prueba unitaria con ultima linea corrupta detecta rotura en lugar de reiniciar cadena.

#### P2 — Simplicidad de lanzador y CLI (Ponytail) + referencia MCP solo lectura
- [x] **RM-32-11 · Reparar instalacion global `gtm.exe`** (`herramientas/windows/instalar_path.ps1`, entorno Anaconda)
  - Eliminados los restos corruptos en Anaconda (`D:\anaconda\Scripts\gtm.exe`, `~ithub_token_manager` y `~ithub_token_manager-0.3.3.dist-info`) para que `gtm` resuelva de forma unica a `%USERPROFILE%\.local\bin\gtm.cmd`.
  - Anadida deteccion preventiva de colisiones en `PATH` (`Test-GtmPathCollisions`) y flag `-SoloVerificar` en `herramientas/windows/instalar_path.ps1`.
  - Criterio cumplido (2026-12-28): `gtm status` devuelve `gtm/v1` `ok: true` igual que `.\lanzador.cmd status` y `instalar_path.ps1 -SoloVerificar` confirma ausencia de colisiones.
- [ ] **RM-32-12 · Simplificar sondas de Python en `lanzador.cmd`** (`lanzador.cmd`)
  - Reducir las comprobaciones repetidas de `import jwt` y `where python` para disminuir latencia de arranque manteniendo el orden embebido -> PATH con PyJWT -> fallback.
  - Criterio: arranque mas rapido y pruebas de humo en Windows sin regresion.
- [ ] **RM-32-13 · Limpieza menor de `cli_parser.py`** (`presentation/cli_parser.py`)
  - Mover el docstring de `build_parser()` encima del import para que Python lo reconozca, y extraer un helper `_add_permission_args(parser)` reutilizado por `app token` y `exec`.
  - Criterio: sin cambios de contrato CLI y pruebas de parser en verde.
- [ ] **RM-32-14 · Documentar contrato futuro MCP de solo lectura (sin codigo)** (`docs/DECISIONES/`)
  - Redactar una ADR breve definiendo un futuro servidor MCP **solo lectura y sin credenciales** con 3 operaciones (`gtm_status`, `gtm_contrib_check`, `gtm_backup_diff` con validacion anti-path traversal), prohibiendo instanciar `KeyProvider`, `SessionStore`, `TokenSigner` o `GitHubApiClient`.
  - Criterio: ADR revisada y enlazada desde `docs/DECISIONES/README.md`.
- [ ] **RM-32-15 · Revision de cadena de suministro CI (OpenSSF Scorecard)** (`.github/workflows/`)
  - Comprobar que todas las acciones de terceros en `ci.yml` y `verificar.yml` esten fijadas por commit SHA y declaren `permissions:` explicitos de privilegio minimo (en linea con `pip-audit`).
  - Criterio: workflows validados sin permisos `write-all` ni tags mutables.

#### Orden de ejecucion recomendado
1. **Sprint 1 (Seguridad de ejecucion y permisos):** `RM-32-01` → `RM-32-02` → `RM-32-03` → `RM-32-04` → `RM-32-05` → `RM-32-06` (+ pruebas de conformidad `gtm/v1`).
2. **Sprint 2 (Memoria, broker e integridad):** `RM-32-07` → `RM-32-09` → `RM-32-10` → `RM-32-08`.
3. **Sprint 3 (Simplicidad, CI y referencia MCP):** `RM-32-11` → `RM-32-12` → `RM-32-13` → `RM-32-14` → `RM-32-15`.
4. **Cierre de cada sprint:** suite completa (`python -m unittest discover -s tests -v`), `norma --detalle minimo ejecutar --flujo entrega` y `gtm ship --all -m "..."`.

### Fase 4 — Portabilidad y runtime
- [ ] Runtime embebido de CPython (pendiente segun [PRUEBAS/estrategia_pruebas.md](PRUEBAS/estrategia_pruebas.md); ADR-0002).
- [ ] Port a Rust en desarrollo en la rama `feat/rust-port` (no integrada en `main`).
- [ ] Verificacion local en Ubuntu (Docker) del arranque con runtime.

### Fase 5 — Consolidacion
- [ ] Baterias SIVP completas (rendimiento, despliegue, dependencias) y cobertura registrada.
- [ ] Primera version estable publicada a partir de la 0.1.0.

## 3. Estado actual

La Fase 2 y la Fase 3.1 (v0.3.1, 2026-12-25) estan completadas y reflejadas en [CHANGELOG.md](../CHANGELOG.md): `gtm` se instala de forma global no-editable con ciclo de vida unificado, metricas locales (`gtm stats`), alias `gtm status` y errores compactos. La **Fase 3.2** (planificada el 2026-12-28) define el roadmap priorizado de endurecimiento de seguridad (`exec`/permisos, memoria/`broker`, auditoria), simplicidad de lanzador/CLI y referencia MCP solo lectura. La migracion postcuantica y la portabilidad del runtime siguen en hoja de ruta.

## 4. Documentos relacionados

- [CHANGELOG.md](../CHANGELOG.md)
- [UNIVERSALES/arquitectura.md](../UNIVERSALES/arquitectura.md)
- [PRUEBAS/estrategia_pruebas.md](PRUEBAS/estrategia_pruebas.md)
- [PLANTILLAS/FICHA_ROADMAP.md](PLANTILLAS/FICHA_ROADMAP.md)
- [DECISIONES/README.md](DECISIONES/README.md)
