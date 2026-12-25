# Estrategia de pruebas

> **Estado:** 167 pruebas totales (155 unitarias, 8 de integración y 4 de conformidad). Verificadas en Windows local (nota: las pruebas con servidor HTTP loopback en `127.0.0.1` requieren ejecutarse con `HTTP_PROXY`/`HTTPS_PROXY` vacíos y `NO_PROXY=127.0.0.1,localhost`).

## 1. Objetivos

- Comprobar que cada módulo cumple el contrato que declara.
- Detectar regresiones en los cambios sucesivos.
- Verificar que no se filtran credenciales en registros, mensajes ni excepciones.
- Validar el comportamiento en Windows y Ubuntu.
- Comprobar automáticamente la regla de dependencia entre capas (ADR-0003).

## 2. Tipos de prueba

| Tipo | Ámbito | Estado |
|---|---|---|
| Unitaria | Modelos de dominio, casos de uso, CLI, firma JWT, configuración, doctor, whoami, init, device flow, `SessionStore`, `git-credential`, `exec`, `start`, `menu`, F2 completo, perfiles, `bind`, integrador de agentes, herramientas SHA-256, empaquetador, seguridad, respaldo local *append-only* (`ADR-0007`), asistente `setup`/Manifest, nube cifrada E2EE (`ADR-0008` + `ADR-0010`) y custodia `.pem` Niveles 1–3/revocación/anti-prompt-injection (`ADR-0009`) | 155 en verde |
| Integración | Clientes de la API de GitHub y OAuth device flow contra servidor local simulado | 8 en verde |
| Seguridad | Ausencia de secretos en registros y mensajes | Parcial: cubierta en payloads y errores de las pruebas existentes |
| Compatibilidad | Ejecución en Windows y Ubuntu | Verificada en Windows local y en GitHub Actions (`ubuntu-latest` + `windows-latest`) |
| Runtime | Arranque y aislamiento del CPython embebido en Windows y Ubuntu | Pendiente |
| Conformidad | Suite independiente del lenguaje (caja negra sobre `gtm/v1`) | 4 en verde |

## 3. Entorno registrado

| Elemento | Valor |
|---|---|
| Fecha de la última comprobación | 2026-12-03 |
| Sistema operativo | Windows |
| Python | 3.12.10 (intérprete del sistema, solo para desarrollo) |
| Git | 2.56.0.windows.4 |
| Dependencias | PyJWT y `cryptography` (ya presentes en el entorno; decisión ADR-0004) |
| Runtime del proyecto | Sin runtime embebido todavía (ADR-0002) |
| Ubuntu | Pendiente de verificación |

## 4. Comando establecido

El desarrollo usa el layout `src/` sin instalar el paquete. Hay que fijar `PYTHONPATH` antes del descubrimiento:

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

El comando de diagnóstico del esqueleto es:

```powershell
$env:PYTHONPATH = "src"
python -m github_token_manager platform
```

Nota: la instalación editable (`python -m pip install -e .`) falló en este entorno por permisos del build tracker de pip. El sustituto mientras tanto es `PYTHONPATH=src`. Si la instalación editable se corrige en un terminal normal, se recuperará el comando sin `PYTHONPATH`.

## 5. Ejecuciones registradas

