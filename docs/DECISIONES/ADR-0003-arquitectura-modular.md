# ADR-0003 — Arquitectura modular, contratos y límites

## 1. Identificación del componente

| Campo | Valor |
|---|---|
| Identificador | ADR-0003 |
| Nombre | Arquitectura modular, contratos y límites |
| Proyecto | GitHub Token Manager |
| Tipo | Registro de decisión arquitectónica (ADR) |
| Versión del documento | 0.1 |
| Fecha de creación | 2026-12-02 |
| Estado | Aprobado por el propietario |
| Ámbito | Estructura del código, dependencias entre módulos, contratos e interfaz inicial |
| Plataformas objetivo | Windows y Ubuntu |

### 1.1. Resumen

Se propone un **monolito modular con arquitectura hexagonal**: un dominio puro, una capa de aplicación con casos de uso, infraestructura detrás de puertos y una interfaz de línea de comandos como primera entrada.

El objetivo es que la lógica de credenciales no dependa de la interfaz, del sistema operativo ni del cliente HTTP, y que la futura migración a Rust pueda sustituir adaptadores sin tocar las reglas de negocio.

La primera versión será solo CLI. El servicio local para renovación centralizada queda pospuesto y, si se construye, reutilizará la misma capa de aplicación.

Los contratos de salida serán JSON versionados y códigos de salida estables, para que una herramienta externa pueda consumirlos sin conocer Python.

El esqueleto F0 de este ADR está implementado: capas, comando `platform`, errores tipados y prueba automática de la regla de dependencia, con 7 pruebas unitarias en verde. La funcionalidad de credenciales (cliente de GitHub, JWT, almacén, descargas) todavía no existe.

---

## 2. Problema y necesidad

### 2.1. Problema

El proyecto maneja credenciales de GitHub App y tokens de instalación. Si esa lógica se mezcla con la CLI, con peticiones HTTP concretas o con detalles de Windows y Ubuntu, aparecen tres problemas:

- Las reglas de seguridad quedan dispersas y son difíciles de probar.
- Cualquier cambio de interfaz o de biblioteca obliga a modificar el núcleo.
- La migración a Rust exige reescribir el programa completo.

### 2.2. Necesidad

Se necesita una organización que:

1. Aísle las reglas de negocio.
2. Permita probar sin red y sin credenciales reales.
3. Fije contratos estables hacia el exterior.
4. Aísle las diferencias entre plataformas.
5. Permita sustituir adaptadores, incluido el futuro Rust.
6. No introduzca más piezas de las necesarias para la primera versión.

### 2.3. Objetivos

- Dependencias unidireccionales entre capas.
- Dominio comprobable sin entrada y salida.
- Contratos JSON versionados.
- Códigos de salida estables.
- Interfaz inicial CLI.
- Almacenamiento y descargas detrás de puertos.
- Prueba automática de la regla de dependencia.

---

## 3. Análisis de alternativas y decisiones

### 3.1. Alternativas consideradas

#### Alternativa A: monolito por capas sin puertos

Código separado en carpetas por capa, pero con llamadas directas a la biblioteca HTTP y al sistema operativo.

**Ventajas:** menos piezas; arranque rápido.

**Inconvenientes:** el dominio acaba dependiendo de HTTP y del sistema; pruebas con mocks frágiles; sustitución difícil.

**Resultado:** insuficiente para el requisito de seguridad y de migración.

#### Alternativa B: monolito modular con puertos y adaptadores

Dominio puro, aplicación con casos de uso, adaptadores que implementan puertos y una raíz de composición que los conecta.

**Ventajas:** reglas aisladas y comprobables; adaptadores sustituibles; contratos claros; migración progresiva a Rust.

**Inconvenientes:** más archivos y algo de indirección; exige disciplina para no saltarse los límites.

**Resultado:** alternativa seleccionada.

#### Alternativa C: servicio residente desde el principio

Un proceso permanente que atiende a las herramientas externas.

**Ventajas:** renovación centralizada real; concurrencia controlada.

