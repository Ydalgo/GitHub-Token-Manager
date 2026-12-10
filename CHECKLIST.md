# CHECKLIST — Reglas de cumplimiento

## 1. Propósito

Lista de verificación aplicable al proyecto antes de commit o de abrir un pull request. El procedimiento detallado está en [PROCEDIMIENTOS/verificar-cambios.md](PROCEDIMIENTOS/verificar-cambios.md).

## 2. Reglas

- La estructura respeta las zonas del estándar: `UNIVERSALES/`, `TECNOLOGIAS/`, `PROCEDIMIENTOS/`, `VERIFICACION/` y `docs/`.
- Los nombres bajo `docs/` son ASCII puro (`snake_case`, sin tildes ni espacios).
- Los enlaces relativos entre documentos existen (comprueba `norma auditar documentacion`).
- La suite de pruebas está en verde: 106 pruebas con `PYTHONPATH=src python -m unittest discover -s tests`.
- Los workflows `ci.yml` (pruebas multiplataforma) y `verificar.yml` (auditorías NORMA) quedan en verde.
- `CHANGELOG.md` y la documentación afectada están actualizados.
- Sin secretos en el repositorio: el escaneo de secretos bloquea el CI; los fixtures de `tests/` son material falso de prueba y quedan excluidos del escaneo.
- La licencia está declarada (`LICENSING.md`, licencia dual) y los avisos de atribución están presentes.
- Los commits de contribuciones llevan firma DCO (`git commit -s`).
- La regla de dependencia entre capas se respeta (ADR-0003) y la comprueba la suite.
- Token, JWT y claves PEM nunca aparecen en salidas, registros ni excepciones.
- Criptografía postcuántica declarada con plan de migración vigente en [UNIVERSALES/criptografia.md](UNIVERSALES/criptografia.md).

## 3. Verificación

- Ejecutar la suite de pruebas completa.
- `norma --modo vibecoding auditar documentacion --repo .` sin fallidos.
- `norma --modo vibecoding auditar seguridad --repo .` revisado (paso asesor en CI: el auditor marca identificadores `token`/`secret` propios de este gestor; sus hallazgos reales deben atenderse).
- Revisar los enlaces relativos rotos.

## 4. Documentos relacionados

- [AGENTS.md](AGENTS.md): mandato y rutas lógicas.
- [GLOSARIO.md](GLOSARIO.md): vocabulario del proyecto.
- [SIVP.md](SIVP.md): sistema integral de verificación y pruebas.
- [docs/PLANTILLAS/FICHA_ROADMAP.md](docs/PLANTILLAS/FICHA_ROADMAP.md): plantilla de ficha de fase.
