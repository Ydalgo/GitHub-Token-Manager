# ADR-0002 — Lenguaje, runtime embebido y portabilidad

## 1. Identificación del componente

| Campo | Valor |
|---|---|
| Identificador | ADR-0002 |
| Nombre | Lenguaje, runtime embebido y portabilidad |
| Proyecto | GitHub Token Manager |
| Tipo | Registro de decisión arquitectónica (ADR) |
| Versión del documento | 0.1 |
| Fecha de creación | 2026-12-02 |
| Estado | Aprobado por el propietario |
| Ámbito | Lenguaje, runtime, dependencias, distribución y portabilidad |
| Plataformas objetivo | Windows y Ubuntu |

### 1.1. Resumen

Se adopta Python como lenguaje de las primeras versiones del proyecto, con un runtime CPython propio y embebido que se distribuye junto con el programa. El gestor no dependerá del Python instalado en el sistema ni de GitHub CLI.

El programa podrá descargar e instalar, de forma opcional y verificada, las capacidades que necesite. En el caso de Python no se requiere ninguna dependencia adicional de ejecución, salvo las bibliotecas que se empaqueten con el propio programa.

GitHub CLI (`gh`) se mantiene como herramienta opcional: el gestor podrá detectarla, descargarla e instalarla con verificación de integridad cuando el usuario lo solicite.

La migración futura a Rust es un objetivo declarado del propietario. Este ADR fija las reglas que deben respetarse desde ahora para que esa migración sea progresiva y no exija reescribir el dominio.

La decisión de lenguaje y runtime fue aportada por el propietario el 2026-12-02 durante la conversación de trabajo. Se registra aquí para conservar su trazabilidad y para que las decisiones derivadas no se confundan con propuestas del asistente.

---

## 2. Problema y necesidad

### 2.1. Problema

El programa debe funcionar de forma autónoma en equipos Windows y Ubuntu sin exigir que el usuario instale Python, configure un entorno virtual ni disponga de permisos administrativos.

Una implementación que dependiera del Python del sistema tendría los problemas ya descritos en la sección 2 del ADR-0001: versiones distintas, conflictos con otros programas, comportamiento diferente en cada equipo y dificultad para reproducir el entorno.

Además, el proyecto prevé una migración posterior a Rust. Si la primera implementación mezcla la lógica del dominio con detalles de Python, la migración obligaría a reescribir el programa completo.

### 2.2. Necesidad

Se necesita:

1. Un runtime de ejecución propio que viaje con el programa.
2. Un mecanismo controlado para incorporar capacidades adicionales cuando sean necesarias.
3. Verificación de integridad en toda descarga.
4. Instalación por usuario y sin privilegios administrativos.
5. Contratos estables entre componentes, independientes del lenguaje que los implemente.
6. Una ruta de migración a Rust que permita sustituir piezas sin detener el desarrollo.

### 2.3. Objetivos

- Ejecución autónoma en Windows y Ubuntu.
- Cero dependencia de instalaciones globales de Python.
- GitHub CLI opcional y nunca imprescindible.
- Descargas verificadas y autorizadas por el usuario.
- Separación entre dominio, aplicación e infraestructura.
- Portabilidad progresiva a Rust.
- Documentación y pruebas de cada uno de los puntos anteriores.

---

## 3. Análisis de alternativas y decisiones

### 3.1. Alternativas consideradas

#### Alternativa A: utilizar el Python instalado en el sistema

El programa se ejecutaría con el intérprete disponible en el equipo y con las dependencias que el usuario hubiera instalado.

**Ventajas:** menor tamaño de distribución; sin runtime que mantener.

**Inconvenientes:** versión e instalación impredecibles; necesidad de instalar dependencias; conflictos; permisos; diferencias entre plataformas; menor reproducibilidad.

**Resultado:** descartada. Contradice el requisito de funcionamiento autónomo.

#### Alternativa B: distribución congelada en un único ejecutable

El programa se empaquetaría con herramientas de congelado que integran el intérprete y las dependencias en un solo binario.

**Ventajas:** el usuario no instala nada; ejecutable único.

**Inconvenientes:** arranque más lento; tamaño elevado; dificultad para actualizar componentes por separado; complicaciones con extensiones nativas y con la firma de los binarios; el contenido del paquete es menos inspeccionable.

**Resultado:** no se selecciona como estrategia principal, aunque puede utilizarse para algún empaquetado concreto si se justifica.

#### Alternativa C: CPython embebido y dependencias preparadas en construcción

