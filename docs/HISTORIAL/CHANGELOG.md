# Historial detallado de cambios

Registro cronológico inverso de los cambios relevantes del proyecto. El resumen de cambios se mantiene en el [CHANGELOG.md](../../CHANGELOG.md) de la raíz.

## 2026-12-28 — Detección preventiva de colisiones de `gtm` en `PATH` (`RM-32-11`)

| Área | Cambio | Estado |
|---|---|---|
| Instalador PATH Windows (`herramientas/windows/instalar_path.ps1`) | Añadida `Test-GtmPathCollisions` (`Normalize-PathSafe`) para inspeccionar `Get-Command gtm -All`, advertir cuando otro ejecutable `gtm` oculta el shim `%USERPROFILE%\.local\bin\gtm.cmd` o existe con menor prioridad, y añadido el parámetro `-SoloVerificar` para comprobar sin modificar `PATH` | Implementado |
| Entorno y hoja de ruta (`docs/ROADMAP.md`) | Completado `RM-32-11` tras eliminar los restos corruptos de `github-token-manager` en Anaconda (`gtm.exe`, `~ithub_token_manager`, `~ithub_token_manager-0.3.3.dist-info`) y confirmar `gtm status` (`gtm/v1`, `ok: true`) | Verificado |

## 2026-12-25 — Adopcion de `ECOSISTEMA_V1` (`gtm` `0.3.0`)

| Área | Cambio | Estado |
|---|---|---|
| Registro del ecosistema (`dependencias.py`) | Version subida a `0.3.0`; añadido `REPOS_ECOSISTEMA` (`gt`, `gtm`, `norma`) con overrides `GT_REPO_GT`, `GT_REPO_GTM`, `GT_REPO_NORMA`, `default_tools_dir()` (`GT_TOOLS_DIR`) y `detect_ecosystem_pillars()` | Implementado |
| CLI y contrato (`presentation/cli.py`, `errors.py`) | Reconfiguracion UTF-8 en `stdout`/`stderr` al iniciar; flags globales `--compact` (JSON en 1 linea), `--envelope` (compatibilidad) y `--errors-to-stdout` (paridad con `gt` y `norma`); campo `sugerencia` en `_emit_error` (desde `AppError.suggestion` o mapa por codigo); `gtm doctor` reporta `ecosystem` (`gt`, `norma`) y `recomendaciones` | Implementado |
| Autoactualizador (`updater.py`, `use_cases.py`) | `get_version_info()` informa `python_version`, `platform` y `ecosystem`; `gtm update` incorpora `--install-missing`, `--sync-ecosystem` y `--tools-dir` manteniendo `--check` en solo lectura | Implementado |
| Pruebas | Añadido `tests/unit/test_ecosistema_v1.py` (9 pruebas aisladas sin red real) | En verde |

## 2026-12-25 — Saneamiento DRY, registro canonico `dependencias.py` y separacion de CSS/JS/HTML

| Área | Cambio | Estado |
|---|---|---|
| Registro canonico (`dependencias.py`) | Creado `src/github_token_manager/dependencias.py` como fuente unica de version (`0.2.0`), `USER_AGENT`, URLs oficiales con overrides `GTM_*`, timeouts, validacion `is_allowed_url()`, artefacto portable de Python (`windows-amd64` con SHA-256) y metadatos de herramientas externas, consultable tambien via `--json` | Implementado |
| Reutilizacion y eliminacion de deriva | Eliminada la deriva de `User-Agent` (`0.1.0` vs `0.2.0` vs `GitHub-Token-Manager`) en `github_api.py`, `oauth.py`, `tools.py`, `git_local.py` y `app_manifest.py`; centralizado `APP_DIR_NAME` en `platform.py`, `APP_VERSION` en `__init__.py` y `get_runtime_artifact()` en `herramientas/preparar_runtime.py` | Implementado |
| Assets web (`recursos/web/`) | Extraidos estilos CSS, logica JS y plantillas HTML embebidas en `web_guide.py` y `app_manifest.py` hacia `recursos/web/gtm.css`, `recursos/web/gtm.js`, `recursos/web/inicio.html`, `recursos/web/manifest_redirect.html` y `recursos/web/manifest_resultado.html`, servidos en `/static/gtm.css` y `/static/gtm.js` | Implementado |
| Pruebas | Añadida suite `tests/unit/test_dependencias.py` (6 pruebas anti-deriva de version, `User-Agent`, SHA-256, `asegurar_python.ps1` y assets web separados) y actualizada `tests/unit/test_inicio.py` | En verde |

## 2026-12-19 — Instalacion de Git sin bloqueo en Temp, App existente en guia web y soporte OpenCode en Windows