**Inconvenientes:** instalación, ciclo de vida, permisos, comunicación local y más superficie de ataque antes de tener el núcleo validado.

**Resultado:** pospuesta. No se descarta; la capa de aplicación debe permitirla.

#### Alternativa D: arquitectura de plugins o dirigida por eventos

**Resultado:** descartada por complejidad prematura.

### 3.2. Decisiones aprobadas

| Elemento | Decisión | Estado |
|---|---|---|
| Estilo | Monolito modular con puertos y adaptadores | Aprobado |
| Dominio | Sin entrada y salida; solo reglas y modelos | Aprobado |
| Comunicación entre capas | Dependencias unidireccionales | Aprobado |
| Interfaz inicial | CLI | Aprobado |
| Servicio local | Pospuesto | Aprobado |
| Contratos externos | JSON versionado y códigos de salida estables | Aprobado |
| Nombres en el código | Identificadores en inglés; documentación en español | Aprobado |
| Persistencia | Detrás de un puerto; mecanismo pendiente | Aprobado (mecanismo pendiente) |
| Prueba de límites | Comprobación automática de importaciones | Aprobado e implementado |

### 3.3. Justificación

La alternativa B es la mínima que cumple los requisitos sin construir un servicio. El coste es una indirección razonable: cada adaptador implementa un puerto pequeño, y la raíz de composición es el único lugar que conoce implementaciones concretas.

La CLI permite validar el núcleo con usuarios reales antes de asumir la complejidad de un proceso residente.

---

## 4. Funcionamiento interno

### 4.1. Capas y regla de dependencia

```mermaid
flowchart LR
    CLI["presentation: CLI"] --> APP["application: casos de uso"]
    APP --> DOM["domain: modelos y reglas"]
    APP --> PORTS["application: puertos"]
    INF["infrastructure: adaptadores"] -. "implementa" .-> PORTS
    BOOT["__main__: raíz de composición"] --> CLI
    BOOT --> INF
```

Regla: las flechas de dependencia solo apuntan hacia dentro. `domain` no importa nada del proyecto; `application` importa `domain`; `infrastructure` implementa `application.ports`; `presentation` usa `application`; solo `__main__` conoce implementaciones concretas.

### 4.2. Mapa de módulos

| Ruta | Responsabilidad | Puede importar |
|---|---|---|
| `domain/models.py` | Entidades, valores e invariantes | Biblioteca estándar |
| `domain/rules.py` | Reglas puras: vigencia, margen, alcance | `domain` |
| `application/ports.py` | Interfaces de GitHub, reloj, almacenamiento, procesos, consentimiento | `domain` |
| `application/use_cases.py` | Verificar app, listar, crear, renovar, revocar y ejecutar con token | `domain`, `application.ports` |
| `infrastructure/github_api.py` | Cliente REST de GitHub | `domain`, puertos, biblioteca estándar |
| `infrastructure/jwt_signer.py` | Firma RS256 del JWT | `domain`, criptografía |
| `infrastructure/storage.py` | Configuración y custodia de la clave | puertos, sistema de archivos |
| `infrastructure/platform.py` | Detección de SO, rutas y ejecución de procesos | puertos, biblioteca estándar |
| `infrastructure/downloads.py` | Descarga, verificación e instalación de artefactos | puertos, biblioteca estándar |
| `infrastructure/gh_cli.py` | Detección e instalación opcional de `gh` | puertos |
| `presentation/cli.py` | Análisis de argumentos, salida y códigos | `application`, `domain` |
| `__main__.py` | Raíz de composición | Todos, solo para cablear |

La separación exacta en archivos podrá ajustarse al implementar, siempre que se respete la regla de dependencia.

### 4.3. Puertos

| Puerto | Operaciones | Implementación inicial |
|---|---|---|
| `GitHubAPI` | Verificar app, listar instalaciones y repositorios, crear y revocar token | `github_api.py` |
| `Clock` | Hora actual | Reloj del sistema |
| `KeyProvider` | Cargar la clave privada sin registrarla | `storage.py` |
| `ConfigStore` | Leer y escribir configuración no sensible | `storage.py` |
| `ProcessRunner` | Ejecutar un comando hijo con variables controladas | `platform.py` |
| `UserConsent` | Confirmar acciones que descargan o instalan | CLI |
| `AuditSink` | Registrar eventos sin secretos | Archivo local |

