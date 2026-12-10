# GLOSARIO — Términos del proyecto

## 1. Propósito

Catálogo de términos de uso reservado en la documentación y el código de GitHub Token Manager. La prosa se redacta en castellano; los términos técnicos de uso reservado se mantienen en inglés sin traducir.

## 2. Términos

### GitHub Token Manager (GTM)

- **Categoría:** Nombre propio.
- **Definición:** Gestor local de autorización de GitHub que ejecuta `git` y `gh` sin exponer credenciales.
- **Uso como identificador:** `gtm` en la CLI (`"lanzador.cmd" exec -- git push`).

### Token de instalación

- **Categoría:** Término técnico.
- **Definición:** Credencial temporal (vida de 1 hora) que GitHub emite para una instalación de GitHub App, acotada a repositorios y permisos concretos.
- **Uso en prosa:** Se mantiene «token» en inglés.

### Perfil

- **Categoría:** Término del proyecto.
- **Definición:** Espacio aislado de configuración y sesión por proyecto o por persona (`--profile` / `GTM_PROFILE`); véase [docs/DECISIONES/ADR-0006-almacenamiento-sesion-y-perfiles.md](docs/DECISIONES/ADR-0006-almacenamiento-sesion-y-perfiles.md).

### Sesión

- **Categoría:** Término del proyecto.
- **Definición:** Estado de autenticación local con caducidad automática (TTL de 1 hora), custodiado fuera del repositorio (DPAPI en Windows, permisos `0600` en POSIX).

### GitHub App

- **Categoría:** Nombre propio y tecnología.
- **Definición:** Aplicación de GitHub cuyos tokens de instalación acota GTM a un repositorio y a permisos mínimos (flujo F2).

### JWT

- **Categoría:** Acrónimo técnico.
- **Definición:** JSON Web Token. GTM firma con RS256 la aserción de la GitHub App, exigencia de la API de GitHub ([ADR-0004](docs/DECISIONES/ADR-0004-criptografia-firma-jwt.md)).

### PEM

- **Categoría:** Sigla técnica.
- **Definición:** Formato de codificación de la clave privada de la GitHub App. Su custodia sigue los niveles de [ADR-0009](docs/DECISIONES/ADR-0009-custodia-pem-y-revocacion-reforzada.md).

### Custodia

- **Categoría:** Término del proyecto.
- **Definición:** Conjunto de niveles de protección y revocación reforzada aplicables a las claves PEM en reposo.

### Respaldo append-only

- **Categoría:** Término del proyecto.
- **Definición:** Copia local de instantáneas (`short` y `long`) a la que solo se añade; base de recuperación ante errores ([ADR-0007](docs/DECISIONES/ADR-0007-respaldo-local-append-only-y-privilegio-minimo.md)). La réplica en nube cifrada E2EE se define en [ADR-0008](docs/DECISIONES/ADR-0008-respaldo-remoto-nube-cifrado.md) y [ADR-0010](docs/DECISIONES/ADR-0010-conectores-nube-nativos-nextcloud-r2-s3-y-sincronizacion-automatica.md).

### Conformidad `gtm/v1`

- **Categoría:** Término del proyecto.
- **Definición:** Contrato de salida en JSON (`schema: gtm/v1`) verificado por la suite de conformidad independiente del lenguaje (4 pruebas).

### DCO

- **Categoría:** Acrónimo legal.
- **Definición:** Developer Certificate of Origin v1.1; se certifica con `Signed-off-by:` (`git commit -s`). Sin CLA salvo declaración expresa.

### ADR

- **Categoría:** Acrónimo técnico.
- **Definición:** Architecture Decision Record. Se emplea como nombre de fichero en `docs/DECISIONES/`.

### NORMA

- **Categoría:** Nombre propio.
- **Definición:** Estándar universal de proyectos adoptado por este repositorio (zonas `UNIVERSALES/`, `TECNOLOGIAS/`, `PROCEDIMIENTOS/`, `VERIFICACION/` y herramienta `norma`).

### PQC

- **Categoría:** Acrónimo técnico.
- **Definición:** Criptografía postcuántica (resistente a computación cuántica). Véase [UNIVERSALES/criptografia.md](UNIVERSALES/criptografia.md).

### `exec`

- **Categoría:** Término técnico reservado.
- **Definición:** Subcomando de GTM que ejecuta `git` o `gh` con la credencial inyectada solo por entorno, sin exponerla en argumentos ni registros.

## 3. Reglas de uso

- La prosa de documentación se escribe en castellano.
- Los términos técnicos reservados se usan en inglés sin traducir.
- Cualquier término nuevo debe registrarse aquí antes de su uso en documentación.