| Área | Cambio | Estado |
|---|---|---|
| Instalador Git Windows (`git_local.py`) | `auto_install_git_windows()` redirige `TEMP`/`TMP` a `datos/descargas/tmp` y añade `/SUPPRESSMSGBOXES` y `/CURRENTUSER` al instalador Inno Setup para evitar `Error 5: Acceso denegado` en `AppData\Local\Temp` y caer en silencio al modo `portable-binarios` si falla | Implementado |
| Guía web (`web_guide.py`) | Paso 2 muestra aviso cuando ya hay configuración guardada y añade desplegable para conectar una GitHub App existente (`POST /api/setup/existing` con `app_id` + `.pem`) o importar clave cifrada (`POST /api/setup/import` con `.gtmpem`) | Implementado |
| Integración OpenCode (`agent_integrator.py`) | Ampliada detección de carpetas de OpenCode en Windows (`.config/opencode`, `.opencode`, `.local/share/opencode`, `APPDATA`/`LOCALAPPDATA`) y corregido el comando fallback en `SKILL.md` para no anteponer `& ` (exclusivo de PowerShell) en agentes `cmd.exe`/`bash` como OpenCode | Implementado |
| Pruebas | Añadidas 3 pruebas unitarias en `test_inicio.py` y `test_agent_integrator.py` (10 pruebas ejecutadas en verde) | En verde |

## 2026-12-19 — Arranque autónomo sin Python previo, consola informativa que no se cierra y guía web autohospedada

| Área | Cambio | Estado |
|---|---|---|
| Lanzadores (`lanzador.cmd`, `lanzador.sh`, `asegurar_python.ps1`) | `lanzador.cmd` prioriza `runtime\python\python.exe`, ignora el stub de Microsoft Store y descarga automáticamente Python 3.12.10 embebido oficial verificado por SHA-256 (`4acbed6d...`) si falta Python en el equipo; al lanzarse sin parámetros ejecuta `inicio` y usa `pause` en errores para no cerrar la ventana en silencio | Implementado |
| Guía web autohospedada (`web_guide.py`) | Servidor HTTP local en `127.0.0.1` con página paso a paso para principiantes (estado de Python/Git/App/sesión, asistente GitHub App en 1 clic, diagnóstico e integración de editores IA) y protección CSRF (`X-GTM-Token`) | Implementado |
| Consola de inicio (`inicio.py`, `cli.py`, `__main__.py`) | Nuevo subcomando `gtm inicio` (`--no-browser`) que abre la guía web local y mantiene una consola informativa en español hasta que el usuario decide salir | Implementado |
| Pruebas | `tests/unit/test_inicio.py` (3 pruebas de servidor web local, CSRF, consola `inicio` y lanzadores) | En verde |

## 2026-12-15 — Autoactualizador (`gtm update`), visibilidad de versión (`gtm version`) y detección de desfase en extensiones

| Área | Cambio | Estado |
|---|---|---|
| Versión (`__init__.py`, `cli.py`) | Versión subida a `0.2.0`; añadidos `gtm -V` / `gtm --version` y `gtm version` con commit local y estado de extensiones | Implementado |
| Integrador (`agent_integrator.py`) | Marcador `<!-- gtm-version: ... -->` en `SKILL.md` / `.mdc` y `plugin.json` dinámico; `detect_agent_targets()` informa `installed_version`, `current_version` y `up_to_date` | Implementado |
| Autoactualizador (`updater.py`) | `gtm update` (`--check`, `--no-pull`, `--no-path`, `--no-integrations`) ejecuta `git pull --ff-only`, sincroniza el shim `gtm.cmd` en `PATH` y actualiza todas las extensiones instaladas | Implementado |
| `gtm ship` y `PATH` (`use_cases.py`, `agent_integrator.py`) | Subcomando `gtm ship` (valida que no haya `.db`/`.log`/`.env*`/`.pem`/`.key` ni `datos/`/`runtime/`/`binarios/`/`compilaciones/` en `git status` antes de hacer `push`) y detección real del `PATH` de usuario en Windows | Implementado |
| Pruebas | `tests/unit/test_updater.py` y `tests/unit/test_auto_app.py` (incluye validación `gtm ship` y `SECURITY_BLOCKED`) | En verde |

## 2026-12-15 — Auto-aprovisionamiento efímero F2 en `exec`, inferencia en `app token`, presets y soporte `pwsh`