| Fecha | Entorno | Comando | Resultado |
|---|---|---|---|
| 2026-12-02 | Windows, Python 3.12.10 | `python -m unittest discover -s tests -v` | 0 pruebas; salida `NO TESTS RAN`; código 5 |
| 2026-12-03 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; python -m unittest discover -s tests -v` | 7 pruebas OK; código 0 (esqueleto F0) |
| 2026-12-03 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; python -m github_token_manager platform` | JSON `gtm/v1` con sistema, rutas y versión; código 0 |
| 2026-12-03 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; python -m unittest discover -s tests -v` | 28 pruebas OK; código 0 (F1: firma JWT, API, configuración) |
| 2026-12-03 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; python -m github_token_manager app verify` (sin configuración) | Error `CONFIG_ERROR` en JSON; código 1 |
| 2026-12-03 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; python -m unittest discover -s tests` | 43 pruebas OK; código 0 (se añaden doctor, whoami, init) |
| 2026-12-03 | Windows, Python 3.12.10 | `.\gtm.ps1 platform` | JSON `gtm/v1` con sistema, rutas y versión; código 0 |
| 2026-12-03 | Windows, Python 3.12.10 | `.\gtm.ps1 doctor` (sin config) | Diagnóstico: fallo en configuración, con `next_step`; código 1 |
| 2026-12-03 | Windows, Python 3.12.10 | `.\gtm.ps1 doctor --config <config> --network` (clave de prueba) | Config ✓, clave ✓, firma ✓; GitHub real responde, se reporta el resultado |
| 2026-12-04 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests -v` | 50 pruebas OK (42 unitarias, 8 integración); código 0 |
| 2026-12-04 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests -v` | 63 pruebas OK (55 unitarias, 8 integración); código 0 |
| 2026-12-04 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests -v` | 66 pruebas OK (58 unitarias, 8 integración); código 0 |
| 2026-12-04 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests -v` | 68 pruebas OK (60 unitarias, 8 integración); código 0 |
| 2026-12-04 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests -v` | 70 pruebas OK (62 unitarias, 8 integración); código 0 |
| 2026-12-04 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests -v` | 75 pruebas OK (63 unitarias, 8 integración, 4 conformidad); código 0 |
| 2026-12-04 | GitHub Actions (`ubuntu-latest` + `windows-latest`), Python 3.12 | `.github/workflows/ci.yml` (`564926b`) | `completed` / `success` en ambas plataformas |
| 2026-12-04 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests -v` | 76 pruebas OK (64 unitarias, 8 integración, 4 conformidad); código 0 |
| 2026-12-04 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests -v` | 77 pruebas OK (65 unitarias, 8 integración, 4 conformidad); código 0 |
| 2026-12-04 | Windows, Python 3.12.10 (GitHub real) | `.\lanzador.cmd doctor --network` + `app installations` + `app token --installation-id 188899581 --repo GitHub-Token-Manager --perm contents=write --save-session` | App verificada (`ydalgo-github-token-manager`), instalación `188899581` detectada y token F2 emitido con caducidad 1 h |
| 2026-12-04 | Windows, GitHub real (aislamiento F2) | `.\lanzador.cmd exec -- gh api /installation/repositories` + `git push --dry-run https://github.com/Ydalgo/Norma.git HEAD:refs/heads/__gtm_security_probe__` | GitHub limita el token a 1 repo (`Ydalgo/GitHub-Token-Manager`) y rechaza `Ydalgo/Norma.git` con HTTP `403` (`Permission denied`) |
| 2026-12-04 | Windows, GitHub real (autorizado + revocación) | `.\lanzador.cmd exec -- git push --dry-run origin main` + `.\lanzador.cmd app revoke` | `Everything up-to-date` (código 0) y revocación remota confirmada (`revoked: true`) |
| 2026-12-04 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests -v` | 87 pruebas OK (75 unitarias, 8 integración, 4 conformidad); código 0 |
| 2026-12-04 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests -v` | 93 pruebas OK (81 unitarias, 8 integración, 4 conformidad); código 0 (`ADR-0007` + mejoras 1–6) |
| 2026-12-04 | Linux (Docker `python:3.12-slim` + `git`) | `PYTHONPATH=src python -m unittest discover -s tests -v` | 93 pruebas ejecutadas en 8.876s: 92 OK, 1 skipped (validación DPAPI exclusiva de Windows) |
| 2026-12-04 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests -v` | 96 pruebas OK (84 unitarias, 8 integración, 4 conformidad) tras `ADR-0008` y auditoría de seguridad |
| 2026-12-04 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests -v` | 101 pruebas OK (89 unitarias, 8 integración, 4 conformidad) tras `ADR-0009` |
| 2026-12-04 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests -v` | 102 pruebas OK (90 unitarias, 8 integración, 4 conformidad) tras rutas personalizables y `--seal-existing` |
| 2026-12-04 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests -v` | 103 pruebas OK (91 unitarias, 8 integración, 4 conformidad) tras allowlist `git`/`gh`, bloqueo ramas protegidas y `audit.jsonl` |
| 2026-12-04 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests -v` | 104 pruebas OK (92 unitarias, 8 integración, 4 conformidad) tras `ADR-0010` (Nextcloud WebDAV, Cloudflare R2 / S3 SigV4 y credenciales cifradas) |
| 2026-12-04 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests -v` | 105 pruebas OK (93 unitarias, 8 integración, 4 conformidad) tras motores Nivel 2 (jornada) y Nivel 3 (`gtm-broker`) |
| 2026-12-04 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests -v` | 106 pruebas OK (94 unitarias, 8 integración, 4 conformidad) tras normalizar `--repo owner/name` en `app token` |
| 2026-12-04 | GitHub Actions (`ubuntu-latest` + `windows-latest`), Python 3.12 | `.github/workflows/ci.yml` (`8ce25dc`, run `47354985117`) | `completed` / `success` (`ubuntu-latest` 15s + `windows-latest` 38s) |
| 2026-12-04 | Windows, Python 3.12.10 embebido (`runtime/python/`) | `preparar_runtime.py` + `empaquetar.py` + `lanzador.cmd tools status` desde ZIP extraído | Verificado SHA-256 (`4acbed6d...`) y arranque autónomo con `runtime/python/python.exe` |
| 2026-12-19 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests -v` | 121 pruebas OK (109 unitarias, 8 integración, 4 conformidad); incluye `tests/unit/test_inicio.py` |
| 2026-12-25 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:HTTP_PROXY=""; $env:HTTPS_PROXY=""; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests` | 130 pruebas totales (118 unitarias, 8 integración, 4 conformidad): 129 OK en la corrida completa y `test_inicio` 5/5 OK tras corregir drenaje del cuerpo antes de responder 403 CSRF |
| 2026-12-25 | Windows, Python 3.12.10 | `$env:PYTHONPATH="src"; $env:HTTP_PROXY=""; $env:HTTPS_PROXY=""; $env:NO_PROXY="127.0.0.1,localhost"; python -m unittest discover -s tests` | 139 pruebas OK en 35.093s (127 unitarias, 8 integración, 4 conformidad); incluye `tests/unit/test_ecosistema_v1.py` (`gtm` `0.3.0`) |

Interpretación: F0 y F1 (más diagnóstico) están en verde con datos simulados o claves de prueba. `doctor --network` contacta con la API real de GitHub; con la clave de prueba obtiene un 404 esperado porque no corresponde a ninguna app real, pero confirma que la conexión funciona.

## 6. Reglas

- Toda prueba debe poder ejecutarse sin credenciales reales.
- Las pruebas que interactúen con GitHub utilizarán mocks o credenciales ficticias.
- Los resultados se registrarán con fecha, entorno, comando y salida real.
- No se declarará superada una prueba que no se haya ejecutado.
- La regla de dependencia entre capas se comprueba con `tests/unit/test_architecture.py`.

## 7. Pendiente

- Pruebas de seguridad sistemáticas: secretos ausentes en registros y salidas.
- Verificar la ejecución en Ubuntu real (fuera de GitHub Actions, con flujo interactivo completo).
- Verificar el arranque del runtime embebido en Windows y de la compilación portátil en Ubuntu.
- Recuperar el comando sin `PYTHONPATH` si se corrige la instalación editable.
