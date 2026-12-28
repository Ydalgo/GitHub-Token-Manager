# Historial de cambios — GitHub Token Manager

Todos los cambios relevantes de GitHub Token Manager se registrarán en este documento.

El historial seguirá una organización cronológica inversa, mostrando primero las modificaciones más recientes.

Se distinguirán los cambios de planificación, documentación, implementación, corrección y seguridad.

Mientras el proyecto no tenga una primera versión funcional, los cambios corresponderán principalmente a tareas de preparación y diseño.

---

## [0.3.5] — 2026-12-28

### Corregido

- **Detección de colisiones de `gtm` en `PATH` (`herramientas/windows/instalar_path.ps1`)**: añadida la función `Test-GtmPathCollisions` y el flag `-SoloVerificar` para detectar ejecutables `gtm` duplicados o huérfanos con mayor prioridad en `PATH` (por ejemplo, restos de una instalación `pip` interrumpida en Anaconda) y avisar antes de que oculten al shim `%USERPROFILE%\.local\bin\gtm.cmd` (`RM-32-11`).
- **Python embebido en Windows (`asegurar_python.ps1` y `preparar_runtime.py`)**: escrita la ruta relativa `..\..\src` sin BOM UTF-8 en `python*._pth` (Python 3.12 embebido resolvía `../../src` como `runtime\python\src` causando `No module named github_token_manager`).
- **Lanzador Windows (`lanzador.cmd`)**: corregida la expansión de `%RC%` fuera de bloque entre paréntesis para mostrar el código real de salida en caso de error.
- **Guía web (`web_guide.py`)**: corregida la invocación a `BootstrapUseCase.execute(check_only=False)`, añadido fallback que instala `PyJWT` y `cryptography` directamente en `runtime\python\Lib\site-packages` mediante el Python del sistema cuando el embebido no incluye `pip`, y refresco en caliente de `_token_signer` tras la instalación.

### Mejorado

- **Guía web interactiva (`inicio.html`, `gtm.css`, `gtm.js`, `web_guide.py`)**:
  - Tema claro por defecto, barra de progreso interactiva y banner con el siguiente paso recomendado.
  - Pasos completados (incluyendo Paso 4 tras diagnóstico válido) contraídos automáticamente y recuperables a demanda, con actualización inmediata tras cada acción.
  - Inicio de sesión rápido con GitHub (OAuth Device Flow con `DEFAULT_CLIENT_ID`) como opción principal en el Paso 2 (`/api/login/start` y `/api/login/status`).
  - Selector nativo de archivos y carpetas (**Examinar...** vía `/api/browse`) en los campos de ruta.
  - Salida legible en español con lista de comprobaciones y detalle JSON desplegable.

---

## [0.3.4] — 2026-12-26

### Corregido

- **Detección de `.github/workflows/` en `gtm exec -- git push` y `gtm ship`**: nuevo helper compartido `detect_outgoing_workflow_changes()` en `use_cases.py` (reutilizado por `ecosystem_use_cases.py`) que inspecciona `@{u}..HEAD` cuando no se indica rama, usa el destino remoto en refspecs `local:remota` y solo cae a `HEAD` si no hay upstream. Corregido también el reintento automático de `ExecWithSessionUseCase.execute` para preservar `effective_perms` (`workflows: write`), con aviso de 1 línea en `stderr` únicamente si falla un push que ya solicitó `workflows: write`.

### Añadido

- **`gtm ship`**: nuevos flags `--add`/`--file`, `-x`/`--exclude` y `--skip-forbidden` para controlar el staging selectivo y omitir archivos locales/sensibles con `--all`.
- **`gtm status`**: `get_git_summary()` incluye listas compactas `staged`, `modified`, `untracked`, `forbidden` y `files_truncated` (máximo 50 elementos por categoría).
- **Documentación del plugin**: `SKILL.md` indica explícitamente la detección automática de `.github/workflows/` en `@{u}..HEAD`.

---

## [0.3.3] — 2026-12-26

### Corregido