| Área | Cambio | Estado |
|---|---|---|
| Dominio (`github_command.py`) | Reglas puras para parsear URLs/slugs de GitHub (`parse_github_repo_slug`), extraer `-C <dir>`, inferir repositorio desde `git clone`/`gh --repo`, inferir permisos mínimos por subcomando (`infer_permissions_from_command`) y presets `read`/`write`/`pr` | Implementado |
| Casos de uso (`use_cases.py`) | `CreateInstallationTokenUseCase` deduce `--repo` e `--installation-id` desde `remote.origin.url` y genera tokens efímeros en memoria (`issue_ephemeral_token`/`revoke_ephemeral_token`); `ExecWithSessionUseCase` auto-aprovisiona y revoca al terminar cuando no hay sesión activa o con `--auto-app` | Implementado |
| CLI y Windows (`cli.py`, `gtm.cmd`, `instalar_path.ps1`) | Presets `--read`, `--write`, `--pr` y `--auto-app` en `exec` y `app token`; shim `gtm.cmd` en raíz y script `herramientas/windows/instalar_path.ps1` para registrar `gtm` en `PATH` de usuario; `agent_integrator.py` y `SKILL.md` actualizados para PowerShell (`& "..."`) y nota de sandbox | Implementado |
| Pruebas | `tests/unit/test_auto_app.py` (7 pruebas unitarias de dominio, casos de uso y CLI) | En verde |

## 2026-12-04 — Propuesta ADR-0007 (respaldo local append-only) e IDEA-002 (nube cifrada)

| Área | Cambio | Estado |
|---|---|---|
| Decisiones | Implementado [ADR-0007](../DECISIONES/ADR-0007-respaldo-local-append-only-y-privilegio-minimo.md) (`domain/backup_policy.py`, `infrastructure/backup_store.py`, `BackupUseCase`, barrera en `exec`, `gtm backup *`, opción 13 en menú, avisos OAuth completo y pruebas en `tests/unit/test_backup.py`) | Implementado |
| Mejoras 1–6 | Integración `gtm backup` en `agent_integrator.py` y `SKILL.md`; asistente `gtm setup` + App Manifest (`app_manifest.py`, opción 14 en menú); confirmación `--confirm-destructive` para `gh * delete`; cuota `max_size_mb` y `free_disk_bytes`; hooks `install-hooks`/`uninstall-hooks`; y [ADR-0008](../DECISIONES/ADR-0008-respaldo-remoto-nube-cifrado.md) + puerto `CloudBackupProvider` | Implementado / Propuesto (ADR-0008) |
| Ideas futuras | Registrada [IDEA-002](../IDEAS/IMPLEMENTADAS/IDEA-002-respaldo-remoto-nube-cifrado.md) para replicación cifrada en nube (Google Drive, AWS S3, OneDrive) | Registrado |

## 2026-12-04 — Empaquetado portable, auditoría ampliada y ADR-0008 (nube cifrada E2EE)

| Área | Cambio | Estado |
|---|---|---|
| Runtime y empaquetado | `herramientas/preparar_runtime.py`, paquete portable `compilaciones/github-token-manager-v0.1.0.zip` + `.sha256` y arranque verificado | Implementado |
| Seguridad | Auditoría ampliada en `tests/unit/test_security.py` (sin secretos en `backup`/`setup`/`manifest` y bloqueo de path traversal) | Verificado |
| Nube cifrada (`ADR-0008`) | `cloud_crypto.py` (AES-256-GCM + DPAPI/`0600`), `cloud_providers.py` (`folder` y `rclone`), `CloudBackupUseCase`, `gtm backup cloud *` y `tests/unit/test_cloud_backup.py`; movida [IDEA-002](../IDEAS/IMPLEMENTADAS/IDEA-002-respaldo-remoto-nube-cifrado.md) a `IMPLEMENTADAS/` | Implementado |
| Pruebas | Suite completa en Windows: **96 pruebas en verde** (84 unitarias, 8 integración, 4 conformidad) | En verde |

## 2026-12-04 — Custodia cifrada del .pem, alta de dispositivos y revocación reforzada (ADR-0009)

