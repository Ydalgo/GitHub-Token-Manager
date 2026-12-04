# ADR-0004 — Criptografía y firma de JWT

## 1. Identificación del componente

| Campo | Valor |
|---|---|
| Identificador | ADR-0004 |
| Nombre | Criptografía y firma de JWT |
| Proyecto | GitHub Token Manager |
| Tipo | Registro de decisión arquitectónica (ADR) |
| Versión del documento | 0.1 |
| Fecha de creación | 2026-12-03 |
| Estado | Aprobado por el propietario |
| Ámbito | Firma del JWT de la GitHub App y dependencia criptográfica |
| Plataformas objetivo | Windows y Ubuntu |

### 1.1. Resumen

GitHub Apps exige autenticarse con un JWT firmado en **RS256**, y la biblioteca estándar de Python no implementa firma RSA. Se decide usar **PyJWT con `cryptography`**, aislados detrás del puerto `TokenSigner` del ADR-0003, en lugar de implementar RS256 a mano en Python puro.

La decisión la adoptó el propietario el 2026-12-03 tras analizar los beneficios y costes de una implementación pura en Python, y quedó registrada con la frase «PyJWT + cryptography, detrás del puerto TokenSigner del ADR-0003».

El firmador está implementado (`infrastructure/jwt_signer.py`) y verificado con firma real y verificación independiente.

---

## 2. Problema y necesidad

### 2.1. Problema

