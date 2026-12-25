# SIVP — Sistema Integral de Verificación y Pruebas

## 1. Propósito

Garantizar que todo elemento del proyecto es verificable: código, arquitectura, configuración, documentación, dependencias y seguridad. Este documento adopta el SIVP del estándar NORMA ([SIVP en NORMA](https://github.com/Ydalgo/Norma/blob/main/SIVP.md)) y lo concreta para GitHub Token Manager. El catálogo operativo de baterías está en [VERIFICACION/baterias.md](VERIFICACION/baterias.md) y la estrategia detallada de pruebas en [docs/PRUEBAS/estrategia_pruebas.md](docs/PRUEBAS/estrategia_pruebas.md).

## 2. Estado actual verificado

- Suite propia: **167 pruebas** (155 unitarias, 8 de integración y 4 de conformidad sobre el contrato `gtm/v1`), en verde en Windows local y en el CI multiplataforma (`ubuntu-latest` y `windows-latest`, Python `3.10` y `3.12`, workflow `ci.yml`).
- Comando: con el layout `src/` sin instalar, fijando `PYTHONPATH=src` y ejecutando `python -m unittest discover -s tests -v`.
- Seguridad: controles verificados por pruebas automáticas (cifrado en reposo, TTL de sesión, cero secretos en salidas, inyección mínima en `exec`, validación de perfiles, integridad SHA-256), registrados en [docs/PRUEBAS/auditoria_seguridad.md](docs/PRUEBAS/auditoria_seguridad.md).
- Auditorías NORMA en el CI (workflow `verificar.yml`): documentación bloqueante; seguridad en modo asesor (véase el apartado 4).
- Escaneo de dependencias en CI (`ci.yml`, job `seguridad-dependencias`): `pip-audit --desc` sobre `PyJWT` y `cryptography`, en verde.
- La regla de dependencia entre capas (ADR-0003) se comprueba con una prueba automática de la suite.

## 3. Familias de prueba aplicadas

| Familia SIVP | Aplicación en GTM |
|---|---|
| TST-02 Unitarias | Dominio, casos de uso, CLI, firma JWT, `SessionStore`, F2, perfiles, respaldo, custodia PEM (155 pruebas) |
| TST-16 API e interoperabilidad | Clientes de la API de GitHub y OAuth device flow contra servidor local simulado (8 pruebas) |
| TST-10 Seguridad | Ausencia de secretos en registros/salidas; escaneo de secretos en el CI |
| TST-13 Compatibilidad | Windows y Ubuntu, Python `3.10` y `3.12`, en local y en GitHub Actions |
| TST-19 Documentación | `norma auditar documentacion`: obligatorios, enlaces, coherencia (14/14 OK) |
| TST-21 Dependencias | Activo en `ci.yml` (`seguridad-dependencias`): `pip-audit --desc` sobre `PyJWT` y `cryptography` |
| TST-18 Recuperación | Respaldo local `short`/`long` y restauración (ADR-0007) con pruebas |

Las familias no aplicadas aún (carga, accesibilidad) quedan registradas como pendientes en el roadmap, no como superadas.

## 4. Evidencias y falsos positivos

- Ninguna verificación se declara superada sin evidencia ejecutada y registrada.
- La auditoría de seguridad de NORMA, en modo asesor en el CI, marca como «secreto» los identificadores `token`/`secret`/`password` (p. ej. anotaciones `token: str`), omnipresentes porque el proyecto es un gestor de tokens. Esos hallazgos son falsos positivos conocidos; el paso bloqueante equivalente es el escaneo de patrones de secreto reales (excluidos los fixtures falsos de `tests/`). El refinado del auditor corresponde a NORMA.
- Sin usos de MD5 ni SHA-1 en `src/github_token_manager/` (excepción histórica retirada en [UNIVERSALES/criptografia.md](UNIVERSALES/criptografia.md)).
- **`sbom.spdx.json` mantenido manualmente:** incluye versión `0.3.1` y las dependencias opcionales `PyJWT` y `cryptography` (ADR-0004, ADR-0008). El aviso del auditor de NORMA se debe a que su generador solo inspecciona `pyproject.toml` (añadiría `setuptools` y eliminaría las opcionales).

## 5. Modalidades de ejecución

- **Cambios:** procedimientos de [PROCEDIMIENTOS/verificar-cambios.md](PROCEDIMIENTOS/verificar-cambios.md) antes de cada commit o PR.
- **Automática por evento:** `ci.yml` y `verificar.yml` en push a `main` y en pull requests.
- **Completa:** suite completa de 167 pruebas más ambas auditorías NORMA antes de publicar una versión.

## 6. Reglas transversales

1. Toda modificación genera pruebas aplicables; los cambios triviales se justifican por escrito.
2. Independencia y reutilización: cada prueba se ejecuta sola y forma parte de baterías.
3. Aislamiento: las pruebas no alteran datos reales ni requieren credenciales reales (servidor local simulado y fixtures falsos).
4. Control de falsos positivos: los resultados distinguen errores reales, advertencias y limitaciones conocidas (apartado 4).
5. Trazabilidad: cada control de seguridad enlaza con la prueba que lo verifica ([docs/PRUEBAS/auditoria_seguridad.md](docs/PRUEBAS/auditoria_seguridad.md)).
6. No se modifican ni eliminan pruebas para ocultar un incumplimiento sin autorización y justificación.

## 7. Documentos relacionados

- [VERIFICACION/baterias.md](VERIFICACION/baterias.md): catálogo operativo de baterías.
- [UNIVERSALES/pruebas.md](UNIVERSALES/pruebas.md): obligaciones universales de prueba.
- [CHECKLIST.md](CHECKLIST.md): lista de verificación previa a commit/PR.
- [docs/PRUEBAS/estrategia_pruebas.md](docs/PRUEBAS/estrategia_pruebas.md): detalle, entornos y ejecuciones registradas.