| Área | Cambio | Estado |
|---|---|---|
| Custodia `.pem` (`ADR-0009`) | `pem_store.py` (sellado `.pem.dat` DPAPI/`0600`, exportación/importación `.gtmenc`, `--add-device` con captura y borrado del `.pem` en `Descargas`), rutas personalizables (`--data-dir`/`GTM_DATA_DIR`, `--config-dir`/`GTM_CONFIG_DIR`, `--vault-dir`), cifrado posterior (`--seal-existing --delete-plaintext`), soporte en `FileKeyProvider` y `save_manifest_credentials` | Implementado |
| Revocación y UX | `--revoke-after` / `auto_revoke_after_exec` en `ExecWithSessionUseCase`, auto-revocación al salir de `menu.py`, comparativa de niveles (bondades/defectos) en `gtm setup` y punto 7 en `SKILL.md` / `agent_integrator.py` | Implementado |
| Pruebas | `tests/unit/test_pem_vault_and_revoke.py` (7 pruebas); suite completa en **103 pruebas en verde** | En verde |
| Anti-prompt-injection | Lista blanca `git`/`gh` por defecto en `gtm exec` (`BINARY_NOT_ALLOWED`), bloqueo de `push --force` sobre `main`/`master`/`release/*` (`PROTECTED_BRANCH_BLOCKED`) y registro `audit.jsonl` encadenado por SHA-256 (`gtm audit verify`) | Implementado |
| Nube nativa (`ADR-0010`) | `NextcloudWebDavCloudProvider` (WebDAV HTTPS), `S3CompatibleCloudProvider` (Cloudflare R2 y AWS S3 con firma SigV4), `CloudCredentialStore` (DPAPI/`0600`), subida automática `--auto on|off`, submenú en `menu.py` y pruebas HTTP simuladas (suite en **104 pruebas en verde**) | Implementado |
| Niveles 2 y 3 (`ADR-0009`) | `PemUnlockSessionStore` (`.pem.l2` AES-256-GCM + `gtm app unlock|lock`), `broker.py` (`GtmBrokerServer` + `BrokerTokenSigner` + `gtm broker start|status`) y suite en **105 pruebas en verde** | Implementado |
| Corrección CLI (`--repo`) | `CreateInstallationTokenUseCase` normaliza `owner/repo` o URL `.git` al nombre corto exigido por GitHub (`422` evitado); suite en **106 pruebas en verde** | Implementado |

## 2026-12-04 — Verificación real de F2 (aislamiento y revocación) e IDEA-001

| Área | Cambio | Estado |
|---|---|---|
| Pruebas reales F2 | Verificados `doctor --network`, `app installations`, `app token` acotado a `GitHub-Token-Manager`, rechazo `403` sobre `Ydalgo/Norma` y `app revoke` en `docs/PRUEBAS/estrategia_pruebas.md` | Verificado |
| Ideas futuras | Registrada [IDEA-001](../IDEAS/IMPLEMENTADAS/IDEA-001-asistente-configuracion-github-app.md) para asistente guiado/Manifest de configuración de GitHub App | Registrado |

## 2026-12-04 — Licencia dual (EUPL-1.2 | AGPL-3.0), NOTICE y DCO

| Área | Cambio | Estado |
|---|---|---|
| Licencias y gobernanza | Replicado el modelo de `Ydalgo/Norma`: `LICENSING.md`, `LICENSE-EUPL-1.2.txt`, `LICENSE-AGPL-3.0.txt`, `NOTICE` y `DCO` | Implementado |
| Empaquetado | Actualizados `README.md`, `CONTRIBUTING.md`, `pyproject.toml` y `herramientas/empaquetar.py` | Implementado |

## 2026-12-04 — Detección DCO/CLA (`gtm git contrib-check` y `--signoff`)

| Área | Cambio | Estado |
|---|---|---|
| Colaboración | `check_contribution_policy`, `gtm git contrib-check` y `--signoff` (`format.signoff=true`) | Implementado |
| Skills | Regla DCO/CLA añadida en `agent_integrator.py` y `SKILL.md` (aviso obligatorio al humano para CLA) | Implementado |
| Pruebas | Suite completa con 87 pruebas (75 unitarias, 8 integración, 4 conformidad) | En verde |

## 2026-12-04 — Compatibilidad con Git local (`gtm git` y opción 12 del menú)

| Área | Cambio | Estado |
|---|---|---|
| Git local | `infrastructure/git_local.py`, `LocalGitUseCase`, `gtm git {status,install,configure}` y opción 12 en `menu.py` | Implementado |
| Pruebas | `tests/unit/test_git_local.py`: 3 nuevas pruebas; suite en 86 | En verde |

## 2026-12-04 — Benchmark reproducible de ahorro de tokens

| Área | Cambio | Estado |
|---|---|---|
| Benchmark | `herramientas/benchmark_tokens.py` y `docs/PRUEBAS/benchmark_tokens.md` (93.54 % tokens / 90.42 % tiempo) | Verificado |
| Seguridad | `docs/PRUEBAS/auditoria_seguridad.md` y batería ampliada en `tests/unit/test_security.py` | Verificado |
| Pruebas | Suite completa con 83 pruebas (71 unitarias, 8 integración, 4 conformidad) | En verde |

## 2026-12-04 — Caducidad local de sesión (TTL 1 hora) y roadmap Git local