- **`cli.py` y `errors.py`**: captura explícita de `PermissionError` en `run()` (sin exponer rutas ni secretos) con `sugerencia` accionable para entornos sandbox (`~/.config`, `~/.gemini`, `AppData`), indicando reintentar fuera del sandbox o usar `git` local nativo si solo es lectura. `InternalError` ahora admite `suggestion` opcional.

---

## [0.3.2] — 2026-12-26

### Corregido

- **`gtm ship` (`ShipUseCase`) y `find_forbidden_git_status_files()`**: cuando se usa `gtm ship -m "..."` (sin `--all`), el bloqueo `SECURITY_BLOCKED` ahora solo inspecciona archivos en **staging** (`staged_only=True`), en coherencia con la propia sugerencia del error. Con `--all`, `--check-only` o sin `-m` sigue validando todo `git status`.
- **`gtm update` (`run_self_update`)**: detección estructurada de *dirty worktree* (`status --porcelain` con `strip=False`) antes de `git pull --ff-only`, manteniendo el respaldo local automático y devolviendo anomalía (`dirty_worktree` / `pull_failed`), `status` compacto y `consejo` accionable sin exigir un `git status` adicional.

### Documentación

- Plantilla `SKILL.md` (`agent_integrator.py`): aclarado en una línea que `exec -- ...` y `update` crean instantáneas *append-only* del *worktree* antes de comandos destructivos o de sincronización (`commit`, `push`, `pull`, `merge`, `rebase`, `cherry-pick`) sin hacer `commit` en la rama.

---

## [0.3.1] — 2026-12-25

### Añadido

- Paridad completa del autoactualizador y sincronización de integraciones locales con `ECOSISTEMA_V1` (`Guarda-Tokens` v1.2.3):
  - `read_version_from_disk()` en `agent_integrator.py` para leer `APP_VERSION` directamente desde disco (usado en `get_version_info()`, `detect_agent_targets()`, `install_agent_integration()` y `run_self_update()`).
  - Resincronización de integraciones en un subproceso nuevo tras un `git pull --ff-only` con cambios reales (guarda anti-recursión `GTM_UPDATE_RESYNC_CHILD`).
  - `integraciones_actualizadas` en la salida de `gtm update` y `gtm doctor`.
  - `auto_sincronizar_integraciones_si_desactualizadas()` local, sin red, idempotente, segura ante `OSError`/`PermissionError` y desactivable con `GT_NO_AUTO_INTEGRATIONS=1` o `GTM_NO_AUTO_INTEGRATIONS=1`.
  - Conexión silenciosa de la autoactualización en la invocación normal del CLI (omitiendo `version`, `doctor` y `update`) y con reporte explícito en `gtm doctor`.
  - Generación de `rules/AGENTS.md` en el plugin nativo de Antigravity (`antigravity-plugin`) y regla obligatoria de la triada **`gt` + `norma` + `gtm`** (prohibición de sustitución nativa y fallback solo ante fallo o ausencia) en todas las plantillas.
  - Detección de idempotencia (`sin_cambios` / `actualizado`) en `install_agent_integration()` y estado `actualizable` de pilares hermanos en `gtm update --check`.
  - Copias de seguridad locales automáticas de doble nivel (`short` y `long` con retenciones distintas vía `GitBackupManager.ensure_backup_before_destructive`) antes de `git pull --ff-only` en `gtm update` y antes de sincronizar pilares hermanos con `--sync-ecosystem` (omitidas en `--check`).
  - Delegación no bloqueante opcional a `gt` (`gtm update --async` → `POST /api/job` en `gt_bridge.py`, respondiendo `FINALIZAR_TURNO` / `polling_permitido: false` cuando `gt` devuelve `202 Accepted`, con fallback local transparente si `gt` no responde).

### Pruebas

- Añadidas pruebas unitarias aisladas en `tests/unit/test_updater.py` cubriendo `check_only`, idempotencia (`sin_cambios`), detección de versión más nueva en disco, autoactualización y opt-out por variable de entorno, resincronización post-pull en subproceso, conexión en `doctor`/CLI y validación de la regla obligatoria de la triada.

## [Sin versión] — 2026-12-11

### Documentación

