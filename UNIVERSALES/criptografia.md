# Criptografia - Normas universales

## Proposito
Declarar la politica criptografica del proyecto y su plan de migracion postcuantica (PQC) para el almacenamiento y la transmision/recepcion de datos, conforme al estandar universal.

## Contenido
- Estado actual por superficie (reposo, transito, firma).
- Excepciones documentadas y su justificacion.
- Plan de migracion PQC por fases.
- Verificacion: `norma auditar seguridad` comprueba la declaracion PQC; el detalle de controles esta en [seguridad.md](seguridad.md) y en [docs/PRUEBAS/auditoria_seguridad.md](../docs/PRUEBAS/auditoria_seguridad.md).

## Inventario criptografico

| ID | Componente | Algoritmo / mecanismo actual | Finalidad | Estado PQC | Destino PQC | Trigger / revision |
|---|---|---|---|---|---|---|
| CRY-01 | `infrastructure/session_store.py` | DPAPI (Windows) / `0600` (POSIX) | Custodia local de sesion y cache temporal | Dependiente de SO | Cifrado hibrido de plataforma / ML-KEM | Anual (2027-12) |
| CRY-02 | `infrastructure/cloud_crypto.py` | AES-256-GCM (clave simetrica E2EE) | Cifrado de respaldos remotos en nube ([ADR-0008](../docs/DECISIONES/ADR-0008-respaldo-remoto-nube-cifrado.md)) | Simetrico resistente (256 bits); envoltura de clave pendiente | Envoltura hibrida ML-KEM-768 + clasico | Cuando `cryptography` publique soporte estable |
| CRY-03 | `infrastructure/pem_store.py` | DPAPI / `0600` + custodia por niveles ([ADR-0009](../docs/DECISIONES/ADR-0009-custodia-pem-y-revocacion-reforzada.md)) | Proteccion de claves PEM de GitHub App | Dependiente de SO | Envoltura hibrida ML-KEM | Anual (2027-12) |
| CRY-04 | `infrastructure/github_api.py`, `oauth.py`, `cloud_providers.py` | HTTPS / TLS 1.3 del sistema | Transito con GitHub y proveedores de nube | Clasico (terceros) | TLS hibrido X25519MLKEM768 | Cuando GitHub y proveedores lo habiliten |
| CRY-05 | `infrastructure/jwt_signer.py` | RS256 (RSA >= 2048) | Firma JWT de GitHub App ([ADR-0004](../docs/DECISIONES/ADR-0004-criptografia-firma-jwt.md)) | Excepcion impuesta por API de GitHub | ML-DSA / hibrido cuando la API lo admita | Revision anual (2027-12) o anuncio de GitHub |
| CRY-06 | `infrastructure/tools.py`, `updater.py`, `asegurar_python.ps1` | SHA-256 | Verificacion de integridad de descargas y runtime | Resistente (preimagen 256 bits) | Mantener SHA-256 / SHA-3 | Anual (2027-12) |

## Estado actual
| Superficie | Mecanismo actual | Observacion |
|---|---|---|
| Sesion y cache en reposo | DPAPI en Windows; permisos `0600` en POSIX, fuera del repositorio ([ADR-0006](../docs/DECISIONES/ADR-0006-almacenamiento-sesion-y-perfiles.md)) | Cifrado clasico de plataforma; sin clave propia |
| Respaldo en nube | Cifrado E2EE del contenido ([ADR-0008](../docs/DECISIONES/ADR-0008-respaldo-remoto-nube-cifrado.md), conectores en [ADR-0010](../docs/DECISIONES/ADR-0010-conectores-nube-nativos-nextcloud-r2-s3-y-sincronizacion-automatica.md)) | Cifrado simetrico clasico; candidato a hibrido ML-KEM |
| Transito | HTTPS/TLS de la plataforma frente a `api.github.com` y proveedores | TLS 1.3 clasico; el endpoint lo terminan terceros |
| Firma de la App | JWT RS256 firmado con la clave PEM de la GitHub App ([ADR-0004](../docs/DECISIONES/ADR-0004-criptografia-firma-jwt.md)) | Exigido por la API de GitHub; excepcion documentada |

## Excepciones conocidas
- **Firma RS256 de la GitHub App:** impuesta por GitHub; no sustituible por PQC mientras la API no lo soporte. Se revisara cuando GitHub publique alternativas. (Fecha de revision: anual, proxima 2027-12.)

## Plan de migracion PQC
1. **Fase 1 — Declaracion (2026-12-10, vigente):** esta politica, aprobada con la migracion documental a las zonas NORMA.
2. **Fase 2 — Almacenamiento propio hibrido:** envolver las claves de los respaldos propios con ML-KEM (Kyber) hibrido cuando las librerias (`cryptography`/proveedores) lo soporten de forma estable, manteniendo compatibilidad de lectura de respaldos clasicos.
3. **Fase 3 — Transito hibrido:** adoptar intercambio TLS hibrido PQC en los endpoints propios cuando esten disponibles; los endpoints de terceros (GitHub, nube) se migran cuando ellos los ofrezcan.
4. **Revision:** anual, o inmediata cuando NIST/GitHub/proveedores publiquen soporte PQC estable. Cada excepcion lleva fecha de revision.

## Reglas
- Prohibidos los algoritmos debiles con fines de seguridad: MD5 y SHA-1 (verificado sin usos en `src/github_token_manager/`).
- Las claves privadas nunca se almacenan en claro en el repositorio, la documentacion ni el historial (fixtures de `tests/` falsos y excluidos).
- Toda excepcion se documenta con justificacion y fecha de revision.

## Documentos relacionados
- [UNIVERSALES/seguridad.md](seguridad.md)
- [UNIVERSALES/repositorio.md](repositorio.md)
- [docs/DECISIONES/ADR-0004-criptografia-firma-jwt.md](../docs/DECISIONES/ADR-0004-criptografia-firma-jwt.md)
- [CHECKLIST.md](../CHECKLIST.md)
- [SIVP.md](../SIVP.md)