| Área | Cambio | Estado |
|---|---|---|
| Seguridad | `FileSessionStore`: TTL local de 3600 s (1 hora, `GTM_SESSION_TTL`) con limpieza automática al caducar | Implementado |
| Roadmap | Añadida compatibilidad con Git local (comprobación, descarga/instalación/configuración opcional) en `README.md` y `ARQUITECTURA.md` | Documentado |
| Pruebas | Suite completa con 81 pruebas (69 unitarias, 8 integración, 4 conformidad) | En verde |

## 2026-12-04 — Integrador multi-agente (`gtm integrate` y opción 11 del menú)

| Área | Cambio | Estado |
|---|---|---|
| Integrador | `infrastructure/agent_integrator.py`, `AgentIntegrationUseCase`, `gtm integrate {status,install,uninstall}` y opción 11 en `menu.py` | Implementado |
| Agentes | Soporte para Antigravity, Claude Code, Codex, Cursor, OpenCode y DeepSeek Harness (Windows y Ubuntu) | Implementado |
| Pruebas | `tests/unit/test_agent_integrator.py`: 3 nuevas pruebas; suite en 80 | En verde |

## 2026-12-04 — Asociación automática carpeta a perfil (`bind` / `unbind` / `bindings`)

| Área | Cambio | Estado |
|---|---|---|
| Perfiles automáticos | `ProjectBindingStore` en `projects.json` + resolución automática desde el directorio de trabajo en `__main__.py` | Implementado |
| CLI | Comandos `gtm bind <perfil>`, `gtm unbind` y `gtm bindings` | Implementado |
| Pruebas | Suite completa con 77 pruebas (65 unitarias, 8 integración, 4 conformidad) | En verde |

## 2026-12-04 — Plugin Antigravity y empaquetador portable

| Área | Cambio | Estado |
|---|---|---|
| Plugin Antigravity | Empaquetado en `recursos/antigravity/plugin/` (`plugin.json` + `SKILL.md` sin reglas pesadas) | Implementado |
| Empaquetado | `herramientas/empaquetar.py`: genera `.zip` portable y `.sha256` en `compilaciones/` | Implementado |
| Pruebas | Suite completa con 76 pruebas (64 unitarias, 8 integración, 4 conformidad) | En verde |

## 2026-12-04 — Aprovisionamiento SHA-256 (`tools install`) y suite de conformidad `gtm/v1`

| Área | Cambio | Estado |
|---|---|---|
| Aprovisionamiento | `gtm tools install` con descarga HTTPS, validación SHA-256 y protección ZipSlip/TarSlip | Implementado |
| Conformidad | `tests/conformity/test_contract_v1.py`: pruebas de caja negra sobre contrato JSON `gtm/v1` | Implementado |
| Pruebas | Suite completa con 75 pruebas (63 unitarias, 8 integración, 4 conformidad) | En verde |

## 2026-12-04 — Limpieza de raíz y ampliación del menú (F2 y tools)

| Área | Cambio | Estado |
|---|---|---|
| Limpieza | Eliminados `gtm.cmd`, `gtm.ps1`, `tmp_pip/` y `tmp_tests/` dejando `lanzador.cmd` como lanzador único en Windows | Completado |
| Menú | Añadidas opciones 9 (token temporal F2 / revocar) y 10 (`tools status`) en `presentation/menu.py` | Implementado |

## 2026-12-04 — Herramientas externas, verificación SHA-256 y lanzador Ubuntu

| Área | Cambio | Estado |
|---|---|---|
| Integridad y herramientas | `infrastructure/tools.py`, `gtm tools status` y `gtm tools verify` (SHA-256) | Implementado |
| Lanzadores | `lanzador.cmd` y `herramientas/ubuntu/lanzador.sh` con prioridad al runtime embebido (`runtime/python/`) | Implementado |
| Pruebas | `tests/unit/test_tools.py`: 2 nuevas pruebas; suite completa en 70 | En verde |

## 2026-12-04 — CI multiplataforma, ADR-0006 y fichas de módulos

| Área | Cambio | Estado |
|---|---|---|
| CI/CD | `.github/workflows/ci.yml`: matriz automática en `ubuntu-latest` y `windows-latest` con Python 3.12 | Implementado |
| Decisiones | `ADR-0006`: almacenamiento seguro de sesión, caché F2 y perfiles multi-proyecto | Aprobado |
| Módulos | Fichas técnicas `docs/MODULOS/session_store.md` y `docs/MODULOS/cli_y_menu.md`, e índice actualizado | Documentado |

## 2026-12-04 — Ciclo completo F2 (caché y revocación) y perfiles multi-proyecto

