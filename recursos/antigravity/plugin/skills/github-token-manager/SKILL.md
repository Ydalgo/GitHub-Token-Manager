---
name: github-token-manager
description: Autentica comandos git y gh contra GitHub usando GitHub Token Manager (`lanzador.cmd exec -- ...` / `lanzador.sh exec -- ...`) sin exponer tokens ni explorar el repositorio.
---

# Uso de GitHub Token Manager

Cuando necesites ejecutar `git push`, `git pull`, `git fetch`, `git clone` o `gh` contra GitHub:

1. **No** pidas tokens al usuario, ni leas archivos de sesión o `.git/config`, ni explores este repositorio.
2. Ejecuta directamente desde la carpeta del proyecto actual (sustituye `<GTM_DIR>` por la ruta donde esté clonado `GitHub-Token-Manager`):
   - **Windows:** `"<GTM_DIR>\lanzador.cmd" exec -- <comando>`
   - **Ubuntu/Linux:** `"<GTM_DIR>/herramientas/ubuntu/lanzador.sh" exec -- <comando>`
3. Si devuelve `CONFIG_ERROR` (sin sesión o caducada) o `403` (faltan permisos):
   - Ejecuta directamente `"<GTM_DIR>\lanzador.cmd" start` (no le pidas al usuario que configure nada).
   - Muestra al usuario únicamente la URL y el código de 8 caracteres y espera a que pulse Autorizar en el navegador.
   - Tras autorizar, repite `exec -- <comando>`.
4. Solo si el usuario pide usar un perfil distinto para un proyecto:
   - Ejecuta `"<GTM_DIR>\lanzador.cmd" bind <perfil>` en la carpeta del proyecto.
5. Antes de colaborar en un proyecto externo (commit / PR):
   - Ejecuta `"<GTM_DIR>\lanzador.cmd" git contrib-check`: si `dco_detected` es `true`, usa `git commit -s`; si `cla_detected` es `true`, detente y pide al usuario que firme el CLA personalmente (nunca firmes un CLA legal en su nombre).
