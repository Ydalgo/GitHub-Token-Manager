# Batterias - Verificacion

## Proposito
Catalogo operativo de baterias de verificacion del proyecto. La definicion del sistema esta en [SIVP.md](../SIVP.md) y el detalle de pruebas en [docs/PRUEBAS/estrategia_pruebas.md](../docs/PRUEBAS/estrategia_pruebas.md).

## Contenido

| Codigo | Nombre | En GTM | Bloqueante |
|---|---|---|---|
| RAPIDA | Comprobaciones rapidas | `norma auditar documentacion` (ligera) | Si |
| CODIGO | Calidad de codigo | Suite completa: `PYTHONPATH=src python -m unittest discover -s tests` (167 pruebas: 155 unitarias, 8 integracion, 4 conformidad) en `ci.yml` (Ubuntu + Windows, Python `3.10`/`3.12`) | Si |
| DOCUMENTACION | Integridad documental | `norma auditar documentacion --repo .` en `verificar.yml` | Si |
| DEPENDENCIAS | Vulnerabilidades de dependencias | `pip-audit --desc` sobre `PyJWT` y `cryptography` en `ci.yml` (`seguridad-dependencias`) | Si |
| SEGURIDAD | Seguridad | Escaneo de patrones de secreto reales en `verificar.yml` (excluidos los fixtures falsos de `tests/`); auditoria de seguridad de NORMA en modo asesor; controles de [docs/PRUEBAS/auditoria_seguridad.md](../docs/PRUEBAS/auditoria_seguridad.md) dentro de la suite | Escaneo: si. Auditoria NORMA: asesora |
| CUMPLIMIENTO | Cumplimiento normativo | Verificacion DCO en cada pull request (`scripts/verificar_dco.py`) | Si |
| CAMBIOS | Verificacion de cambios | [PROCEDIMIENTOS/verificar-cambios.md](../PROCEDIMIENTOS/verificar-cambios.md) | Si |
| RECUPERACION | Copias y restauracion | Pruebas de respaldo local `short`/`long` y restauracion (ADR-0007) dentro de la suite | Si |
| DATOS | Integridad de datos | Pruebas de `SessionStore`, perfiles y persistencia dentro de la suite | Si |
| COMPLETAS | Verificacion completa | CODIGO + DOCUMENTACION + DEPENDENCIAS + SEGURIDAD + CUMPLIMIENTO | Si |

## Notas

- La auditoria de seguridad de NORMA es **asesora** en este proyecto: marca como «secreto» los identificadores `token`/`secret`/`password` (p. ej. `token: str`), falsos positivos omnipresentes en un gestor de tokens. Su refinado corresponde a NORMA; mientras tanto, el paso bloqueante es el escaneo de patrones de secreto reales y las pruebas de seguridad de la suite.
- Las baterias RENDIMIENTO (mas alla de `herramientas/benchmark_tokens.py`) y DESPLIEGUE (mas alla del CI multiplataforma y lanzadores) siguen registradas en el roadmap; no se dan por superadas hasta ejecutarse con evidencia.

## Documentos relacionados
- [SIVP.md](../SIVP.md)
- [UNIVERSALES/pruebas.md](../UNIVERSALES/pruebas.md)
- [PROCEDIMIENTOS/verificar-cambios.md](../PROCEDIMIENTOS/verificar-cambios.md)
- [docs/PRUEBAS/estrategia_pruebas.md](../docs/PRUEBAS/estrategia_pruebas.md)