| Área | Cambio | Estado |
|---|---|---|
| F2 (Caché y revocación) | `FileInstallationTokenCache` cifrada, reutilización antes de caducidad (`--force` para renovar) y `gtm app revoke` (`DELETE /installation/token`) | Implementado |
| Perfiles | Soporte `--profile <nombre>` / `GTM_PROFILE` en `JsonFileConfigStore`, `FileSessionStore` y caché F2 | Implementado |
| Pruebas | Suite completa con 68 pruebas (60 unitarias y 8 de integración) | En verde |

## 2026-12-04 — Tokens temporales F2, personalización multi-proyecto y auditoría de seguridad

| Área | Cambio | Estado |
|---|---|---|
| F2 (GitHub App) | `CreateInstallationTokenUseCase` y `gtm app token --installation-id ... [--repo ...] [--perm k=v] [--save-session]` | Implementado |
| Personalización | `oauth_client_id` opcional en `config.json` y detección de rama actual en `menu.py` | Implementado |
| Seguridad | `ExecWithSessionUseCase` solo inyecta `GIT_CONFIG_*` para `git`; añadida suite `tests/unit/test_security.py` | Implementado |
| Pruebas | Suite completa con 66 pruebas (58 unitarias y 8 de integración) | En verde |

## 2026-12-04 — Almacenamiento seguro de sesión (SessionStore, login/whoami/logout)

| Área | Cambio | Estado |
|---|---|---|
| Puerto | `application/ports.py`: añadido puerto `SessionStore` (`save`, `load`, `clear`) | Implementado |
| Infraestructura | `infrastructure/session_store.py`: `FileSessionStore` con DPAPI en Windows y permisos `0600` en POSIX | Implementado |
| CLI y casos de uso | `LoginUseCase` guarda el token; `gtm whoami` reutiliza la sesión guardada; añadidos `gtm logout`, `gtm git-credential`, `gtm exec`, `gtm start` y `gtm menu`; `lanzador.cmd` abre el menú directamente con Python | Implementado |
| Pruebas | `test_session_store.py` y `test_login.py`: pruebas de DPAPI/ciclo de sesión, navegador, `git-credential`, `exec`, `start`, `menu` y CLI | 63 pruebas en verde |

## 2026-12-04 — Corrección de cabecera Accept en OAuth device flow

| Área | Cambio | Estado |
|---|---|---|
| Código | `infrastructure/oauth.py`: `_post_form` envía siempre `Accept: application/json`, corrigiendo el `JSONDecodeError` en `request_device_code` (`/login/device/code`) | Corregido |
| Pruebas | `tests/integration/test_oauth.py`: 3 pruebas de integración contra servidor local simulando el requisito de `Accept: application/json` | 3 nuevas; suite en 50 |

## 2026-12-03 — Login de dispositivo (gtm login, ADR-0005)

| Área | Cambio | Estado |
|---|---|---|
| Decisión | ADR-0005: device flow nativo con fallback a GitHub CLI | Aprobada por el propietario |
| Código | `infrastructure/oauth.py` (OAuth device flow) y `LoginUseCase` | Implementado |
| CLI | Comando `gtm login [--client-id] [--scope]` | Implementado |
| Pruebas | Device flow simulado: obtención de token, espera y errores | 4 nuevas; suite en 47 |

### Requisito pendiente

Para completar el login con navegador hace falta registrar una **OAuth App** en GitHub y definir su `client_id` (vía `--client-id` o `GHM_OAUTH_CLIENT_ID`). El token obtenido es de usuario, distinto de la credencial de GitHub App (ADR-0002/0004).

## 2026-12-03 — Diagnóstico y uso real (doctor, whoami, init)

| Área | Cambio | Estado |
|---|---|---|
| Código | `DoctorUseCase`, `WhoAmIUseCase`, comando `init` y lanzadores `gtm.ps1`/`gtm.cmd` | Implementado |
| CLI | `doctor [--config] [--network]`, `whoami [--token]`, `init [--dir] [--app-id] [--key-path]` | Implementado |
| Pruebas | Suite ampliada a 43; CLI probada con streams inyectables (se evita la interacción con stderr global) | En verde |
| Ejemplos | `config.json` de plantilla y guía de uso en `recursos/ejemplos/` | Añadido |

### Ejecución real contra GitHub (2026-12-03)

- `whoami --token <token>`: verificado el flujo contra la API real (con token ficticio en las pruebas; el real requiere el token del usuario).
- `doctor --network` con la clave de prueba: configuración ✓, clave ✓, firma ✓; GitHub real reunió con 404 porque la app de prueba no existe, confirmando que la conexión funciona.

