# Equidad y accesibilidad - Normas universales

## Proposito
Garantizar que GitHub Token Manager sea utilizable, comprensible y justo para cualquier persona en cualquier ordenador, independientemente de su sistema operativo, experiencia tecnica, editor de codigo o entorno de red.

## Contenido
- Idioma claro y accesible: toda la documentacion, mensajes de CLI, consola `inicio` y guia web local se redactan en espanol sencillo, explicando cada paso sin asumir conocimientos previos de Git o GitHub Apps.
- Portabilidad multiplataforma: soporte para Windows y Ubuntu (POSIX) sin exigir instalaciones de sistema previas mediante `runtime/python/` y `binarios/` portables verificados por SHA-256.
- Independencia de proveedor y editor: integracion abierta con multiples agentes y editores (Antigravity, Claude, Codex, Cursor, OpenCode) sin bloquear al usuario en una herramienta propietaria.
- Control humano y transparencia: rutas de configuracion personalizables (carpeta de sistema o portable) y mensajes de error claros sin exponer datos internos ni secretos.
- Licencia libre dual: EUPL-1.2 o AGPL-3.0-or-later ([LICENSING.md](../LICENSING.md)), permitiendo uso, auditoria y mejora equitativa.

## Reglas
- La guia web local (`recursos/web/inicio.html` y `recursos/web/gtm.css`) debe mantener contraste legible, etiquetas `aria-label` en campos interactivos y funcionar sin depender de CDN ni recursos externos.
- Los flujos de instalacion automatica no deben asumir permisos de administrador en el equipo de la persona usuaria (`/CURRENTUSER` en Windows, rutas de usuario en POSIX).
- Ninguna decision automatizada debe ocultar opciones de configuracion alternativa (por ejemplo, conectar una GitHub App existente o importar una clave cifrada `.gtmpem`).
- Los errores y ayudas deben indicar siempre el siguiente paso accionable (`next_step`) en lenguaje claro.

## Verificacion
- Pruebas unitarias de `tests/unit/test_inicio.py` y `tests/unit/test_dependencias.py` verifican la guia web, los assets locales sin CDN externo y la consistencia del registro canonico de runtime.
- Ejecucion de CI en Windows y Ubuntu (`ubuntu-latest` y `windows-latest`) en `.github/workflows/ci.yml`.

## Documentos relacionados
- [UNIVERSALES/codigo.md](codigo.md)
- [UNIVERSALES/licencias.md](licencias.md)
- [UNIVERSALES/repositorio.md](repositorio.md)
- [LICENSING.md](../LICENSING.md)
- [docs/PRUEBAS/estrategia_pruebas.md](../docs/PRUEBAS/estrategia_pruebas.md)
