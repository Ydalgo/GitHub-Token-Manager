# Criptografia - Normas universales

## Proposito
Declarar la politica criptografica del proyecto y su plan de migracion postcuantica (PQC) para el almacenamiento y la transmision/recepcion de datos, conforme al estandar universal.

## Contenido
- Estado actual por superficie (reposo, transito, firma).
- Excepciones documentadas y su justificacion.
- Plan de migracion PQC por fases.
- Verificacion: `norma auditar seguridad` comprueba la declaracion PQC; el detalle de controles esta en [seguridad.md](seguridad.md) y en [docs/PRUEBAS/auditoria_seguridad.md](../docs/PRUEBAS/auditoria_seguridad.md).

## Estado actual
| Superficie | Mecanismo actual | Observacion |
|---|---|---|
| Sesion y cache en reposo | DPAPI en Windows; permisos `0600` en POSIX, fuera del repositorio ([ADR-0006](../docs/DECISIONES/ADR-0006-almacenamiento-sesion-y-perfiles.md)) | Cifrado clasico de plataforma; sin clave propia |
| Respaldo en nube | Cifrado E2EE del contenido ([ADR-0008](../docs/DECISIONES/ADR-0008-respaldo-remoto-nube-cifrado.md), conectores en [ADR-0010](../docs/DECISIONES/ADR-0010-conectores-nube-nativos-nextcloud-r2-s3-y-sincronizacion-automatica.md)) | Cifrado simetrico clasico; candidato a hibrido ML-KEM |
| Transito | HTTPS/TLS de la plataforma frente a `api.github.com` y proveedores | TLS 1.3 clasico; el endpoint lo terminan terceros |
| Firma de la App | JWT RS256 firmado con la clave PEM de la GitHub App ([ADR-0004](../docs/DECISIONES/ADR-0004-criptografia-firma-jwt.md)) | Exigido por la API de GitHub; excepcion documentada |

## Excepciones conocidas
- **Firma RS256 de la GitHub App:** impuesta por GitHub; no sustituible por PQC mientras la API no lo soporte. Se revisara cuando GitHub publique alternativas.
- **`hashlib.sha1(...)[:8]` en `infrastructure/backup_store.py`:** se emplea solo como identificador corto de directorio derivado de una ruta, no para proteger datos. Aun asi, queda registrado para su sustitucion por SHA-256 en un cambio de codigo separado (no forma parte de la migracion documental).

## Plan de migracion PQC
1. **Fase 1 — Declaracion (2026-12-10, vigente):** esta politica, aprobada con la migracion documental a las zonas NORMA.
2. **Fase 2 — Almacenamiento propio hibrido:** envolver las claves de los respaldos propios con ML-KEM (Kyber) hibrido cuando las librerias (`cryptography`/proveedores) lo soporten de forma estable, manteniendo compatibilidad de lectura de respaldos clasicos.
3. **Fase 3 — Transito hibrido:** adoptar intercambio TLS hibrido PQC en los endpoints propios cuando esten disponibles; los endpoints de terceros (GitHub, nube) se migran cuando ellos los ofrezcan.
4. **Revision:** anual, o inmediata cuando NIST/GitHub/proveedores publiquen soporte PQC estable. Cada excepcion lleva fecha de revision.

## Reglas
- Prohibidos los algoritmos debiles con fines de seguridad: MD5 y SHA-1 (salvo el uso no criptografico registrado arriba, con plan de sustitucion).
- Las claves privadas nunca se almacenan en claro en el repositorio, la documentacion ni el historial (fixtures de `tests/` falsos y excluidos).
- Toda excepcion se documenta con justificacion y fecha de revision.

## Documentos relacionados
- [UNIVERSALES/seguridad.md](seguridad.md)
- [UNIVERSALES/repositorio.md](repositorio.md)
- [docs/DECISIONES/ADR-0004-criptografia-firma-jwt.md](../docs/DECISIONES/ADR-0004-criptografia-firma-jwt.md)
- [CHECKLIST.md](../CHECKLIST.md)
- [SIVP.md](../SIVP.md)
