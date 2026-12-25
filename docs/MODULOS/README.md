# Módulos

Documentación de los módulos del código fuente.

Cada documento debe describir el comportamiento real, responsabilidades, entradas, salidas, dependencias, errores, seguridad, pruebas y limitaciones.

## Estado actual

Implementadas las fases F0, F1, sesión OAuth (ADR-0005), almacenamiento seguro y perfiles (ADR-0006) y el ciclo F2 (creación, caché, renovación y revocación de tokens de instalación):

| Ruta | Responsabilidad | Estado |
|---|---|---|
| `dependencias.py` | Registro canonico de constantes, overrides `GTM_*`/`GT_*`, `REPOS_ECOSISTEMA` (`ECOSISTEMA_V1`), URLs oficiales, timeouts, artefactos de runtime portable (SHA-256) y metadatos de herramientas externas | Implementado |
| `domain/models.py` | Modelos puros (`SystemInfo`) | Implementado |
| `errors.py` | Errores tipados y códigos de salida 0-8 | Implementado |
| `application/ports.py` | Puertos abstractos (`SystemInfoProvider`, `SessionStore`, `InstallationTokenCache`, `GitHubApiClient`, `OAuthDeviceFlow`) | Implementado |
| `application/use_cases.py` | Casos de uso F0, F1, F2, sesión, `exec` y `git-credential` | Implementado |
| `infrastructure/platform.py` | Detección de sistema, arquitectura y rutas | Implementado |
| `infrastructure/clock.py` | Reloj UTC del sistema | Implementado |
| `infrastructure/jwt_signer.py` | Firma RS256 del JWT de la app (PyJWT) | Implementado (ADR-0004) |
| `infrastructure/github_api.py` | Cliente REST de GitHub (app, instalaciones, usuario, creación y revocación F2) | Implementado |
| `infrastructure/oauth.py` | Cliente OAuth device flow | Implementado (ADR-0005) |
| `infrastructure/session_store.py` | [Ficha técnica](session_store.md) — DPAPI / `0600`, caché F2 y perfiles | Implementado (ADR-0006) |
| `infrastructure/storage.py` | Configuración JSON (con `oauth_client_id` y perfiles) y carga de clave PEM | Implementado |
| `infrastructure/tools.py` | Detección de `git`/`gh`/`python` y verificación SHA-256 | Implementado |
| `infrastructure/web_guide.py` | Servidor HTTP local en `127.0.0.1` con guia interactiva, proteccion CSRF y assets separados en `recursos/web/` (`gtm.css`, `gtm.js`, `inicio.html`) | Implementado |
| `presentation/cli.py`, `presentation/menu.py` y `presentation/inicio.py` | [Ficha técnica](cli_y_menu.md) — CLI JSON `gtm/v1`, menú interactivo y consola informativa inicial | Implementado |
| `__main__.py` | Raíz de composición con soporte `--profile` | Implementado |

Pendientes: instalador automático de `gh`.

## Cómo documentar un módulo

Cuando se implemente un módulo, se documentará con la [plantilla de ficha técnica](../PLANTILLAS/FICHA_TECNICA.md) y se añadirá su enlace en este índice.
