# Pruebas - Normas universales

## Proposito
Establecer las obligaciones de verificacion mediante pruebas de este proyecto.

## Contenido
- Suite propia de 106 pruebas: 94 unitarias, 8 de integracion y 4 de conformidad sobre `gtm/v1`, con el detalle en [docs/PRUEBAS/estrategia_pruebas.md](../docs/PRUEBAS/estrategia_pruebas.md).
- Comando establecido: `PYTHONPATH=src python -m unittest discover -s tests -v` (layout `src/` sin instalar).
- CI multiplataforma (`.github/workflows/ci.yml`: Ubuntu y Windows) y auditorias NORMA (`.github/workflows/verificar.yml`).
- Baterias predefinidas en [VERIFICACION/baterias.md](../VERIFICACION/baterias.md).

## Reglas
- Toda modificacion genera pruebas aplicables o una justificacion escrita de por que no procede.
- Las verificaciones no se declaran sin evidencia: ejecuciones reales registradas en la estrategia de pruebas y en el CI.
- Las pruebas no usan credenciales reales: servidor local simulado, fixtures falsos y entorno aislado.
- Si cambia el sistema de pruebas, se actualizan este documento, [SIVP.md](../SIVP.md) y la estrategia de pruebas.

## Documentos relacionados
- [SIVP.md](../SIVP.md)
- [VERIFICACION/baterias.md](../VERIFICACION/baterias.md)
- [docs/PRUEBAS/estrategia_pruebas.md](../docs/PRUEBAS/estrategia_pruebas.md)
- [docs/PRUEBAS/auditoria_seguridad.md](../docs/PRUEBAS/auditoria_seguridad.md)