### 4.4. Modelo de dominio

| Elemento | Datos | Invariantes |
|---|---|---|
| `GitHubAppConfig` | `app_id`, ruta de clave | Identificador positivo; la clave no forma parte del objeto |
| `Installation` | `id`, cuenta, app | Identificador positivo |
| `Repository` | `id`, nombre completo | Formato `propietario/nombre` |
| `PermissionSet` | Mapa de permisos | Solo valores `read`, `write` o `admin` |
| `TokenRequest` | Instalación, repositorios, permisos | Repositorios y permisos explícitos o selección completa declarada |
| `InstallationToken` | Valor, caducidad, alcance | El valor no aparece en `repr`, mensajes ni comparaciones |
| `TokenSession` | Estado, caducidad, alcance | Estado derivado de la hora actual |

`InstallationToken` y cualquier estructura que contenga un secreto deben enmascarar su valor en la representación textual. Esa regla se comprueba con pruebas.

### 4.5. Contrato de la CLI

| Comando | Función |
|---|---|
| `gtm platform` | Diagnóstico de sistema, rutas y versión |
| `gtm app verify` | Verifica las credenciales de la app contra GitHub |
| `gtm app installations` | Lista instalaciones accesibles |
| `gtm token create` | Crea un token de instalación |
| `gtm token status` | Consulta el estado de la sesión local |
| `gtm token revoke` | Revoca el token y limpia la sesión |
| `gtm token run -- <comando>` | Ejecuta un proceso hijo con el token en `GH_TOKEN` |
| `gtm gh status` | Detecta GitHub CLI, sin instalar |
| `gtm gh install` | Instala GitHub CLI con consentimiento |

Opciones comunes: `--json`, `--config <ruta>`, `--installation <id>`, `--repo <propietario/nombre>`, `--permission <clave>=<valor>`, `--margin <segundos>`.

Salida JSON:

```json
{"schema": "gtm/v1", "ok": true, "data": {}}
```

```json
{"schema": "gtm/v1", "ok": false, "error": {"code": "AUTH_FAILED", "message": "Descripción sin secretos"}}
```

Códigos de salida:

| Código | Significado |
|---|---|
| 0 | Éxito |
| 1 | Error de uso o configuración |
| 2 | Fallo de autenticación de la app |
| 3 | Error de red o tiempo de espera |
| 4 | Permisos insuficientes |
| 5 | Verificación de integridad fallida |
| 6 | Token ausente, caducado o revocado |
| 7 | Error interno no clasificado |
| 8 | Acción cancelada por el usuario |

### 4.6. Configuración y persistencia

- La configuración ordinaria se guarda en JSON y no contiene secretos.
- La clave privada se referencia por ruta o por identificador del almacén; nunca se copia al archivo de configuración.
- Los tokens de instalación se mantienen en memoria. No se escriben en disco en la primera versión.
- La caché de tokens vive en la capa de aplicación y se indexa por instalación y alcance solicitado.

### 4.7. Concurrencia

- La primera versión asume un proceso por invocación.
- La caché se protege con un bloqueo en memoria.
- No se soportan dos procesos compartiendo sesión; si ocurre, cada uno emitirá su propio token.
- La coordinación entre procesos se resolverá, si hace falta, con el servicio local.

---

## 5. Algoritmos y lógica de decisión

### 5.1. Asignación de responsabilidad a una capa

| Pregunta | Capa |
|---|---|
| ¿Es una regla o una invariante del negocio? | Dominio |
| ¿Coordina varios adaptadores para cumplir un caso de uso? | Aplicación |
| ¿Habla con la red, el disco, el sistema operativo o un proceso externo? | Infraestructura |
| ¿Traduce argumentos o formatea resultados? | Presentación |

Si una función necesita dos respuestas, se divide: la regla queda en dominio y la coordinación en aplicación.