El programa se distribuye con un runtime CPython privado (distribución embebible en Windows y build portátil en Ubuntu) y con las dependencias ya incorporadas durante la construcción.

**Ventajas:** autonomía real; versiones controladas; aislamiento respecto del sistema; actualizaciones del runtime y de las dependencias bajo control del proyecto; permite conservar la inspeccionabilidad de los archivos.

**Inconvenientes:** mayor tamaño; responsabilidad de mantener y actualizar el runtime; necesidad de preparar dependencias nativas para cada plataforma; complejidad del proceso de empaquetado.

**Resultado:** alternativa seleccionada.

#### Alternativa D: implementar directamente en Rust

El proyecto empezaría en Rust y se evitaría la migración posterior.

**Ventajas:** binario nativo, sin runtime; rendimiento; menor superficie de dependencias.

**Inconvenientes:** mayor coste inicial de desarrollo; ecosistema y velocidad de iteración distintos; el propietario ha indicado que las primeras versiones se harán en Python.

**Resultado:** pospuesta, no descartada. Rust sigue siendo el objetivo a medio plazo.

#### Alternativa E: intérprete propio u otro lenguaje intermedio

**Resultado:** descartada por coste y riesgo.

### 3.2. Decisiones aprobadas

| Elemento | Decisión | Estado |
|---|---|---|
| Lenguaje de las primeras versiones | Python (CPython) | Aprobado |
| Runtime | CPython privado y embebido, distribuido con el programa | Aprobado |
| Dependencia del Python del sistema | Ninguna | Aprobado |
| Dependencias de ejecución | Preparadas durante la construcción; sin `pip` en tiempo de ejecución | Aprobado |
| GitHub CLI (`gh`) | Opcional; descarga e instalación verificadas bajo consentimiento | Aprobado |
| Capacidades adicionales | Descarga e instalación verificadas cuando sean necesarias | Aprobado |
| Instalación | Por usuario por defecto; sin privilegios administrativos | Aprobado |
| Migración futura | Rust como objetivo, sin reescritura del dominio | Aprobado como objetivo |
| Contratos entre componentes | Datos y procesos, no objetos del lenguaje | Propuesta técnica derivada |

### 3.3. Justificación

Python permite avanzar con rapidez en la definición del dominio y de los flujos de autenticación. El runtime embebido elimina la dependencia del sistema y hace que la experiencia de instalación sea predecible.

La preparación de dependencias en construcción evita ejecutar `pip` en el equipo del usuario, reduce la superficie de ataque y permite verificar lo que se distribuye.

GitHub CLI sigue siendo opcional porque las operaciones fundamentales se realizan contra la API oficial de GitHub, tal como establece el ADR-0001.

Rust se pospone porque el propietario ha decidido priorizar la validación funcional. Mantener contratos estables desde el principio evita que esa decisión se convierta en deuda técnica.

---

## 4. Funcionamiento interno

> Esta sección describe el comportamiento previsto. No existe implementación.

### 4.1. Estructura del runtime

El runtime se instalará dentro del directorio local del proyecto, excluido del control de versiones:

```text
runtime/
└── python/
    └── <version>/
        ├── python.exe        (Windows) o bin/python3 (Ubuntu)
        ├── lib/
        └── manifest.json
```

El manifiesto del runtime registra la versión, la plataforma, la arquitectura y el resumen criptográfico de los archivos distribuidos.

### 4.2. Arranque

1. El ejecutable de lanzamiento comprueba que el runtime existe y que su manifiesto coincide con lo distribuido.
2. Si el runtime no está presente o no supera la comprobación, el programa se detiene con un error controlado y no intenta usar el Python del sistema.
3. El lanzador inicia el intérprete privado con el directorio de trabajo y las rutas del proyecto.
4. El intérprete no carga paquetes del sistema: su ruta de búsqueda se limita al runtime y a las dependencias empaquetadas.

En Windows, la distribución embebible oficial no incluye `pip`, no admite `venv` y desactiva la importación de `site` por defecto. Las dependencias se incorporan durante la construcción y la configuración de rutas se fija en el archivo `.pth` del runtime.

En Ubuntu se utilizará una compilación portátil de CPython compatible con la línea base de glibc que se fije en el empaquetado. El método concreto de obtención o compilación queda pendiente de evaluación y se documentará antes de generar el primer paquete.

### 4.3. Dependencias