### Nota técnica

- La CLI recibió soporte de streams inyectables (`deps["stdout"]`/`deps["stderr"]`) para pruebas deterministas, en vez de depender de redirecciones globales de `sys.stderr`, que interferían con unittest.

## 2026-12-03 — Autenticación de la GitHub App (F1)

| Área | Cambio | Estado |
|---|---|---|
| Decisión | ADR-0004: PyJWT + `cryptography` detrás del puerto `TokenSigner`; RS256 con ventana de 600 s | Aprobada por el propietario |
| Código | `infrastructure/jwt_signer.py`, `github_api.py`, `storage.py`, `clock.py` | Implementado |
| Código | Casos de uso `AppVerifyUseCase` y `ListInstallationsUseCase`; comandos `app verify` e `app installations` | Implementado |
| Pruebas | Suite ampliada a 28: firma con verificación independiente, servidor local de GitHub (200/401/403/red), configuración y claves | En verde |
| Fixtures | Clave RSA de prueba generada solo para tests (`tests/fixtures/`) | Documentada |

### Ejecuciones registradas

| Fecha | Comando | Resultado |
|---|---|---|
| 2026-12-03 | `$env:PYTHONPATH="src"; python -m unittest discover -s tests -v` | 28 pruebas OK; código 0 |
| 2026-12-03 | `$env:PYTHONPATH="src"; python -m github_token_manager app verify` (sin configuración) | `CONFIG_ERROR` en JSON; código 1 |

### Limitaciones

- No se ha contactado con la API real de GitHub: falta que el propietario registre una app de prueba y complete `config.json`.
- Los mensajes de error de la consola Windows pueden mostrar tildes deformadas por el codepage de la consola; el contenido de los archivos es UTF-8 correcto.

## 2026-12-03 — Esqueleto F0 del paquete

| Área | Cambio | Estado |
|---|---|---|
| Código | Capas `domain`, `application`, `infrastructure`, `presentation` y raíz de composición `__main__` | Implementado |
| Código | Comando `platform` con salida JSON `gtm/v1` y códigos de salida 0-8 | Implementado |
| Código | Errores tipados (`errors.py`) y adaptador de plataforma | Implementado |
| Empaquetado | `pyproject.toml` con metadatos del paquete | Implementado |
| Pruebas | 7 unitarias: dominio, caso de uso, CLI y regla de dependencia | En verde |

### Ejecuciones registradas

| Fecha | Comando | Resultado |
|---|---|---|
| 2026-12-03 | `$env:PYTHONPATH="src"; python -m unittest discover -s tests -v` | 7 pruebas OK; código 0 |
| 2026-12-03 | `$env:PYTHONPATH="src"; python -m github_token_manager platform` | JSON con sistema, rutas y versión; código 0 |

### Limitaciones

- La instalación editable (`pip install -e .`) falló en este entorno por permisos del build tracker; el sustituto es `PYTHONPATH=src`.
- Sin funcionalidad de credenciales todavía: cliente de GitHub, JWT, almacén, descargas ni `gh`.
- ADR-0003 pasó a aprobado por instrucción del propietario de continuar.

## 2026-12-02 — Arquitectura modular y contratos

| Área | Cambio | Estado |
|---|---|---|
| Decisión | ADR-0003: monolito modular con puertos y adaptadores, CLI inicial, contratos JSON y códigos de salida | Propuesta |
| Documentación | ARQUITECTURA con mapa de módulos, regla de dependencia y contratos; índices actualizados | Realizado |
| Código | Sin cambios; el paquete sigue conteniendo solo la declaración y la versión | Pendiente |
| Pruebas | Ninguna prueba ejecutada | Pendiente |

Notas:

- El ADR-0003 concreta los límites del código, pero no está aprobado.
- El servicio local y el almacenamiento seguro siguen sin decidir.
- La prueba automática de la regla de dependencia queda pendiente hasta que exista código.

## 2026-12-02 — Decisión de lenguaje, runtime y portabilidad

| Área | Cambio | Estado |
|---|---|---|
| Decisión | ADR-0002: Python, CPython embebido, GitHub CLI opcional y migración a Rust | Aprobada por el propietario |
| Documentación | ADR-0002 creado; README, ARQUITECTURA, ADR-0001, índice de decisiones y estrategia de pruebas actualizados | Realizado |
| Código | Sin cambios; no existe runtime empaquetado ni instalador | Pendiente |
| Pruebas | Ninguna prueba ejecutada | Pendiente |

Notas:

