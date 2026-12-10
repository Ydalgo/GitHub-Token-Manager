# Repositorio - Normas universales

## Proposito
Estructura y formatos de git y GitHub de este proyecto: ramas, pull requests con firma DCO y operaciones autenticadas sin exponer credenciales.

## Contenido
- Ficheros base en la raiz y estructura de `.github/` (ya aplicada por `norma estructura`).
- Modelo de ramas y pull requests con firma DCO.
- Workflows: `ci.yml` (suite multiplataforma) y `verificar.yml` (auditorias NORMA).
- Formatos de texto: UTF-8 y LF (CRLF en scripts Windows).

## Reglas
- La rama principal es `main`; los cambios entran por pull request con el CI en verde.
- Todo commit de contribucion lleva `Signed-off-by` (DCO); antes de contribuir se comprueba con `gtm git contrib-check` si el repositorio exige DCO o CLA, y un CLA solo lo firma la persona fisica, nunca un agente.
- En proyectos colaborativos cada persona usa sus propias credenciales de GitHub (ver [seguridad.md](seguridad.md#proyectos-colaborativos)).
- Toda operacion `git`/`gh` contra GitHub se ejecuta con GTM (`"lanzador.cmd" exec -- git ...`), que inyecta credenciales temporales sin exponerlas; nunca se leen tokens manualmente ni se toca `.git/config`.
- Para publicar en GitHub se acuña un token de GitHub App acotado al repositorio (con `workflows=write` si el cambio toca `.github/workflows/`), nunca el OAuth de cuenta.
- Ficheros base en la raiz: `README.md`, `CHANGELOG.md`, `LICENSE` y textos de licencia, `LICENSING.md`, `NOTICE`, `CONTRIBUTING.md`, `DCO`, `AGENTS.md`, `.gitignore`, `.gitattributes`, `.editorconfig`.
- `.github/` contiene `workflows/ci.yml`, `workflows/verificar.yml` y `PULL_REQUEST_TEMPLATE.md`.
- El pipeline verifica la firma DCO en pull requests, la auditoria documental y el escaneo de secretos; la auditoria de seguridad es asesora (ver [SIVP.md](../SIVP.md)).
- Commits en imperativo, un proposito por commit y referencia al ADR o a la incidencia cuando exista.
- Formatos: UTF-8 y fin de linea LF, salvo `.ps1`, `.cmd` y `.bat` en CRLF (ver `.gitattributes` y `.editorconfig`).

## Personalizacion
- `.norma/config.json` admite `estructura: {nivel}` y claves propias del proyecto.
- Aplicar la estructura base: `norma estructura aplicar --repo .`.
- Las zonas y nombres pueden ampliarse por proyecto sin romper los minimos.

## Documentos relacionados
- [UNIVERSALES/licencias.md](licencias.md)
- [UNIVERSALES/criptografia.md](criptografia.md)
- [CHECKLIST.md](../CHECKLIST.md)