- Las dependencias de ejecución se resuelven en la construcción, no en el equipo del usuario.
- Cada dependencia debe tener una licencia compatible y una versión fijada.
- Las dependencias con extensiones nativas requieren artefactos para Windows y para Ubuntu.
- El programa no ejecutará `pip install` durante su funcionamiento normal.
- La lista de dependencias se documentará y se revisará con cada actualización.

### 4.4. Gestor de capacidades

El programa podrá incorporar capacidades adicionales, entendidas como herramientas o componentes externos que no forman parte del núcleo.

Propuesta de funcionamiento:

1. El programa consulta el catálogo de capacidades conocidas incluidas en su propia versión.
2. Determina qué capacidades son necesarias para la operación solicitada.
3. Distingue entre capacidades obligatorias y opcionales.
4. Solicita consentimiento explícito antes de descargar o instalar.
5. Descarga desde la fuente oficial mediante HTTPS.
6. Verifica integridad y, cuando exista, firma.
7. Instala en el ámbito de usuario, en un directorio preparado y con cambio atómico.
8. Registra la versión, el origen y el resultado de la verificación.
9. Permite desinstalar y revertir a una versión anterior.

El catálogo no se descarga de forma dinámica en las primeras versiones: viaja con el programa. Así se evita que un servidor comprometido introduzca capacidades no previstas.

### 4.5. GitHub CLI opcional

- El programa detecta si `gh` está instalada y qué versión ofrece.
- Si no está instalada y una funcionalidad la requiere o el usuario la solicita, se ofrece su instalación.
- La instalación se realiza por usuario y con verificación de integridad.
- Nunca se inicia sesión personal ni se modifican credenciales de GitHub CLI sin consentimiento.
- Si `gh` ya está instalada globalmente, el programa puede utilizarla sin modificarla.
- La ausencia de `gh` no impide las funciones principales.

### 4.6. Contratos para la portabilidad

Para que Rust pueda sustituir componentes sin reescribir el resto:

- El dominio no realizará operaciones de entrada y salida ni dependerá de bibliotecas de Python.
- Los adaptadores se definirán por comportamiento observable (entradas, salidas, errores), no por herencia de clases concretas.
- El intercambio de datos entre procesos utilizará JSON con esquema versionado.
- No se utilizarán formatos propios de Python, como `pickle`, en ninguna frontera del sistema.
- Los códigos de salida, los mensajes de error y el formato de la interfaz serán parte del contrato.
- La suite de conformidad se ejecutará contra la implementación que exista, sea Python o Rust.

### 4.7. Diagrama de arranque

```mermaid
flowchart TD
    A["Lanzador del programa"] --> B{"¿Runtime privado presente y verificado?"}
    B -->|"Sí"| C["Iniciar el intérprete privado"]
    B -->|"No"| D{"¿Runtime incluido en la distribución?"}
    D -->|"Sí"| E["Instalar runtime en el directorio de usuario"]
    E --> C
    D -->|"No"| F["Error controlado: entorno incompleto"]
    C --> G["Cargar configuración y capacidades"]
    G --> H{"¿Capacidad opcional necesaria?"}
    H -->|"Sí"| I["Solicitar consentimiento y verificar descarga"]
    H -->|"No"| J["Ejecutar la operación solicitada"]
    I --> J
```

---

## 5. Algoritmos y lógica de decisión

### 5.1. Selección del runtime

1. Comprobar la plataforma y la arquitectura.
2. Comprobar la existencia del runtime en el directorio local.
3. Verificar el manifiesto y los resúmenes criptográficos.
4. Comprobar que el intérprete se inicia y que la versión coincide.
5. Si no supera la comprobación, reinstalar desde el artefacto incluido en la distribución.
6. Si el artefacto no está disponible o no verifica, detener la ejecución con un error que indique la causa.

El runtime no se descarga en tiempo de ejecución en las primeras versiones: viaja con el programa. Esta regla reduce la superficie de ataque y se revisará si el tamaño de la distribución lo exige.

### 5.2. Resolución de capacidades

Criterios, en orden:

1. Necesidad real de la capacidad para la operación solicitada.
2. Carácter obligatorio u opcional.
3. Existencia de una versión compatible ya instalada.
4. Consentimiento del usuario.
5. Verificación de integridad.
6. Instalación por usuario.

Reglas:

- Sin consentimiento no se descarga nada.
- Una capacidad opcional ausente no bloquea las funciones principales.
- Una capacidad obligatoria ausente bloquea solo la operación que la requiere.
- Toda instalación fallida debe dejar el sistema como estaba.

