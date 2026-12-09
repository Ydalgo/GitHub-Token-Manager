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
   - Si hay GitHub App configurada (`"<GTM_DIR>\lanzador.cmd" app installations`), usa preferentemente **F2** (`"<GTM_DIR>\lanzador.cmd" app token --installation-id <ID> --repo <REPO> --perm contents=write --save-session`, acotado 1 hora a un solo repo).
   - Si no hay GitHub App configurada, ejecuta directamente `"<GTM_DIR>\lanzador.cmd" start` (no le pidas al usuario que configure nada) y muéstrale únicamente la URL y el código de 8 caracteres para autorizar en el navegador.
   - Tras obtener la sesión, repite `exec -- <comando>`.
4. Solo si el usuario pide usar un perfil distinto para un proyecto:
   - Ejecuta `"<GTM_DIR>\lanzador.cmd" bind <perfil>` en la carpeta del proyecto.
5. Antes de colaborar en un proyecto externo (commit / PR):
   - Ejecuta `"<GTM_DIR>\lanzador.cmd" git contrib-check`: si `dco_detected` es `true`, usa `git commit -s`; si `cla_detected` es `true`, detente y pide al usuario que firme el CLA personalmente (nunca firmes un CLA legal en su nombre).
6. Respaldo automático y recuperación ante errores (`gtm backup`):
   - Antes de comandos destructivos en `exec -- ...`, `gtm` guarda instantáneas locales *append-only* (`short` y `long`).
   - Si borras o sustituyes código por error, consulta `backup status`, `backup stats` o `backup list`, compara con `backup diff --snapshot <ID> --path <RUTA>` y recupera el fichero de forma autónoma con `backup restore --snapshot <ID> --path <RUTA>` (o `--target <DIR>` / `--push-to <REMOTO>` si es un repo completo).
7. Revocación reforzada tras terminar tarea:
   - Al concluir una tarea sensible con token F2 (o si el usuario prefiere minimizar ventana), ejecuta `"<GTM_DIR>\lanzador.cmd" app revoke` (o usa `exec --revoke-after -- <comando>`).
8. Entornos con sandbox (Windows/Linux):
   - `gtm` guarda configuración y sesión en `%LOCALAPPDATA%\github-token-manager` en Windows (`$XDG_DATA_HOME/github-token-manager` en Linux), nunca en `AppData\Roaming`.
   - Los comandos con acceso a red o escritura de sesión (`start`, `login`, `app installations`, `app token --save-session`, `app revoke`, `exec -- git push/pull/fetch/clone`, `exec -- gh ...`) deben ejecutarse fuera del sandbox si el entorno restringe red o `%LOCALAPPDATA%`.