- Créditos actualizados en `README.md` (§11): incorporados **Muse Ember 1.1** (adopción NORMA, PR #1 y PR #2) y **NVIDIA Nemotron 3.5 Lightning 30B-A3B-NVFP4** como colaboradores técnicos; ChatGPT ya figuraba.

## [Sin versión] — 2026-12-10

### Añadido

- Migración documental a las zonas del estándar NORMA: documentos obligatorios en la raíz (`CHECKLIST.md`, `GLOSARIO.md`, `INDICE.md`, `AREAS.md`, `SIVP.md`), normas en `UNIVERSALES/` (arquitectura movida desde `docs/ARQUITECTURA.md`, código, seguridad, criptografía postcuántica, licencias, repositorio, pruebas), `PROCEDIMIENTOS/verificar-cambios.md`, `VERIFICACION/baterias.md`, `docs/ROADMAP.md` y `docs/PLANTILLAS/FICHA_ROADMAP.md`.
- Workflow `.github/workflows/verificar.yml`: auditoría documental de NORMA bloqueante, verificación DCO en pull requests y escaneo de secretos bloqueante (excluidos los fixtures falsos de `tests/`); la auditoría de seguridad de NORMA queda en modo asesor por falsos positivos sobre identificadores `token`/`secret`, omnipresentes en este gestor.
- Declaración y plan de migración postcuántica en `UNIVERSALES/criptografia.md`.

### Corregido

- Enlaces a IDEA-001 e IDEA-002 actualizados a `docs/IDEAS/IMPLEMENTADAS/` (las fichas se movieron al implementarse las ideas).
- Referencias a la arquitectura actualizadas a `UNIVERSALES/arquitectura.md` (ADR-0001, ADR-0002, ADR-0003, índice de documentación y árboles de `README.md`/`AGENTS.md`).
- `AGENTS.md`: licencia corregida a la dual declarada en `LICENSING.md`.
- `herramientas/benchmark_tokens.py`: ruta de la arquitectura actualizada a `UNIVERSALES/arquitectura.md`.

### Verificación

- `norma auditar documentacion`: 21/21 documentos obligatorios, sin fallos ni enlaces rotos.
- Suite propia sin cambios de código (solo documentación y workflow): 106 pruebas en verde.

## [0.1.0] — 2026-12-04

### Añadido

- Almacenamiento seguro de sesión (`FileSessionStore`) con cifrado DPAPI en Windows y permisos `0600` en POSIX ([ADR-0006](docs/DECISIONES/ADR-0006-almacenamiento-sesion-y-perfiles.md)).
- Comandos `start`, `logout`, `git-credential`, `exec` (`GIT_CONFIG_COUNT` en memoria) y `menu` interactivo (0–10).
- Ciclo completo F2 de tokens temporales de instalación (`app token`, caché cifrada con renovación automática a los 5 min, `app revoke` vía `DELETE /installation/token`).
- Perfiles multi-proyecto (`--profile` / `GTM_PROFILE`) y campo opcional `oauth_client_id` en `config.json`.
- Verificación de herramientas e integridad SHA-256 (`tools status`, `tools verify`, `tools install` con protección ZipSlip/TarSlip) y lanzador `herramientas/ubuntu/lanzador.sh`.
- CI multiplataforma en `.github/workflows/ci.yml` (`ubuntu-latest` y `windows-latest`) y suite de conformidad `gtm/v1` (75 pruebas en verde).

### Corregido

- Cabecera `Accept: application/json` en `/login/device/code` (`oauth.py`), apertura automática del navegador en `LoginUseCase`, reenvío de `--scope` (`repo workflow`) y detección de rama actual en `menu.py`.
- Limpieza de temporales (`tmp_pip/`, `tmp_tests/`) y consolidación en `lanzador.cmd` como lanzador único en Windows.

## [Sin versión] — 2026-12-02

### Añadido

- Creación del repositorio público GitHub Token Manager.
- Incorporación de la licencia GNU General Public License v3.0 (GPL-3.0).
- Definición inicial de la estructura de directorios del proyecto.
- Incorporación de las convenciones de organización y documentación.
- Preparación de las plantillas para fichas técnicas y fichas de ideas.
- Elaboración de la propuesta ADR-0001 sobre gestión de dependencias y aislamiento del entorno.
- Documentación inicial del proyecto mediante README.
- Creación del índice general de documentación.
- Incorporación de las normas de contribución.
- Incorporación de las instrucciones generales para agentes de programación.
- Plantilla de Pull Request en `.github/PULL_REQUEST_TEMPLATE.md`, alineada con la guía de contribución.
- ADR-0002 sobre lenguaje, runtime embebido y portabilidad a Rust.
- ADR-0003 sobre arquitectura modular, contratos y límites.
- Esqueleto F0 del paquete con capas dominio, aplicación, infraestructura, presentación y raíz de composición.
- Comando `platform` con salida JSON `gtm/v1`, códigos de salida estables y errores tipados.
- `pyproject.toml` con los metadatos del paquete.
- Suite unitaria inicial: 7 pruebas de dominio, caso de uso, CLI y regla de dependencia entre capas.
- ADR-0004 sobre criptografía y firma de JWT (PyJWT + `cryptography`).
- Autenticación de la app (F1): firma RS256 del JWT, cliente de la API de GitHub, configuración JSON y carga de clave PEM.
- Comandos `app verify` y `app installations` con opción `--config`.
- Suite ampliada a 28 pruebas: firma y verificación independiente del JWT, mapeo de errores HTTP (401/403/red) contra servidor local, configuración y claves.
- Clave RSA de prueba como fixture (`tests/fixtures/`), generada solo para tests y excluida del concepto de secreto.
- Comandos de diagnóstico `doctor`, `whoami` e `init`: `doctor` verifica configuración, clave, firma y (con `--network`) acceso real a GitHub; `whoami` verifica un token personal sin mostrarlo; `init` crea un `config.json` de plantilla.
- Lanzadores `gtm.ps1` y `gtm.cmd` que preparan `PYTHONPATH` y ejecutan el programa sin configuración previa.
- `config.json` de plantilla y guía de uso en `recursos/ejemplos/`.
- Suite ampliada a 43 pruebas (se añaden doctor, whoami e init).
- ADR-0005 y comando `gtm login`: OAuth device flow nativo con fallback a GitHub CLI, decisión del propietario.
- Cliente `infrastructure/oauth.py` y caso de uso `LoginUseCase` para el login con navegador.
- Suite ampliada a 47 pruebas (se añaden las del device flow).

### Corregido

- Cerradas las cercas de código que quedaban abiertas en `README.md`, `AGENTS.md`, `docs/ARQUITECTURA.md` y `docs/DECISIONES/ADR-0001-gestion-dependencias.md`.
- Eliminadas las etiquetas de escape HTML que envolvían tres encabezados de este historial.
- Restituidas tildes y eñes en `docs/MODULOS/README.md`, `docs/DECISIONES/README.md`, `docs/ALGORITMOS/README.md`, `docs/PRUEBAS/README.md`, `docs/PRUEBAS/estrategia_pruebas.md`, `docs/IDEAS/README.md`, `docs/HISTORIAL/README.md` y `docs/PLANTILLAS/README.md`.
- Sustituido el marcador sin resolver de los cinco README de `docs/IDEAS/` por la descripción del estado correspondiente.
- Suprimida la nota obsoleta que declaraba pendiente la incorporación de las plantillas, ya presentes en `docs/PLANTILLAS/`.
- Añadidos a los árboles de estructura de `README.md` y `AGENTS.md` los directorios locales `runtime/`, `binarios/`, `datos/` y `compilaciones/`.
- Añadida la sección 5 de `AGENTS.md` con el comando de pruebas al que remite `CONTRIBUTING.md`.
- Normalizados los saltos de línea a LF y añadido salto final en los Markdown afectados.

### Documentación

- Completadas las secciones 5 a 10 de `docs/ARQUITECTURA.md` y cerrado el diagrama de la sección 4.
- Completadas las secciones 5 a 10 de `docs/DECISIONES/ADR-0001-gestion-dependencias.md` conforme a la plantilla de diez apartados.
- Detallado el historial del proyecto en `docs/HISTORIAL/CHANGELOG.md`.
- Registrada la ejecución real de pruebas en `docs/PRUEBAS/estrategia_pruebas.md`: 0 pruebas ejecutadas, salida `NO TESTS RAN` y código de salida 5.
- Actualizada la estrategia de pruebas con el comando real (`PYTHONPATH=src`) y las ejecuciones registradas.
- Actualizado el mapa de módulos en `docs/MODULOS/README.md` con el esqueleto F0 y la fase F1.
- Créditos a ChatGPT (OpenAI) y DeepSeek incorporados en `CONTRIBUTING.md` y `README.md`.
- Ampliadas las plantillas oficiales con resumen de conocimiento, decisiones pendientes, criterios de aceptación y ciclo de vida de la idea, manteniendo diez y siete secciones.

### Decisiones y criterios establecidos

- Windows y Ubuntu como plataformas objetivo.
- GitHub CLI (`gh`) como dependencia opcional.
- Instalación de dependencias por usuario como opción predeterminada propuesta.
- Instalación por sistema como alternativa explícita.
- Runtime privado e independiente como requisito condicionado a la elección de Python.
- Gestión directa de GitHub Apps y tokens mediante la API oficial de GitHub como objetivo del núcleo.
- Independencia respecto a agentes y herramientas de programación concretos.
- Desarrollo y documentación en español.
- Python como lenguaje de las primeras versiones.
- Runtime CPython embebido, sin dependencia del Python del sistema.
- Dependencias preparadas durante la construcción, sin `pip` en tiempo de ejecución.
- GitHub CLI opcional, con descarga e instalación verificadas.
- Migración posterior a Rust como objetivo declarado, con reglas de portabilidad.
- Monolito modular con puertos y adaptadores como estilo arquitectónico (ADR-0003).
- PyJWT + `cryptography` para firmar el JWT de la app, detrás del puerto `TokenSigner` (ADR-0004).
- CLI como interfaz inicial, con servicio local pospuesto.
- Contratos JSON versionados y códigos de salida estables.
- Identificadores de código en inglés y documentación en español.

### Pendiente

- Aprobación formal del ADR-0001; el ADR-0002 ya está aprobado.
- Aprobación del ADR-0003 de arquitectura modular.
- Redacción del ADR de empaquetado y fijación de la versión de CPython que se distribuirá.
- Definición del mecanismo de almacenamiento seguro de credenciales.
- Definición de la arquitectura general.
- Diseño del sistema de autenticación y almacenamiento seguro.
- Implementación del núcleo de la aplicación.
- Integración, seguridad y compatibilidad; la suite está en verde con 28 pruebas.
- Contacto con la API real de GitHub con credenciales de una app de prueba.
- Tokens de instalación: creación, caché, revocación y uso (F2).
- Implementación de la suite de conformidad independiente del lenguaje.
- Preparación de la distribución multiplataforma.

---

## Convenciones del historial

Se utilizarán las siguientes categorías:

| Categoría | Descripción |
|---|---|
| `Añadido` | Nuevas funcionalidades, archivos o componentes. |
| `Modificado` | Cambios en funcionalidades o componentes existentes. |
| `Corregido` | Correcciones de errores. |
| `Seguridad` | Cambios relacionados con seguridad y protección. |
| `Eliminado` | Funcionalidades o componentes retirados. |
| `Documentación` | Cambios en documentación y procedimientos. |
| `Decisiones` | Decisiones arquitectónicas y técnicas. |
| `Pendiente` | Tareas todavía no completadas. |

Las versiones publicadas seguirán un esquema de versionado semántico:

`MAJOR.MINOR.PATCH`

- **MAJOR:** cambios incompatibles con versiones anteriores.
- **MINOR:** incorporación de funcionalidades compatibles.
- **PATCH:** correcciones compatibles.

No se asignarán números de versión a entregas que todavía no constituyan una versión identificable del software.

Las entradas del historial deberán reflejar cambios reales y verificables. Las tareas previstas no se registrarán como funcionalidades implementadas.
