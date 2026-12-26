---
name: github-token-manager
description: Autentica comandos git y gh contra GitHub usando GitHub Token Manager (`gtm exec -- ...` / `& "<GTM_DIR>\lanzador.cmd" exec -- ...` / `lanzador.sh exec -- ...`) sin exponer tokens ni explorar el repositorio.
---

# Uso de GitHub Token Manager

Cuando necesites ejecutar `git push`, `git pull`, `git fetch`, `git clone` o `gh` contra GitHub:

1. **No** pidas tokens al usuario, ni leas archivos de sesión o `.git/config`, ni explores este repositorio.
2. Ejecuta directamente desde la carpeta del proyecto actual (si `gtm` está en el `PATH`, úsalo directamente; si no, sustituye `<GTM_DIR>` por la ruta donde esté clonado `GitHub-Token-Manager`):
   - **Con `gtm` en PATH (Windows/Linux):** `gtm exec -- <comando>` (o `gtm ship` para validar que no hay `.db`/`.log`/`.env` sin ignorar y hacer `git push` en un solo paso).
   - **Windows PowerShell (`pwsh`) con ruta absoluta:** `& "<GTM_DIR>\lanzador.cmd" exec -- <comando>`
   - **Windows CMD con ruta absoluta:** `"<GTM_DIR>\lanzador.cmd" exec -- <comando>`
   - **Ubuntu/Linux:** `"<GTM_DIR>/herramientas/ubuntu/lanzador.sh" exec -- <comando>`
   - Si hay GitHub App configurada y no hay sesión activa, `exec` deduce automáticamente el repositorio desde `origin`, busca la instalación coincidente, infiere el permiso mínimo (`contents=read` para `pull`/`fetch`/`clone`, `contents=write` para `push`, `contents=write,workflows=write` si algún commit pendiente en `@{u}..HEAD` toca `.github/workflows/`, `contents=write,pull_requests=write` para `gh pr create`), genera un token efímero en memoria y lo revoca automáticamente al terminar.
3. Si devuelve `CONFIG_ERROR` (sin GitHub App ni sesión) o `403` (faltan permisos):
   - Si hay GitHub App configurada, usa `gtm exec --auto-app --write -- <comando>` (o `--pr` / `--read`), o bien `gtm app token --write --save-session` (deduce `--repo` e `--installation-id` del repo actual).
   - Si no hay GitHub App configurada, ejecuta directamente `gtm start` (o `& "<GTM_DIR>\lanzador.cmd" start`) sin pedir al usuario que configure nada y muéstrale únicamente la URL y el código de 8 caracteres para autorizar en el navegador.
   - Tras obtener la sesión, repite `exec -- <comando>`.
4. Solo si el usuario pide usar un perfil distinto para un proyecto:
   - Ejecuta `gtm bind <perfil>` en la carpeta del proyecto.
5. Antes de colaborar en un proyecto externo (commit / PR):
   - Ejecuta `gtm git contrib-check`: si `dco_detected` es `true`, usa `git commit -s`; si `cla_detected` es `true`, detente y pide al usuario que firme el CLA personalmente (nunca firmes un CLA legal en su nombre).
6. Respaldo automático y recuperación ante errores (`gtm backup`):
   - Antes de comandos destructivos en `exec -- ...`, `gtm` guarda instantáneas locales *append-only* (`short` y `long`).
   - Si borras o sustituyes código por error, consulta `backup status`, `backup stats` o `backup list`, compara con `backup diff --snapshot <ID> --path <RUTA>` y recupera el fichero de forma autónoma con `backup restore --snapshot <ID> --path <RUTA>` (o `--target <DIR>` / `--push-to <REMOTO>` si es un repo completo).
7. Revocación reforzada tras terminar tarea:
   - Al concluir una tarea sensible con token F2 guardado en sesión, ejecuta `gtm app revoke` (o usa `exec --revoke-after -- <comando>`).
8. Nota para entornos sandbox en Windows:
   - En Windows, `git add` / `git commit` pueden fallar dentro del sandbox con `Permission denied` al crear `.git/index.lock`, y `gtm exec` / `lanzador.cmd` requieren acceso de red a GitHub y acceso a su carpeta/credenciales fuera del workspace; ejecútalos fuera del sandbox cuando aplique para evitar reintentos.
