# IDEA-002: Respaldo remoto cifrado en almacenamiento en la nube

## 1. Identificación de la idea

- **Título:** Respaldo remoto cifrado en almacenamiento en la nube (Google Drive, AWS S3, OneDrive, etc.)
- **Identificador:** IDEA-002
- **Fecha de propuesta:** 2026-12-04
- **Estado:** Pendiente
- **Prioridad estimada:** Media
- **Área del sistema afectada:** Infraestructura de respaldos, seguridad/criptografía, configuración por perfil y CLI/API para IA
- **Módulo relacionado:** Futuro módulo de respaldos (`backup`) y `infrastructure/storage.py`
- **Ideas relacionadas:** [IDEA-001](IDEA-001-asistente-configuracion-github-app.md)

## 2. Origen y motivación

**¿De dónde surge la idea?**

Surge durante el diseño de [ADR-0007](../../DECISIONES/ADR-0007-respaldo-local-append-only-y-privilegio-minimo.md) al considerar que los usuarios con poco espacio en disco local podrían verse obligados a desactivar una o ambas copias de seguridad locales, o necesitar resiliencia fuera de su equipo físico.

**¿Qué necesidad o mejora aborda?**

Permite mantener copias de seguridad *append-only* fuera del disco local (Google Drive, AWS S3, OneDrive u otros proveedores compatibles) sin sacrificar confidencialidad ni seguridad frente a accesos no autorizados en la nube.

## 3. Descripción de la propuesta

Añadir conectores opcionales de almacenamiento en la nube para replicar paquetes cifrados de las instantáneas Git definidas en ADR-0007.

**¿Cómo me gustaría que funcionase?**

1. El usuario elige en la configuración del perfil si desea habilitar un destino remoto en la nube (por ejemplo cuando desactiva copias locales por falta de espacio o como tercera capa).
2. Antes de salir del equipo, cada paquete o instantánea se cifra localmente en cliente (E2EE).
3. El agente de IA y el usuario pueden consultar el estado de sincronización y restaurar desde la nube usando la misma interfaz unificada (`gtm backup status/list/restore`).

**Ejemplo de uso:**

Un usuario con portátil de disco reducido desactiva `long.git` local y vincula un bucket S3 o carpeta de Google Drive cifrada para conservar la retención de 45 días fuera del equipo.

**Entradas necesarias:**

- Proveedor elegido, destino (bucket/carpeta), credencial aislada del proveedor y clave/frase de cifrado custodiada de forma segura.

**Resultados esperados:**

- Copias remotas cifradas en modo solo añadir, verificables mediante hash y recuperables desde `gtm backup restore`.

**Interacción con otros componentes:**

- Sistema de respaldos locales de ADR-0007, almacén seguro de credenciales por perfil (`ADR-0006`) y comandos de diagnóstico/estadísticas para IA.

## 4. Beneficios esperados

- Libera espacio en disco local sin renunciar a la copia de retención larga.
- Protege frente a pérdida física del equipo o borrado accidental en disco local.
- Mantiene la privacidad del código fuente al subir únicamente datos cifrados en origen.

## 5. Riesgos, coste y dependencias

- **Seguridad:** requiere diseñar cuidadosamente el cifrado en cliente, la gestión de claves de recuperación (si el usuario pierde la clave, el respaldo es irrecuperable) y el aislamiento de credenciales cloud respecto a los tokens de GitHub.
- **Complejidad técnica:** alta (autenticación OAuth/API por proveedor, manejo de subidas reanudables, control de cuotas y bloqueos de red).
- **Dependencias previas:** implementación estable del respaldo local *append-only* y su API (`ADR-0007`).

## 6. Alternativas o enfoques posibles

- **Enfoque A (conectores nativos por API REST):** implementar clientes ligeros para S3 (firma SigV4), Google Drive y OneDrive con cifrado local previo.
- **Enfoque B (delegar en herramienta externa verificada tipo `rclone` / `restic` en `binarios/`):** aprovechar backends maduros y cifrado probado reduciendo código propio, verificando hash SHA-256 del binario igual que en `git_local.py`.

**Posibilidades técnicas, si se conocen (no obligatorio):**

- Cifrado autenticado (AES-GCM / ChaCha20-Poly1305) o `age` / `restic`.
- *Object Lock* (WORM) en proveedores compatibles como AWS S3 para reforzar la inmutabilidad *append-only* en la nube.

## 7. Criterio de activación o cierre

- **Condiciones para pasar a planificación / implementación:** tener implementado y verificado el respaldo local de `ADR-0007` y definir un ADR específico de seguridad/criptografía para claves y credenciales cloud.
- **Preguntas pendientes:** ¿qué mecanismo de recuperación de clave de cifrado es más seguro y sencillo para usuarios no técnicos?; ¿conectores propios o wrapper sobre herramienta verificada?
- **Evolución de la idea:** registrada inicialmente como complemento futuro de `ADR-0007`.
- **Decisión final:** Pendiente.
- **Fecha de decisión:**
- **Documento técnico asociado:**
- **Referencias vinculadas:** [ADR-0007](../../DECISIONES/ADR-0007-respaldo-local-append-only-y-privilegio-minimo.md), [ADR-0006](../../DECISIONES/ADR-0006-almacenamiento-sesion-y-perfiles.md).
