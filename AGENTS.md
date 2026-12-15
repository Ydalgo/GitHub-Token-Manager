# AGENTS.md — GitHub Token Manager

## 1. Identificación del proyecto

- **Nombre:** GitHub Token Manager
- **Repositorio:** https://github.com/Ydalgo/GitHub-Token-Manager
- **Descripción:** Administrador multiplataforma de credenciales temporales y acceso a repositorios GitHub.
- **Licencia:** dual EUPL-1.2 o AGPL-3.0-or-later (ver `LICENSING.md`)
- **Plataformas objetivo:** Windows y Ubuntu.
- **Idioma del proyecto:** Español.
- **Estado:** Fase inicial de planificación y diseño.

## 2. Objetivo de estas instrucciones

Este documento establece las normas que deben seguir los agentes de programación y las herramientas automatizadas que participen en el desarrollo de GitHub Token Manager.

Su finalidad es garantizar que todos los cambios respeten:

- La arquitectura del proyecto.
- Las decisiones técnicas aprobadas.
- La seguridad de las credenciales.
- La estructura del repositorio.
- Los estándares de programación.
- La documentación técnica.
- Las pruebas y su trazabilidad.

Estas instrucciones son aplicables a cualquier agente de programación, independientemente de su fabricante o tecnología.

## 3. Idioma y convenciones

Todo el desarrollo y la documentación deberán realizarse en español.

Se aplicarán las siguientes convenciones:

- Directorios en MAYÚSCULAS ASCII cuando así lo establezca el estándar documental.
- Archivos en `snake_case` y caracteres ASCII, salvo convenciones reconocidas por GitHub.
- Sin tildes, espacios ni caracteres especiales en nombres de archivos y directorios.
- Código legible, modular y documentado.
- Nombres descriptivos para variables, funciones, clases y módulos.
- Comentarios orientados a explicar decisiones o comportamientos que no sean evidentes.

Se conservarán nombres internacionales establecidos, como `README.md`, `LICENSE`, `CHANGELOG.md`, `CONTRIBUTING.md` y `AGENTS.md`.

## 4. Estructura del proyecto

La estructura de referencia es:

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
├── .gitignore
├── src/
│   └── github_token_manager/
├── tests/
│   ├── unit/
│   └── integration/
├── herramientas/
│   ├── windows/
│   └── ubuntu/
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
    ├── ISSUE_TEMPLATE/
    └── PULL_REQUEST_TEMPLATE.md
```

Los directorios `runtime/`, `binarios/`, `datos/` y `compilaciones/` son locales y están excluidos del control de versiones mediante `.gitignore`. No deben contener documentación versionable ni secretos.

## 5. Pruebas

El desarrollo usa el layout `src/` sin instalar el paquete. Fija `PYTHONPATH` antes de ejecutar:

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

Estado actual: 116 pruebas registradas (104 unitarias, 8 de integración y 4 de conformidad sobre `gtm/v1`). El detalle y las ejecuciones registradas están en `docs/PRUEBAS/estrategia_pruebas.md`.

Reglas: la presentación no contiene reglas de negocio, y la regla de dependencia entre capas se comprueba con una prueba automática.

Validación de Markdown: al contar encabezados se deben ignorar las líneas dentro de bloques de código (cercas ```), para no tratar un comentario `#` de un script como un H1.

Si cambia el sistema de pruebas, se actualizarán este apartado y la estrategia de pruebas.

## 6. Uso rápido para agentes de IA

Cualquier agente puede operar con GitHub usando este repositorio desde cualquier proyecto sin leer credenciales ni tocar `.git/config`:

- **Comprobar / iniciar sesión:** `.\lanzador.cmd start` (o `herramientas/ubuntu/lanzador.sh start`)
- **Ejecutar `git` o `gh` autenticado:** `.\lanzador.cmd exec -- git push origin main`
- **Token temporal acotado (GitHub App):** `.\lanzador.cmd app token --installation-id <ID> --repo <REPO> --perm contents=write --save-session`
- **Multi-proyecto:** añade `--profile <nombre>` antes del subcomando para aislar configuración y sesión.
- **Skill para Antigravity:** plugin listo en `recursos/antigravity/plugin/` (`skills/github-token-manager/SKILL.md`).