- El runtime deja de ser condicional: el ADR-0002 fija Python y el CPython embebido.
- El ADR-0001 sigue en estado *Propuesto*; solo se actualizaron los estados que dependían del lenguaje.
- La versión exacta de CPython y el método de empaquetado en Ubuntu quedan pendientes de un ADR específico.

## 2026-12-02 — Saneamiento y completado de la documentación

### Contexto

Auditoría de los archivos Markdown del repositorio para comprobar codificación, estructura, cercas de código, enlaces relativos y coherencia con la realidad del proyecto.

### Corregido

| Documento | Defecto detectado | Corrección aplicada |
|---|---|---|
| `README.md` | Bloque `text` del árbol sin cerrar y sin los directorios locales | Cerca cerrada y árbol completado |
| `AGENTS.md` | Bloque `text` sin cerrar y árbol incompleto | Cerca cerrada y árbol completado |
| `docs/ARQUITECTURA.md` | Diagrama Mermaid sin cerrar; documento interrumpido en la sección 4 | Diagrama cerrado y secciones 5 a 10 añadidas |
| `docs/DECISIONES/ADR-0001-gestion-dependencias.md` | Diagrama Mermaid sin cerrar; solo existían las secciones 1 a 4 | Diagrama cerrado y secciones 5 a 10 añadidas |
| `CHANGELOG.md` | Etiquetas de escape HTML envolviendo tres encabezados | Etiquetas eliminadas |
| `docs/IDEAS/*/README.md` | Marcador sin resolver en los cinco archivos | Sustituido por la descripción del estado |
| `docs/MODULOS/README.md` | Español sin tildes | Tildes restituidas |
| `docs/DECISIONES/README.md` | Español sin tildes | Tildes restituidas |
| `docs/ALGORITMOS/README.md` | Español sin tildes | Tildes restituidas |
| `docs/PRUEBAS/README.md` | Español sin tildes | Tildes restituidas |
| `docs/HISTORIAL/README.md` | Español sin tildes | Tildes restituidas |
| `docs/PLANTILLAS/README.md` | Español sin tildes y nota obsoleta sobre plantillas ausentes | Tildes restituidas y nota eliminada |
| `README.md` y `ADR-0001` | Saltos de línea CRLF | Normalizados a LF |
| Varios documentos | Sin salto de línea final | Salto final añadido |

### Añadido

- `.github/PULL_REQUEST_TEMPLATE.md`, plantilla de Pull Request alineada con la sección 12 de `CONTRIBUTING.md`.
- Créditos a ChatGPT (OpenAI) y DeepSeek en `CONTRIBUTING.md` y `README.md`.
- Ampliadas las plantillas oficiales con resumen de conocimiento, decisiones pendientes, criterios de aceptación y ciclo de vida de la idea, manteniendo diez y siete secciones.

### Verificación realizada

| Comprobación | Resultado |
|---|---|
| Archivos Markdown revisados | 24 |
| Cercas de código sin pareja | 0 |
| Enlaces relativos rotos | 0 |
| Codificación | UTF-8 sin BOM |
| Saltos de línea | LF con salto final |
| Encabezados H1 por documento | 1 |
| Etiquetas de escape HTML | 0 |
| Marcadores sin resolver | 0 |
| Secretos detectados | 0 |
| Pruebas ejecutadas | 0 (`python -m unittest discover -s tests -v`, código 5) |

### Limitaciones

- La validación estructural se ha realizado con un script propio sobre los archivos; no se ha ejecutado un validador Markdown externo ni un comprobador de enlaces independiente.
- Los diagramas Mermaid no se han renderizado; solo se ha comprobado su delimitación.
- El contenido añadido a `docs/ARQUITECTURA.md` y a `ADR-0001` es propuesta técnica, no decisión aprobada.

## 2026-12-02 — Inicialización del repositorio

| Área | Cambio | Estado |
|---|---|---|
| Repositorio | Creación pública y licencia GPL-3.0 | Realizado |
| Estructura | Directorios `src/`, `tests/`, `herramientas/`, `recursos/`, `docs/` y `.github/` | Realizado |
| Código | Paquete `github_token_manager` con versión `0.1.0` | Realizado; sin funcionalidad |
| Plantillas | Ficha técnica de diez secciones y ficha de idea de siete secciones | Realizado |
| Decisiones | ADR-0001 sobre gestión de dependencias | Propuesto |
| Documentación | README, índice, arquitectura inicial, contribución e instrucciones para agentes | Realizado |

## Convenciones

- Las entradas se ordenan de la más reciente a la más antigua.
- Las fechas utilizan el formato `AAAA-MM-DD`.
- Se distinguen los cambios realizados, los verificados y los pendientes.
- No se registran como terminadas las tareas que solo están propuestas.