### 5.2. Resolución de un token vigente

1. Calcular la hora actual con el reloj inyectado.
2. Buscar una entrada en la caché para la instalación y el alcance solicitados.
3. Reutilizarla solo si `expires_at - margen > ahora` y el alcance coincide.
4. En caso contrario, solicitar un token nuevo a la API con los repositorios y permisos pedidos.
5. Guardar la entrada con la caducidad devuelta por GitHub, sin modificarla.
6. Si una operación posterior devuelve `401`, invalidar la entrada, pedir un token nuevo y reintentar una sola vez.
7. Al revocar, llamar a la API y eliminar la entrada aunque la API responda que ya no existe.

El margen por defecto es de 300 segundos y es configurable. Nunca se amplía la caducidad devuelta por GitHub.

### 5.3. Mapeo de errores a códigos de salida

| Situación | Código | `code` |
|---|---|---|
| Argumentos inválidos | 1 | `INVALID_ARGUMENT` |
| Configuración ausente o ilegible | 1 | `CONFIG_ERROR` |
| JWT rechazado o credenciales incorrectas | 2 | `AUTH_FAILED` |
| Error de red o tiempo de espera | 3 | `NETWORK_ERROR` |
| `403` o permiso no concedido | 4 | `FORBIDDEN` |
| Resumen o firma incorrectos | 5 | `INTEGRITY_ERROR` |
| Token caducado o revocado | 6 | `TOKEN_INVALID` |
| Error no previsto | 7 | `INTERNAL_ERROR` |
| Consentimiento rechazado | 8 | `CANCELLED` |

Los mensajes describen la causa sin incluir el token, la clave ni cabeceras de autorización.

### 5.4. Casos especiales

| Caso | Comportamiento propuesto |
|---|---|
| Reloj local adelantado | Se usa la caducidad de GitHub y el margen; si el token nace caducado, se informa |
| Pérdida de red al crear token | Un reintento con espera; después, error sin dejar estado inconsistente |
| Revocación fallida | Se informa y la sesión queda como desconocida; no se simula éxito |
| Varios procesos simultáneos | Cada proceso gestiona su propio token; no se comparte estado |
| Token impreso por el usuario | Solo con `--show-token` explícito y nunca en registros |
| Permiso no soportado por GitHub | Se rechaza antes de la petición con un mensaje claro |

### 5.5. Limitaciones conocidas

- Sin servicio, la renovación no es transparente para herramientas externas.
- Sin persistencia, cada invocación vuelve a pedir token.
- La concurrencia entre procesos no está resuelta.
- El contrato JSON todavía no está implementado ni validado con esquema.

---

## 6. Elección tecnológica

- **Lenguaje:** Python, en la última versión estable disponible al crear el entorno.
- **Biblioteca estándar primero:** `argparse`, `json`, `urllib`, `hashlib`, `unittest`.
- **Firma RS256:** se propone `PyJWT` con `cryptography` en lugar de construir el JWT a mano. Ambas son dependencias empaquetables y sustituibles en Rust.
- **HTTP:** `urllib` detrás del puerto `GitHubAPI`; se podrá cambiar por otra biblioteca sin tocar la aplicación.
- **CLI:** `argparse`, suficiente para los comandos previstos.
- **Pruebas:** `unittest` y un servidor HTTP local para simular GitHub.
- **Nombres:** identificadores de código en inglés por coherencia con el ecosistema y con la futura implementación en Rust; documentación y mensajes al usuario en español.

---

## 7. Seguridad, rendimiento y mantenimiento

### 7.1. Seguridad

- El dominio no puede filtrar secretos porque no tiene entrada ni salida.
- Los objetos con secretos enmascaran su representación.
- Los registros se filtran por una lista de campos prohibidos.
- Los procesos hijos reciben el token solo por variable de entorno, nunca por argumentos de línea de comandos.
- No se ejecuta ningún comando a través de un shell.
- La clave privada se lee en el momento de firmar y no se guarda en memoria más de lo necesario.
- Las peticiones usan HTTPS con verificación de certificados.

