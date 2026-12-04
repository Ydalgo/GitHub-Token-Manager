# Decisiones técnicas

Registrar aquí las decisiones de arquitectura y diseño mediante documentos ADR.

## Convención

`ADR-NNN-descripcion.md`.

Las decisiones deben indicar su estado y distinguir hechos comprobados de alternativas, hipótesis y decisiones aprobadas.

## Registro

| ADR | Título | Estado |
|---|---|---|
| [ADR-0001](ADR-0001-gestion-dependencias.md) | Gestión de dependencias y aislamiento del entorno | Propuesto |
| [ADR-0002](ADR-0002-lenguaje-runtime-portabilidad.md) | Lenguaje, runtime embebido y portabilidad | Aprobado |
| [ADR-0003](ADR-0003-arquitectura-modular.md) | Arquitectura modular, contratos y límites | Aprobado |
| [ADR-0004](ADR-0004-criptografia-firma-jwt.md) | Criptografía y firma de JWT | Aprobado |
| [ADR-0005](ADR-0005-login-dispositivo.md) | Login de dispositivo (device flow) e integración con GitHub CLI | Aprobado |
| [ADR-0006](ADR-0006-almacenamiento-sesion-y-perfiles.md) | Almacenamiento seguro de sesión, caché F2 y perfiles multi-proyecto | Aprobado |
| [ADR-0007](ADR-0007-respaldo-local-append-only-y-privilegio-minimo.md) | Respaldo local doble append-only, recuperación para IA y preferencia de mínimo privilegio | Aprobado e implementado |
| [ADR-0008](ADR-0008-respaldo-remoto-nube-cifrado.md) | Respaldo remoto cifrado en la nube (Google Drive, AWS S3, OneDrive) | Aprobado e implementado |
| [ADR-0009](ADR-0009-custodia-pem-y-revocacion-reforzada.md) | Custodia cifrada del archivo .pem, alta de dispositivos y revocación reforzada | Aprobado e implementado |
| [ADR-0010](ADR-0010-conectores-nube-nativos-nextcloud-r2-s3-y-sincronizacion-automatica.md) | Conectores nube nativos (Nextcloud WebDAV, Cloudflare R2, S3) y respaldo automático | Aprobado e implementado |

ADR-0001 sigue pendiente de aprobación expresa. ADR-0002 (lenguaje, runtime embebido, `gh` opcional y portabilidad a Rust) y ADR-0003 (arquitectura modular) fueron aprobados por el propietario al instruir continuar con ellos.
