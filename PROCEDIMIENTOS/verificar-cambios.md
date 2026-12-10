# Verificar cambios - Procedimiento

## Proposito
Procedimiento para verificar los cambios antes de finalizarlos, conforme al SIVP del proyecto ([SIVP.md](../SIVP.md)).

## Pasos
1. **Identificar el cambio.** Que problema resuelve y que ficheros toca (codigo, documentacion, workflow, config).
2. **Analisis de impacto.** Capas afectadas (`domain`/`application`/`infrastructure`/`presentation`), contratos `gtm/v1`, seguridad de credenciales y documentacion enlazada.
3. **Seleccion de pruebas.** Suite afectada de las [baterias](../VERIFICACION/baterias.md), mas las auditorias NORMA que apliquen.
4. **Ejecucion.** Comandos del proyecto:
   - Suite: `$env:PYTHONPATH = "src"; python -m unittest discover -s tests -v`
   - Documentacion: `norma --modo vibecoding auditar documentacion --repo .`
   - Seguridad (asesora): `norma --modo vibecoding auditar seguridad --repo .` — atender los hallazgos reales; los falsos positivos sobre identificadores se justifican por escrito si aparecen.
5. **Verificacion de resultados.** Sin fallos nuevos respecto a la linea base; registrar la ejecucion en la estrategia de pruebas cuando corresponda.
6. **Generacion de evidencias.** Salida de la suite y de las auditorias; resultado del CI (`ci.yml` y `verificar.yml`) en el pull request.
7. **Documentacion y cierre.** Actualizar `CHANGELOG.md` ([CHECKLIST.md](../CHECKLIST.md)) y los documentos afectados; commits con firma DCO (`git commit -s`).

## Reglas
- No se declara la verificacion sin evidencia ejecutada.
- Un cambio sin pruebas aplicables exige justificacion escrita en el propio PR.
- No se incluyen secretos, credenciales ni datos personales en commits, PRs ni evidencias.

## Documentos relacionados
- [SIVP.md](../SIVP.md)
- [VERIFICACION/baterias.md](../VERIFICACION/baterias.md)
- [CHECKLIST.md](../CHECKLIST.md)
