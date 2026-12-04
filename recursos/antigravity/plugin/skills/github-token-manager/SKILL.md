---
name: github-token-manager
description: Autentica comandos git y gh contra GitHub usando GitHub Token Manager (`lanzador.cmd exec -- ...` / `lanzador.sh exec -- ...`) sin exponer tokens ni explorar el repositorio.
---

# Uso de GitHub Token Manager

Cuando necesites ejecutar `git push`, `git pull`, `git fetch`, `git clone` o `gh` contra GitHub:

1. **No** leas archivos de sesión, `.git/config` ni variables de entorno buscando tokens.
2. Ejecuta directamente el lanzador desde cualquier carpeta de proyecto (sustituye `<GTM_DIR>` por la ruta donde esté clonado `GitHub-Token-Manager`):
   - **Windows:** `"<GTM_DIR>\lanzador.cmd" exec -- <comando>`
   - **Ubuntu/Linux:** `"<GTM_DIR>/herramientas/ubuntu/lanzador.sh" exec -- <comando>`
3. Si devuelve `CONFIG_ERROR` (sin sesión) o `403` (faltan permisos):
   - Ejecuta `"<GTM_DIR>\lanzador.cmd" start` (o con `--profile <nombre>` si usas perfiles).
   - Muestra al usuario la URL y el código de dispositivo impresos y espera a que autorice en el navegador.
4. Para **tokens temporales de GitHub App (1 hora, mínimo privilegio)** antes de `exec`:
   - `"<GTM_DIR>\lanzador.cmd" app token --installation-id <ID> --repo <REPO> --perm contents=write --save-session`
   - Al terminar, opcionalmente `"<GTM_DIR>\lanzador.cmd" app revoke`.
