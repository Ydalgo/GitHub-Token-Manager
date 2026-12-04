# Módulos

Documentación de los módulos del código fuente.

Cada documento debe describir el comportamiento real, responsabilidades, entradas, salidas, dependencias, errores, seguridad, pruebas y limitaciones.

## Estado actual

El paquete contiene el esqueleto F0 (ADR-0003): capas, comando `platform` y regla de dependencia. Sin funcionalidad de credenciales todavía.

| Ruta | Responsabilidad | Estado |
|---|---|---|
| `domain/models.py` | Modelos puros (`SystemInfo`) | Implementado |
| `errors.py` | Errores tipados y códigos de salida 0-8 | Implementado |
| `application/ports.py` | Puertos abstractos (`SystemInfoProvider`) | Implementado |
| `application/use_cases.py` | Caso de uso `PlatformInfoUseCase` | Implementado |
| `infrastructure/platform.py` | Detección de sistema, arquitectura y rutas | Implementado |
| `infrastructure/clock.py` | Reloj UTC del sistema | Implementado |
| `infrastructure/jwt_signer.py` | Firma RS256 del JWT de la app (PyJWT) | Implementado (ADR-0004) |
| `infrastructure/github_api.py` | Cliente REST de GitHub con mapeo de errores | Implementado (f1) |
| `infrastructure/storage.py` | Configuración JSON y carga de clave PEM | Implementado |
| `presentation/cli.py` | CLI con salida JSON `gtm/v1` | Implementado |
| `__main__.py` | Raíz de composición | Implementado |

Diagnóstico y arranque:

| Comando | Función |
|---|---|
| `.\gtm.ps1` / `gtm.cmd` | Lanzador; fija `PYTHONPATH=src` y ejecuta el programa | 
| `gtm platform` | Diagnóstico del sistema, rutas y versión |
| `gtm doctor [--config R] [--network]` | Comprueba configuración, clave, firma y (con `--network`) acceso real a GitHub; indica el siguiente paso |
| `gtm whoami [--token T]` | Verifica un token personal contra GitHub real; nunca lo muestra |
| `gtm init [--dir D] [--app-id N] [--key-path R]` | Crea un `config.json` de plantilla |
| `gtm app verify` / `gtm app installations` | Verifica la app y lista instalaciones |
| `gtm login` | OAuth device flow con navegador; requiere `client_id` de una OAuth App ([ADR-0005](docs/DECISIONES/ADR-0005-login-dispositivo.md)) |

Pendientes: tokens de instalación (crear, cachear, revocar, usar), almacén seguro, descargas verificadas e instalador de `gh`.

## Cómo documentar un módulo

Cuando se implemente un módulo, se documentará con la [plantilla de ficha técnica](../PLANTILLAS/FICHA_TECNICA.md) y se añadirá su enlace en este índice.