### 7.2. Rendimiento

El coste relevante es el número de llamadas a GitHub, no el cálculo local. La caché con margen reduce llamadas y respeta los límites de tasa. No existen mediciones porque no hay implementación.

### 7.3. Mantenimiento

- La regla de dependencia se comprueba automáticamente.
- Los contratos JSON se versionan; un cambio incompatible exige nueva versión.
- El mapa de módulos es estable; añadir un adaptador no debe modificar el dominio.
- La migración a Rust puede empezar por infraestructura y presentación.

---

## 8. Integración y pruebas

### 8.1. Integración

La CLI construye los adaptadores y los inyecta en los casos de uso. Un futuro servicio local reutilizaría los mismos casos de uso con otro adaptador de entrada.

### 8.2. Pruebas propuestas

| Tipo | Objetivo | Estado |
|---|---|---|
| Unitaria | Modelos del dominio | Implementada |
| Unitaria | Casos de uso con puertos falsos | Implementada (`platform`) |
| Integración | Cliente HTTP contra un servidor local simulado | Pendiente |
| Integración | Firma y verificación de JWT con claves de prueba | Pendiente |
| Contrato | Validación del sobre JSON y de los códigos de salida | Implementada parcialmente (`platform` y errores) |
| Arquitectura | Detección de importaciones prohibidas entre capas | Implementada |
| Seguridad | Ausencia de secretos en registros y representaciones | Pendiente |
| Conformidad | Misma batería reutilizable por una implementación en Rust | Pendiente |

### 8.3. Resultados obtenidos

7 pruebas unitarias en verde el 2026-12-03 (dominio, caso de uso, CLI y regla de dependencia), ejecutadas con `PYTHONPATH=src`. Las pruebas de integración y seguridad están pendientes. Detalle en `docs/PRUEBAS/estrategia_pruebas.md`.

### 8.4. Criterios de aceptación

- La regla de dependencia se comprueba en las pruebas.
- Ningún secreto aparece en la salida de error ni en los registros.
- El contrato JSON y los códigos de salida están documentados y probados.
- Los casos de uso pueden ejecutarse con adaptadores falsos, sin red.
- La CLI no contiene reglas de negocio.

---

## 9. Historial de cambios y evolución

| Versión | Fecha | Cambio realizado | Motivo | Impacto |
|---|---|---|---|---|
| 0.1 | 2026-12-02 | Creación del ADR con la arquitectura modular y los contratos | Fijar los límites antes de implementar | Base para el esqueleto del proyecto |
| 0.2 | 2026-12-03 | Estado cambiado a aprobado; esqueleto F0 registrado | Instrucción del propietario de continuar | Esqueleto implementado; funcionalidad de credenciales pendiente |

---

## 10. Referencias y trazabilidad

### 10.1. Resumen de conocimiento

**¿Qué debemos recordar de este componente dentro de dos años?**

**Decisión técnica más importante:** separar dominio, aplicación, infraestructura y presentación, con dependencias unidireccionales y adaptadores sustituibles.

**Principal alternativa descartada:** monolito por capas con llamadas directas a HTTP y al sistema.

**Principal limitación:** sin servicio local, la renovación no es transparente para herramientas externas.

**Riesgo de modificarlo:** romper los contratos JSON o los códigos de salida afecta a cualquier herramienta que consuma el gestor.

**Recomendación para futuras modificaciones:** añadir capacidades como adaptadores nuevos; no introducir reglas en la CLI ni en los adaptadores.

### 10.2. Referencias

- **Decisiones relacionadas (ADR):** [ADR-0001](ADR-0001-gestion-dependencias.md), [ADR-0002](ADR-0002-lenguaje-runtime-portabilidad.md).
- **Módulos relacionados:** `src/github_token_manager/` (solo declaración del paquete).
- **Tests relacionados:** [Estrategia de pruebas](../PRUEBAS/estrategia_pruebas.md).
- **Arquitectura general:** [UNIVERSALES/arquitectura.md](../../UNIVERSALES/arquitectura.md).
