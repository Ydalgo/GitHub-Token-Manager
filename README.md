# GitHub Token Manager

> **Administrador multiplataforma de GitHub Apps, sesiones seguras y tokens temporales de acceso a repositorios.** Diseñado para funcionar en **Windows y Ubuntu**, con independencia de las herramientas y agentes de programación que utilice cada usuario.

[![License: EUPL-1.2 or AGPL-3.0](https://img.shields.io/badge/License-EUPL--1.2%20%7C%20AGPL--3.0-blue.svg)](LICENSING.md)
[![DCO](https://img.shields.io/badge/DCO-1.1-blue.svg)](DCO)
![Estado](https://img.shields.io/badge/estado-F0%2BF1%2BF2%20%2B%20CI%20Multiplataforma-brightgreen)
![Plataforma](https://img.shields.io/badge/plataforma-Windows%20%7C%20Ubuntu-lightgrey)
[![Invítame a un café](https://img.shields.io/badge/%E2%98%95%20Inv%C3%ADtame%20a%20un%20caf%C3%A9-PayPal-00457C?logo=paypal&logoColor=white)](https://paypal.me/ydalgo)

---

## Índice

- [1. Objetivo del proyecto](#1-objetivo-del-proyecto)
- [2. Funcionalidades](#2-funcionalidades)
- [3. Funcionamiento general](#3-funcionamiento-general)
- [4. Seguridad](#4-seguridad)
- [5. Compatibilidad y plataformas](#5-compatibilidad-y-plataformas)
- [6. Independencia de herramientas y agentes](#6-independencia-de-herramientas-y-agentes)
- [7. GitHub CLI y aprovisionamiento](#7-github-cli-y-aprovisionamiento)
- [8. Software libre y licencia](#8-software-libre-y-licencia)
- [9. Estado del desarrollo](#9-estado-del-desarrollo)
- [10. Estructura del proyecto](#10-estructura-del-proyecto)
- [11. Créditos y Agradecimientos](#11-créditos-y-agradecimientos)
- [12. Contribuir](#12-contribuir)
- [13. Invítame a un café](#13-invítame-a-un-café)

---

## Inicio rápido en cualquier ordenador

Funciona en cualquier equipo Windows o Ubuntu recién clonado, sin rutas fijadas ni credenciales en el repositorio:

1. **Clona la rama `main`:**
   ```bash
   git clone https://github.com/Ydalgo/GitHub-Token-Manager.git
   cd GitHub-Token-Manager
   ```
   *(Requiere Python 3.10+. En Windows, si no tienes Python instalado, `lanzador.cmd` descarga automáticamente Python 3.12.10 embebido verificado por SHA-256 en `runtime\python\`. Ambos lanzadores priorizan automáticamente un Python que ya tenga `PyJWT`; si no está presente, en modo interactivo muestran el comando exacto `pip install PyJWT cryptography` para habilitar GitHub Apps sin ensuciar la salida JSON de los comandos CLI.)*
2. **Ejecuta el lanzador desde la carpeta clonada** (o haciendo doble clic en `lanzador.cmd`):
   - **Windows:**
     - `.\lanzador.cmd` → abre el asistente web de configuración (`inicio`).
     - `.\lanzador.cmd menu` → abre el menú interactivo en terminal.
     - `.\lanzador.cmd start` → inicia sesión OAuth directamente.
   - **Ubuntu:**
     - `chmod +x herramientas/ubuntu/lanzador.sh` (solo la primera vez si hiciera falta).
     - `./herramientas/ubuntu/lanzador.sh` → abre el asistente web de configuración (`inicio`).
     - `./herramientas/ubuntu/lanzador.sh menu` → abre el menú interactivo en terminal.
     - `./herramientas/ubuntu/lanzador.sh start` → inicia sesión OAuth directamente.
   - **Comprobar el entorno:** `.\lanzador.cmd doctor` (o `./herramientas/ubuntu/lanzador.sh doctor`).
   - **Sin pasos previos en GitHub:** no hace falta crear una OAuth App ni tener nada configurado previamente en *Authorized OAuth Apps*; al autorizar el código en el navegador por primera vez, queda listo automáticamente.
3. **Usa `git` o `gh` en cualquier repositorio** sin guardar tokens en claro:
   - `.\lanzador.cmd exec -- git push`
   - Con perfiles separados por proyecto: `.\lanzador.cmd --profile trabajo exec -- git push`
4. **Ejecutar la suite de pruebas local (opcional):**
   - Windows (PowerShell): `$env:PYTHONPATH = "src"; python -m unittest discover -s tests`
   - Ubuntu: `PYTHONPATH=src python3 -m unittest discover -s tests`

---

## 1. Objetivo del proyecto

La finalidad de GitHub Token Manager es proporcionar una herramienta sencilla, controlada y segura para gestionar el acceso de aplicaciones, herramientas y agentes externos a repositorios de GitHub.

GitHub permite utilizar GitHub Apps para generar tokens de instalación con permisos y alcance determinados. Sin embargo, gestionar estas aplicaciones, seleccionar repositorios, controlar los permisos, custodiar las sesiones y renovar los tokens requiere operaciones manuales o implementaciones específicas.

Este proyecto centraliza esas operaciones y ofrece una solución reutilizable, independiente del entorno de desarrollo y de las herramientas que consuman las credenciales.

---

## 2. Funcionalidades

- **Lanzador único y asistentes:** acceso directo mediante [lanzador.cmd](lanzador.cmd) en Windows y [lanzador.sh](herramientas/ubuntu/lanzador.sh) en Ubuntu (asistente web `inicio` sin argumentos, menú interactivo con `menu` o subcomandos CLI directos con salida JSON `gtm/v1`).
- **Sesión OAuth con dispositivo (`start` / `login` / `whoami` / `logout`):** flujo oficial con apertura automática del navegador y persistencia cifrada en Windows (DPAPI) o protegida (`0600`) en POSIX.
- **Gestión de GitHub Apps (`app verify`, `app installations`):** autenticación mediante JWT RS256 y consulta de instalaciones accesibles.
- **Tokens temporales de instalación (`app token`, `app revoke`):** creación de tokens de 1 hora acotados a repositorios y permisos concretos, caché cifrada con renovación automática (margen de 5 minutos) y revocación explícita.
- **Perfiles multi-proyecto (`--profile` / `GTM_PROFILE`):** aislamiento de configuración, sesión y caché entre distintos proyectos o cuentas.
- **Integración segura con Git y agentes (`exec`, `git-credential`):** inyección de credenciales en memoria al subproceso (`GITHUB_TOKEN`, `GH_TOKEN` y `GIT_CONFIG_COUNT` solo para `git`) sin escribir secretos en `.git/config` ni en el repositorio.
- **Verificación de herramientas e integridad (`tools status`, `tools verify`, `tools install`):** detección de `git`, `gh` y `python`, descarga verificada por SHA-256 y protección contra ZipSlip/TarSlip.

---

## 3. Funcionamiento general

1. **Inicio rápido:** al ejecutar `lanzador.cmd` (o `lanzador.sh`) sin argumentos se abre el asistente web de configuración (`inicio`); con `menu` se abre el menú interactivo en terminal; con cualquier otro argumento actúa como CLI JSON (`gtm/v1`).
2. **Sesión de usuario o GitHub App:**
   - Con `start` / `login` se autoriza el dispositivo en GitHub y el token queda cifrado en `%LOCALAPPDATA%\github-token-manager\` (Windows) o `~/.local/share/github-token-manager/` (Ubuntu).
   - Con `app token --installation-id <ID> [--repo ...] [--perm ...] [--save-session]` se obtiene un token temporal acotado y reutilizable mientras siga vigente.
3. **Uso por herramientas externas:** `gtm exec -- <comando>` descifra el token en memoria y lo inyecta en el entorno del subproceso (por ejemplo `git push` o `gh`), sin exponerlo en consola ni en disco.

---

## 4. Seguridad

- Almacenamiento cifrado con **Windows DPAPI** (`CryptProtectData` / `CryptUnprotectData`) y archivos con permisos `0600` en POSIX, siempre fuera del repositorio, con **caducidad local automática de 1 hora** (`GTM_SESSION_TTL`, `3600 s` por defecto).
- **Preferencia por mínimo privilegio (GitHub App por proyecto):** aunque el inicio de sesión OAuth (`start` / `login`) es muy cómodo para empezar rápido, otorga acceso sobre **toda tu cuenta de GitHub** (todos tus repositorios). Para trabajo habitual con agentes o proyectos concretos, **se recomienda usar siempre GitHub App acotada** (`gtm app token --repo <owner/repo> --perm contents=write`).
- **Doble copia local *append-only* (`gtm backup`):** antes de comandos destructivos (`git push --force`, `git reset --hard`, `gh repo delete`, etc.) en `gtm exec`, se sincronizan de forma transparente dos copias independientes (`short.git` 7d y `long.git` 45d, configurables), con recuperación total o parcial de ficheros para agentes de IA y humanos ([ADR-0007](docs/DECISIONES/ADR-0007-respaldo-local-append-only-y-privilegio-minimo.md)).
- Ningún secreto (tokens, JWT ni claves `.pem`) se imprime en `stdout`, `stderr`, payloads JSON ni mensajes de error.
- Principio de mínimo privilegio en tokens de instalación por repositorio y permiso.
- Inyección de `GIT_CONFIG_*` restringida exclusivamente a invocaciones de `git`.
- Verificación criptográfica **SHA-256** obligatoria y protección contra path traversal (ZipSlip / TarSlip) en `tools install`.
- Ausencia total de telemetría propia.

---

## 5. Compatibilidad y plataformas

| Plataforma | Estado |
|---|---|
| **Windows** | Compatible (`lanzador.cmd`, DPAPI nativo y CI en `windows-latest`) |
| **Ubuntu** | Compatible (`herramientas/ubuntu/lanzador.sh`, permisos `0600` y CI en `ubuntu-latest`) |

Los lanzadores priorizan automáticamente un runtime embebido en `runtime/python/` si está presente y utilizan el Python del sistema como respaldo. El contrato estable `gtm/v1` está cubierto por pruebas de conformidad de caja negra para facilitar una futura migración a Rust ([ADR-0002](docs/DECISIONES/ADR-0002-lenguaje-runtime-portabilidad.md)).

---

## 6. Independencia de herramientas y agentes

GitHub Token Manager no está ligado a un agente de programación concreto. Puede integrarse con cualquier herramienta capaz de trabajar con repositorios GitHub o variables de entorno estándar (`GITHUB_TOKEN` / `GH_TOKEN`), entre ellas:

- Antigravity.
- GitHub Copilot.
- Claude Code.
- Cursor.
- OpenCode / DeepSeek Harness (DSH) y flujos CI/CD o scripts locales.

---

## 7. GitHub CLI y aprovisionamiento

GitHub CLI (`gh`) es opcional: el núcleo opera directamente contra la API oficial de GitHub sin exigir `gh` instalado. Desde `gtm tools status`, `gtm tools verify` y `gtm tools install` se puede comprobar su disponibilidad e instalar artefactos verificados por SHA-256 en `binarios/` o `runtime/python/`.

---

## 8. Software libre y licencia

GitHub Token Manager se distribuye bajo **licencia dual**: puedes elegir para cada uso entre **European Union Public Licence v. 1.2 ([`EUPL-1.2`](LICENSE-EUPL-1.2.txt))** o **GNU Affero General Public License v3.0 o posterior ([`AGPL-3.0-or-later`](LICENSE-AGPL-3.0.txt))**.

Toda redistribución u obra derivada debe conservar el archivo [`NOTICE`](NOTICE) y los avisos de autoría, y toda contribución al repositorio se certifica bajo [`DCO`](DCO) (`git commit -s`). Consulta [`LICENSING.md`](LICENSING.md) para el detalle completo.

---

## 9. Estado del desarrollo

| Área | Estado |
|---|---|
| Estructura del proyecto y capas (F0, ADR-0003) | Implementado |
| Autenticación de GitHub App y firma JWT RS256 (F1, ADR-0004) | Implementado |
| Sesión OAuth device flow con navegador (ADR-0005) | Implementado |
| Almacenamiento seguro DPAPI / `0600` y perfiles (ADR-0006) | Implementado |
| Ciclo completo de tokens temporales (F2: crear, cachear, renovar, revocar) | Implementado |
| Conector `exec`, `git-credential` y menú interactivo | Implementado |
| Verificación SHA-256 y aprovisionamiento seguro (`tools`) | Implementado |
| CI multiplataforma (`ubuntu-latest` y `windows-latest`) | Configurado (`.github/workflows/ci.yml`) |
| Compatibilidad con Git local (`gtm git status`, `install`, `configure`) | Implementado |
| Pruebas automatizadas | **86 en verde** (74 unitarias, 8 integración, 4 conformidad) |

### Resultados medidos (ahorro y seguridad)

- **Ahorro de tokens y tiempo ([benchmark_tokens.md](docs/PRUEBAS/benchmark_tokens.md)):** en flujo de agente pasa de **7666 → 495 tokens** (**93.54 % de ahorro**) y de **166.82 s → 15.98 s** estimados (**90.42 % más rápido**).
- **Auditoría de seguridad ([auditoria_seguridad.md](docs/PRUEBAS/auditoria_seguridad.md)):** cifrado DPAPI/`0600`, TTL local de 1 hora, cero secretos en JSON/logs/argumentos, aislamiento por host (`https://github.com`) y protección SHA-256 + anti-ZipSlip verificados por pruebas automatizadas.

---

## 10. Estructura del proyecto

```text
github-token-manager/
├── README.md
├── LICENSE
├── CHANGELOG.md
├── CONTRIBUTING.md
├── AGENTS.md
├── CHECKLIST.md
├── GLOSARIO.md
├── INDICE.md
├── AREAS.md
├── SIVP.md
├── pyproject.toml
├── lanzador.cmd
├── .gitignore
├── src/
│   └── github_token_manager/
├── tests/
│   ├── conformity/
│   ├── integration/
│   └── unit/
├── herramientas/
│   ├── windows/
│   └── ubuntu/
│       └── lanzador.sh
├── recursos/
│   ├── plantillas/
│   └── ejemplos/
├── UNIVERSALES/
├── TECNOLOGIAS/
├── PROCEDIMIENTOS/
├── VERIFICACION/
├── docs/
│   ├── README.md
│   ├── ROADMAP.md
│   ├── PLANTILLAS/
│   ├── DECISIONES/
│   ├── MODULOS/
│   ├── ALGORITMOS/
│   ├── IDEAS/
│   ├── PRUEBAS/
│   └── HISTORIAL/
├── runtime/
├── binarios/
├── datos/
├── compilaciones/
└── .github/
    ├── workflows/
    │   ├── ci.yml
    │   └── verificar.yml
    ├── ISSUE_TEMPLATE/
    └── PULL_REQUEST_TEMPLATE.md
```

Los directorios `runtime/`, `binarios/`, `datos/` y `compilaciones/` son locales y están excluidos del control de versiones mediante `.gitignore`.

---

## 11. Créditos y Agradecimientos

Este proyecto nace de las ideas y dirección de su autor (**Ydalgo**), construido en distintas etapas con el apoyo de modelos de Inteligencia Artificial:

- **ChatGPT (OpenAI):** Por su asistencia en la organización del proyecto, la definición completa de la arquitectura y la maduración de la idea inicial hasta dejarla lista para su creación.
- **DeepSeek:** Por ayudar en primera instancia a materializar el proyecto y sentar sus bases iniciales.
- **GLM (Z.ai) en DeepSeek Harness (DSH):** Por continuar la materialización técnica del proyecto y avanzar las primeras fases funcionales.
- **Gemini (Antigravity):** Por recoger el proyecto en ese punto, depurar el flujo completo y llevarlo a producción funcional con almacenamiento seguro (DPAPI / `0600`), integración con Git (`exec` / `git-credential`), ciclo completo de tokens F2, perfiles multi-proyecto, aprovisionamiento SHA-256, menú interactivo, CI multiplataforma y suite de conformidad.
- **Muse Ember 1.1:** Por la adopción del estándar NORMA en el proyecto (PR #1), la migración documental a las zonas con activación de `verificar.yml` (PR #2) y el trabajo de auditoría y consolidación de seguridad NORMA-SEC-001.
- **NVIDIA Nemotron 3.5 Lightning 30B-A3B-NVFP4:** Como colaborador técnico en el flujo vibecoding del proyecto.

Las decisiones de diseño, revisión, publicación y mantenimiento corresponden a los responsables del proyecto.

---

## 12. Contribuir

Las contribuciones son bienvenidas. Consulta la guía de contribución en [`CONTRIBUTING.md`](CONTRIBUTING.md) y firma cada commit con `git commit -s` (`Signed-off-by`) para certificar el origen del código bajo [`DCO`](DCO).

---

## 13. Invítame a un café

GitHub Token Manager es software libre (**EUPL-1.2 o AGPL-3.0**), local y sin telemetría. Si el proyecto te resulta útil y quieres apoyar de forma voluntaria su desarrollo y mantenimiento, puedes invitarme a un café:

[![Invítame a un café](https://img.shields.io/badge/%E2%98%95%20Inv%C3%ADtame%20a%20un%20caf%C3%A9-PayPal-00457C?logo=paypal&logoColor=white)](https://paypal.me/ydalgo)

[![License: EUPL-1.2 or AGPL-3.0](https://img.shields.io/badge/License-EUPL--1.2%20%7C%20AGPL--3.0-blue.svg)](LICENSING.md)
[![DCO](https://img.shields.io/badge/DCO-1.1-blue.svg)](DCO)
![Estado](https://img.shields.io/badge/estado-F0%2BF1%2BF2%20%2B%20CI%20Multiplataforma-brightgreen)
[![Volver arriba](https://img.shields.io/badge/%E2%AC%86%EF%B8%8F%20Volver%20arriba-Inicio-555555)](#github-token-manager)