Para autenticar una GitHub App hay que presentar un JWT firmado con RS256 (RSA con PKCS#1 v1.5 y SHA-256). Python no incluye firma RSA en su biblioteca estándar: `hashlib` da el SHA-256 y `pow()` permite la exponenciación modular, pero el padding y el parseo DER/ASN.1 de la clave PEM habría que escribirlos a mano.

### 2.2. Necesidad

- Firmar JWT válidos para GitHub sin exponer la clave privada.
- No comprometer la seguridad por evitar una dependencia.
- Mantener la sustituibilidad del mecanismo (puerto `TokenSigner`).
- Preparar la futura migración a Rust, donde la firma se reimplementará igualmente.

### 2.3. Objetivos

- Correctitud criptográfica demostrable con pruebas.
- Clave privada solo en memoria durante la firma.
- Dependencia aislada en un único adaptador.
- Documentación del algoritmo y su ventana de validez.

---

## 3. Análisis de alternativas y decisiones

### 3.1. Alternativas consideradas

#### Alternativa A: PyJWT + cryptography (elegida)

Firma mediante PyJWT, que delega en `cryptography` (extensión compilada con OpenSSL).

**Ventajas:** criptografía auditada y mantenida; riesgo de error de padding o parseo prácticamente nulo; incorporación inmediata.

**Inconvenientes:** dependencia compilada que hay que empaquetar por plataforma; mayor tamaño; superficie de cadena de suministro de terceros.

**Resultado:** seleccionada.

#### Alternativa B: RS256 puro con la biblioteca estándar

Implementar PKCS#1 v1.5 y el parseo DER a mano (~150-200 líneas).

**Ventajas:** cero dependencias de terceros; empaquetado trivial del runtime embebido (copiar código); el algoritmo queda documentado en el propio repositorio; sin CVEs ajenos que seguir.

**Inconvenientes:** criptografía casera: un error de padding o de parseo podría permitir falsificar la identidad de la app; exige batería propia de vectores de prueba (RFC 8017) y contraste con OpenSSL; mantenimiento criptográfico propio.

**Resultado:** descartada en esta fase. El propietario valoró sus beneficios (cadena de suministro, autonomía del runtime) pero el riesgo sobre un emisor de credenciales y el aplazamiento del empaquetado a la fase Rust inclinaron la balanza. Queda documentada como alternativa válida si algún día se quiere reducir la distribución antes de Rust.

#### Alternativa C: otras bibliotecas (`rsa` puro Python, `pycryptodome`)

**Resultado:** descartadas: `rsa` es más lenta y menos mantenida; `pycryptodome` aporta las mismas desventajas que `cryptography` sin su adopción generalizada.

### 3.2. Decisiones aprobadas

| Elemento | Decisión | Estado |
|---|---|---|
| Biblioteca de firma | PyJWT + `cryptography` | Aprobado |
| Aislamiento | Puerto `TokenSigner`; solo `jwt_signer.py` importa PyJWT | Aprobado |
| Algoritmo | RS256 (obligatorio para GitHub Apps) | Aprobado |
| Ventana del JWT | `iat` = ahora − 60 s; `exp` = ahora + 540 s (total 600 s, máximo de GitHub) | Aprobado |
| Clave de prueba | Fixture RSA generada solo para tests, excluida del concepto de secreto | Aprobado |
| RS256 puro en stdlib | Alternativa documentada, no adoptada | Descartado por ahora |

### 3.3. Justificación

El producto es un emisor de credenciales: un defecto criptográfico propio es el peor fallo posible y el más difícil de detectar. El coste de la dependencia (empaquetado, tamaño) fue expresamente aceptado por el propietario al decidir que el empaquetado se resolverá en la fase Rust. El puerto `TokenSigner` conserva la opción de sustituir la biblioteca sin tocar casos de uso ni CLI.

---

## 4. Funcionamiento interno

### 4.1. Firma

1. El caso de uso carga la configuración (`app_id`, `private_key_path`).
2. `FileKeyProvider` lee el PEM y valida que contenga una clave privada; su contenido nunca se registra.
3. `PyJwtSigner.sign_app_jwt` construye el payload `{"iss": app_id, "iat": ahora-60, "exp": ahora+540}` y firma con RS256.
4. El JWT se entrega al cliente de la API; nunca se devuelve en la salida JSON ni se escribe en disco.

### 4.2. Verificación en pruebas

Las pruebas verifican la firma **sin fiarse de PyJWT**: decodifican el token, extraen `n` y `e` del DER de la clave de prueba, elevan la firma con `pow(s, e, n)` y comprueban byte a byte el padding PKCS#1 v1.5 con el prefijo DigestInfo de SHA-256. Así se detectaría un firmador roto aunque PyJWT siguiera aceptando su propia salida.

### 4.3. Clave de fixture

`tests/fixtures/test_rsa_key.pem` es una clave RSA de 2048 bits generada solo para pruebas (vía .NET `ExportRSAPrivateKey`). No corresponde a ninguna app real. Está excluida de la regla `*.pem` de `.gitignore` con `!tests/fixtures/*.pem`.

---

## 5. Algoritmos y lógica de decisión

- **RS256:** RSA PKCS#1 v1.5 con SHA-256, exigido por GitHub para JWT de Apps.
- **Ventana de validez:** `exp − iat = 600` segundos, el máximo permitido por GitHub. El desfase de 60 segundos en `iat` tolera pequeñas diferencias de reloj.
- **Criterio de sustitución:** cualquier cambio de biblioteca debe superar `test_firma_y_verificacion_independiente`.
- **Casos especiales:** si PyJWT no está instalado, la CLI falla con `CONFIG_ERROR` (código 1) explicando cómo instalarlo; el comando `platform` sigue funcionando porque el firmador se importa de forma perezosa.

**Limitaciones conocidas:** solo se firma, no se verifican JWT entrantes (GitHub no envía JWTs que verificar); la dependencia `cryptography` debe empaquetarse por plataforma en la distribución.

---

## 6. Elección tecnológica

| Elemento | Elección | Justificación |
|---|---|---|
| Firmador | PyJWT | API mínima, adopción generalizada, Python puro |
| Criptografía | `cryptography` | Estándar de facto, auditoría continua, wheels oficiales |
| Alternativa valorada | stdlib puro | Documentada en 3.1.B; descartada por riesgo |

---

## 7. Seguridad, rendimiento y mantenimiento

### 7.1. Seguridad

- La clave privada solo existe en memoria durante la llamada de firma.
- Ningún mensaje de error incluye el JWT, la clave ni cabeceras de autorización (comprobado en pruebas).
- El firmador es el único módulo que importa PyJWT: superficie de dependencia contenida.

### 7.2. Rendimiento

Una firma RSA-2048 tarda milisegundos y se realiza como mucho una vez cada pocos minutos; no es un cuello de botella.

### 7.3. Mantenimiento

- Vigilar avisos de seguridad de PyJWT y `cryptography` (única dependencia declarada).
- Si GitHub cambiase el algoritmo exigido, el cambio quedaría confinado a `jwt_signer.py`.
- La migración a Rust reimplementará la firma; la prueba de verificación independiente sirve como especificación.

---

## 8. Integración y pruebas

| Prueba | Estado |
|---|---|
| Firma y verificación independiente (unitaria) | En verde |
| Ventana máxima de 600 s (unitaria) | En verde |
| Cliente de API contra servidor local, incluidos 401/403/red (integración) | En verde |
| Ausencia de JWT y de clave en los payloads (unitaria) | En verde |

Ejecución registrada el 2026-12-03: 28 pruebas OK (detalle en `docs/PRUEBAS/estrategia_pruebas.md`).

---

## 9. Historial de cambios y evolución

| Versión | Fecha | Cambio realizado | Motivo | Impacto |
|---|---|---|---|---|
| 0.1 | 2026-12-03 | Creación del ADR con la decisión de firma | Registrar la elección del propietario | F1 desbloqueada |

---

## 10. Referencias y trazabilidad

### 10.1. Resumen de conocimiento

**¿Qué debemos recordar dentro de dos años?** El JWT de la app se firma con PyJWT + `cryptography` (RS256, ventana de 600 s) porque la stdlib no firma RSA y la criptografía casera se rechazó por riesgo; la única puerta a la dependencia es `infrastructure/jwt_signer.py`.

**Decisión técnica más importante:** no implementar RS256 a mano.

**Principal alternativa descartada:** RS256 puro en stdlib (beneficios de cadena de suministro, riesgo de firma falsificable).

**Principal limitación:** dependencia compilada que condiciona el empaquetado multiplataforma.

**Riesgo de modificarlo:** romper la ventana de validez o exponer el JWT en salidas.

**Recomendación:** cualquier cambio debe superar la verificación independiente de las pruebas.

### 10.2. Referencias

- **Decisiones relacionadas (ADR):** [ADR-0002](ADR-0002-lenguaje-runtime-portabilidad.md), [ADR-0003](ADR-0003-arquitectura-modular.md).
- **Módulos relacionados:** `infrastructure/jwt_signer.py`, `infrastructure/storage.py`.
- **Tests relacionados:** `tests/unit/test_jwt_signer.py`, `tests/integration/test_github_api.py`, [Estrategia de pruebas](../PRUEBAS/estrategia_pruebas.md).