### 5.3. Verificación de integridad

- Fuente oficial y conexión HTTPS.
- Versión fijada en el catálogo del programa.
- Comparación del resumen criptográfico publicado por el proveedor.
- Verificación de firma cuando el proveedor la ofrezca.
- Rechazo si falta el resumen, no coincide o el artefacto no corresponde a la plataforma.
- Registro del resultado sin incluir credenciales.

### 5.4. Detección e instalación de GitHub CLI

| Situación | Comportamiento propuesto |
|---|---|
| No instalada y no necesaria | No se hace nada |
| No instalada y necesaria | Se informa y se ofrece la instalación |
| Instalada y compatible | Se utiliza sin modificarla |
| Instalada y no compatible | Se informa y se ofrece una versión compatible por usuario |
| Instalación rechazada por el usuario | Se continúa sin `gh` o se detiene solo la operación que lo exigía |

### 5.5. Casos especiales

| Caso | Comportamiento propuesto |
|---|---|
| Sin conectividad | Error controlado; no se descarga nada |
| Proxy corporativo | Uso de la configuración de red del entorno |
| Runtime corrupto | Reinstalación desde el artefacto distribuido |
| Artefacto corrupto | Rechazo y registro del incidente |
| Espacio insuficiente | Error previo a la descarga |
| Usuario sin permisos de escritura | Error que indica el directorio afectado |
| `gh` instalada por el sistema | Uso sin modificaciones |
| Plataforma no soportada | Detención con mensaje explícito |

### 5.6. Limitaciones conocidas

- Ningún paso está implementado ni probado.
- El tamaño del runtime y de las dependencias condiciona la distribución.
- La disponibilidad de compilaciones portátiles de CPython para Ubuntu depende de la línea base de glibc.
- La migración a Rust exige mantener dos implementaciones durante la transición.

---

## 6. Elección tecnológica

### 6.1. Python

- Lenguaje de las primeras versiones.
- Versión verificada en el entorno de desarrollo actual: Python 3.12.10.
- La versión exacta que se distribuirá se fijará en el ADR de empaquetado.
- Se evitarán dependencias que no puedan empaquetarse en ambas plataformas.

### 6.2. Windows

- Base: distribución embebible oficial de CPython.
- No incluye `pip` ni `venv`; las dependencias se incorporan en construcción.
- La configuración de rutas se realiza mediante el archivo `.pth`.

### 6.3. Ubuntu

- Base: compilación portátil de CPython con línea base de glibc compatible con las versiones objetivo.
- Opciones a evaluar: compilación propia estática o una distribución portátil mantenida.
- No se modificará el Python del sistema.

### 6.4. Dependencias previstas

- Firma de JWT: se evaluará el uso de una biblioteca criptográfica con extensiones nativas frente a alternativas empaquetables.
- Cliente HTTP: se valorará la biblioteca estándar antes de incorporar dependencias externas.
- El objetivo es mantener el número de dependencias lo más bajo posible.

### 6.5. Reglas de portabilidad a Rust

1. El dominio será independiente de Python: sin entrada y salida, sin acceso a red y sin tipos específicos del intérprete.
2. Los puertos se definirán por comportamiento y datos, no por clases heredadas.
3. Las fronteras entre procesos usarán JSON con esquema versionado.
4. No se usarán `pickle`, `eval`, importaciones dinámicas ni metaprogramación en el núcleo.
5. Los códigos de salida y los mensajes serán estables y documentados.
6. Habrá una suite de conformidad independiente del lenguaje, ejecutable contra cualquier implementación.
7. El empaquetado separará runtime y aplicación para poder sustituir piezas de forma aislada.
8. La configuración usará formatos neutros (JSON o TOML), nunca estructuras serializadas de Python.
9. Cada módulo nuevo deberá indicar qué parte del contrato implementa y cómo se verificará en Rust.
10. La migración será progresiva: primero los adaptadores, después los servicios y, por último, el núcleo, manteniendo siempre el mismo contrato observable.

### 6.6. Alternativas tecnológicas

| Alternativa | Estado |
|---|---|
| Python del sistema | Descartada |
| Ejecutable congelado | No seleccionada como estrategia principal |
| CPython embebido y dependencias en construcción | Seleccionada |
| Implementación directa en Rust | Pospuesta |
| Intérprete propio | Descartada |

---

## 7. Seguridad, rendimiento y mantenimiento

### 7.1. Seguridad

Riesgos:

- Cadena de suministro del runtime y de las dependencias.
- Artefactos descargados manipulados.
- Instalación silenciosa de componentes no previstos.
- Exposición de credenciales en registros.
- Elevación de privilegios innecesaria.

Controles:

- Runtime y dependencias preparados en construcción y verificados por resumen.
- Catálogo de capacidades fijo en la versión del programa.
- Consentimiento explícito antes de instalar.
- Instalación por usuario y cambio atómico.
- Licencias compatibles verificadas.
- Registro de origen y resultado de la verificación, sin credenciales.

### 7.2. Rendimiento

- El arranque incluye la comprobación del runtime; debe mantenerse por debajo de un umbral razonable que se medirá al implementar.
- El tamaño de la distribución aumenta respecto de una instalación del sistema.
- La actualización del runtime puede ser independiente de la actualización de la aplicación.

No existen mediciones porque no hay implementación.

### 7.3. Mantenimiento

- Actualizaciones de seguridad de CPython y de las dependencias.
- Revisión de compatibilidad con las versiones de Ubuntu objetivo.
- Mantenimiento del catálogo de capacidades.
- Riesgo de divergencia entre la implementación Python y la futura implementación Rust.
- Necesidad de retirar el runtime embebido cuando la migración se complete.

### 7.4. Deuda técnica asumida

- Doble mantenimiento durante la transición a Rust.
- Complejidad del empaquetado multiplataforma.
- Dependencia de compilaciones portátiles de CPython para Ubuntu.

---

## 8. Integración y pruebas

### 8.1. Integración

Este ADR desarrolla el ADR-0001 en lo relativo al runtime y añade el requisito de portabilidad. La preparación del entorno se convierte en una fase previa obligatoria del arranque.

### 8.2. Pruebas propuestas

| Tipo | Objetivo | Estado |
|---|---|---|
| Unitaria | Verificación de manifiestos y resúmenes con datos ficticios | Pendiente |
| Unitaria | Resolución de capacidades con catálogos simulados | Pendiente |
| Integración | Arranque con runtime embebido en Windows | Pendiente |
| Integración | Arranque con runtime portátil en Ubuntu | Pendiente |
| Integración | Instalación y uso opcional de `gh` | Pendiente |
| Seguridad | Rechazo de artefactos sin resumen o con resumen distinto | Pendiente |
| Conformidad | Suite independiente del lenguaje para la futura migración a Rust | Pendiente |
| Compatibilidad | Ejecución en las versiones de Ubuntu objetivo | Pendiente |

### 8.3. Resultados obtenidos

Ninguna prueba de este ADR se ha ejecutado. El repositorio no contiene todavía código de runtime ni de instalación. El comando `python -m unittest discover -s tests -v` devuelve 0 pruebas, según se registra en `docs/PRUEBAS/estrategia_pruebas.md`.

### 8.4. Condiciones de error contempladas

Las recogidas en la sección 5.5. Ninguna está verificada.

### 8.5. Pendiente de verificar

- Arranque real del runtime embebido en Windows.
- Compatibilidad del build portátil con la línea base de glibc.
- Empaquetado de dependencias con extensiones nativas.
- Comportamiento de la instalación por usuario en equipos restringidos.
- Impacto del tamaño de la distribución.

---

## 9. Historial de cambios y evolución

| Versión | Fecha | Cambio realizado | Motivo | Impacto |
|---|---|---|---|---|
| 0.1 | 2026-12-02 | Creación del ADR con la decisión de lenguaje, runtime y portabilidad | Registrar la decisión del propietario | Base para el empaquetado y la arquitectura |

---

## 10. Referencias y trazabilidad

- **Decisiones relacionadas (ADR):** [ADR-0001 — Gestión de dependencias y aislamiento del entorno](ADR-0001-gestion-dependencias.md); ADR de empaquetado (pendiente); ADR de almacenamiento seguro (pendiente).
- **Módulos relacionados:** `src/github_token_manager/` (solo declaración del paquete).
- **Algoritmos relacionados:** `docs/ALGORITMOS/` (sin documentación todavía).
- **Tests relacionados:** [Estrategia de pruebas](../PRUEBAS/estrategia_pruebas.md).
- **Ideas relacionadas:** `docs/IDEAS/` (sin fichas todavía).

### Documentos de referencia

- [README del proyecto](../../README.md)
- [Arquitectura general](../../UNIVERSALES/arquitectura.md)
- [Índice de documentación](../README.md)
- [Plantilla de ficha técnica](../PLANTILLAS/FICHA_TECNICA.md)
