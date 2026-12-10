# ADR-0001 — Gestión de dependencias y aislamiento del entorno

## 1. Identificación del componente

| Campo | Valor |
|---|---|
| Identificador | ADR-0001 |
| Nombre | Gestión de dependencias y aislamiento del entorno |
| Proyecto | GitHub Token Manager |
| Tipo | Registro de decisión arquitectónica (ADR) |
| Versión del documento | 0.1 |
| Fecha de creación | 2026-12-02 |
| Estado | Propuesto |
| Ámbito | Instalación, dependencias, runtime y distribución |
| Plataformas objetivo | Windows y Ubuntu |

### 1.1. Resumen

Este documento establece la propuesta arquitectónica para gestionar las dependencias externas y el entorno de ejecución de GitHub Token Manager.

El objetivo es que el programa pueda instalarse y ejecutarse en Windows y Ubuntu de forma independiente, segura y controlada, evitando modificar innecesariamente la configuración global del sistema operativo.

Se propone un modelo de instalación por usuario como opción predeterminada, con posibilidad de instalación por sistema cuando el usuario lo solicite expresamente.

También se establece que GitHub CLI (`gh`) será una dependencia opcional y que, con Python confirmado como lenguaje principal por el ADR-0002, se utilizará un runtime privado y aislado.

---

## 2. Problema y necesidad

### 2.1. Problema

GitHub Token Manager necesita un entorno de ejecución y determinadas herramientas externas para ofrecer sus funcionalidades.

Una instalación convencional que dependa de las herramientas disponibles en el sistema puede provocar problemas:

- Diferencias entre versiones de dependencias instaladas.
- Conflictos con otros programas.
- Dependencia de configuraciones particulares del equipo.
- Necesidad de permisos administrativos.
- Diferencias entre Windows y Ubuntu.
- Dificultad para reproducir el entorno de ejecución.
- Riesgos derivados de descargar e instalar componentes externos sin verificar su procedencia e integridad.

Además, el proyecto debe evitar que su funcionamiento dependa de una instalación global de Python o de GitHub CLI.

### 2.2. Necesidad

Se necesita un sistema de gestión de dependencias que permita:

1. Detectar el sistema operativo y la arquitectura.
2. Identificar las dependencias necesarias para la funcionalidad solicitada.
3. Comprobar si existen componentes compatibles que puedan aprovecharse.
4. Descargar los componentes necesarios desde fuentes oficiales.
5. Verificar su autenticidad e integridad antes de utilizarlos.
6. Instalar los componentes de forma aislada.
7. Evitar modificaciones innecesarias en el sistema.
8. Comprobar que la instalación se ha realizado correctamente.
9. Facilitar futuras actualizaciones y tareas de mantenimiento.

### 2.3. Objetivos

- Compatibilidad con Windows y Ubuntu.
- Instalación sencilla y reproducible.
- Aislamiento de las dependencias propias del proyecto.
- Seguridad durante las descargas e instalaciones.
- Mínima intervención sobre el sistema operativo.
- Independencia de las instalaciones globales de herramientas.
- Posibilidad de ampliar las dependencias en futuras versiones.

---

## 3. Análisis de alternativas y decisiones

### 3.1. Alternativas consideradas

#### Alternativa A: utilizar exclusivamente las dependencias del sistema

El programa utilizaría las versiones de Python, GitHub CLI y demás herramientas que ya estuvieran instaladas en el equipo.

**Ventajas:**

- Menor tamaño de distribución.
- Menos componentes que mantener.
- Aprovechamiento de instalaciones existentes.

**Inconvenientes:**

- Dependencia de la configuración particular del equipo.
- Posibles incompatibilidades entre versiones.
- Necesidad de comprobar constantemente el entorno.
- Riesgo de conflictos con otros programas.
- Menor reproducibilidad.

**Resultado:** no se considera adecuada como estrategia única.

#### Alternativa B: incluir todas las dependencias en la distribución

El proyecto incorporaría todos los componentes necesarios dentro de su propia distribución.

**Ventajas:**

- Mayor independencia del sistema.
- Entorno más controlado.
- Menor dependencia de instalaciones previas.
- Mayor reproducibilidad.

**Inconvenientes:**

- Aumento del tamaño de la distribución.
- Responsabilidad de mantener y actualizar los componentes.
- Necesidad de generar paquetes específicos para cada plataforma y arquitectura.
- Posibles requisitos de bibliotecas del sistema operativo.

**Resultado:** alternativa válida para determinados componentes, pero no necesariamente para todas las herramientas externas.

#### Alternativa C: estrategia híbrida

El programa detectaría las dependencias disponibles, aprovecharía las instalaciones compatibles cuando proceda y mantendría aislados los componentes propios del proyecto.

Las dependencias adicionales se instalarían únicamente cuando fueran necesarias.

**Ventajas:**

- Equilibrio entre independencia y aprovechamiento del sistema.
- Menor impacto sobre el equipo.
- Posibilidad de instalaciones por usuario.
- Mayor flexibilidad para Windows y Ubuntu.
- Permite gestionar cada dependencia según sus características.

**Inconvenientes:**

- Mayor complejidad de implementación.
- Necesidad de mantener mecanismos de detección y validación.
- Diferencias de instalación entre plataformas.

**Resultado:** alternativa seleccionada como propuesta.

### 3.2. Decisiones y estado

| Elemento | Decisión | Estado |
|---|---|---|
| Estrategia de dependencias | Híbrida | Propuesta |
| Instalación predeterminada | Por usuario | Propuesta confirmada |
| Instalación por sistema | Alternativa explícita | Propuesta confirmada |
| GitHub CLI (`gh`) | Dependencia opcional | Propuesta confirmada |
| Runtime Python privado | Obligatorio | Aprobado mediante ADR-0002 |
| Plataformas | Windows y Ubuntu | Objetivo |
| Descargas | Fuentes oficiales y verificaciones de seguridad | Propuesta |
| Instalación global de Python | No utilizar como dependencia del proyecto | Aprobado mediante ADR-0002 |

### 3.3. Justificación de las decisiones

La estrategia híbrida permite evitar dos extremos: depender completamente de la configuración del usuario o distribuir indiscriminadamente todas las herramientas externas.

La instalación por usuario reduce la necesidad de privilegios administrativos y evita modificar la configuración de otros usuarios del equipo.

La instalación por sistema se mantendrá como alternativa para aquellos escenarios en los que resulte necesaria o sea solicitada expresamente.

GitHub CLI será opcional porque las operaciones fundamentales de GitHub Token Manager deben realizarse directamente mediante la API de GitHub.

La herramienta no debe depender de `gh` para crear JWT de GitHub Apps, solicitar tokens de instalación o gestionar los permisos y repositorios asociados.

---

## 4. Funcionamiento interno

### 4.1. Detección del entorno

Durante la preparación del entorno, el programa deberá identificar:

- Sistema operativo.
- Arquitectura del procesador.
- Versión del sistema operativo cuando sea relevante.
- Dependencias disponibles.
- Versiones de las dependencias detectadas.
- Compatibilidad de las dependencias con la versión del programa.

La detección permitirá seleccionar los componentes adecuados para cada plataforma.

### 4.2. Preparación del entorno

El proceso propuesto será:

1. Identificar el sistema operativo y la arquitectura.
2. Consultar las dependencias requeridas por la versión del programa.
3. Comprobar si existen instalaciones compatibles.
4. Determinar qué componentes deben descargarse.
5. Obtener los paquetes desde fuentes oficiales.
6. Verificar su procedencia e integridad.
7. Instalar los componentes en el ámbito correspondiente.
8. Comprobar que pueden ejecutarse.
9. Registrar las versiones instaladas.
10. Limpiar los archivos temporales.

### 4.3. Aislamiento

Los componentes propios del proyecto deberán mantenerse separados de las instalaciones globales del sistema.

Con Python confirmado como lenguaje principal por el [ADR-0002](ADR-0002-lenguaje-runtime-portabilidad.md):

- El proyecto utilizará un runtime privado.
- No dependerá del Python instalado globalmente.
- No modificará el Python del sistema.
- Las dependencias Python se mantendrán dentro del entorno privado.
- La preparación del runtime tendrá en cuenta el sistema operativo y la arquitectura.

En Windows se utilizará la distribución embebible oficial de Python.

Esta distribución no incorpora pip de la forma habitual, por lo que las dependencias deberán prepararse durante el proceso de construcción o empaquetado. No se presupone que puedan instalarse directamente en tiempo de ejecución.

En Ubuntu se deberá comprobar la compatibilidad con las bibliotecas del sistema y, especialmente, con los requisitos de la versión de glibc correspondiente.

### 4.4. Directorios locales

Los componentes descargados, runtimes privados y artefactos de instalación deberán ubicarse en directorios locales del proyecto o en ubicaciones de usuario adecuadas.

La estructura inicial contempla:

- `runtime/`: entornos de ejecución privados.
- `binarios/`: herramientas y ejecutables externos.
- `datos/`: información local y datos de funcionamiento.
- `compilaciones/`: resultados temporales de construcción y empaquetado.

Estos directorios estarán excluidos del control de versiones mediante `.gitignore`.

Su exclusión de Git no significa que deban excluirse de los paquetes de distribución. El proceso de empaquetado deberá incorporar los componentes necesarios para que el programa pueda ejecutarse de manera autónoma.

### 4.5. Gestión de GitHub CLI

GitHub CLI (`gh`) se tratará como una herramienta externa opcional.

El programa deberá:

- Detectar si está instalada.
- Comprobar su versión cuando una funcionalidad lo requiera.
- Permitir utilizarla si es compatible.
- Ofrecer su instalación cuando sea necesaria o solicitada.
- No exigirla para las funciones principales de GitHub Apps.

La autenticación de GitHub CLI mediante `gh auth` es independiente de las credenciales de una GitHub App.

No se deberán iniciar sesiones personales ni almacenar credenciales personales sin intervención expresa del usuario.

### 4.6. Diagrama del proceso

```mermaid
flowchart TD
    A[Inicio] --> B[Detectar sistema operativo y arquitectura]
    B --> C[Consultar dependencias necesarias]
    C --> D{¿Dependencias compatibles disponibles?}
    D -->|Sí| E[Validar versiones y compatibilidad]
    D -->|No| F[Seleccionar paquetes oficiales]
    E --> G{¿Entorno válido?}
    G -->|Sí| K[Preparar configuración]
    G -->|No| F
    F --> H[Descargar componentes]
    H --> I[Verificar procedencia e integridad]
    I --> J{¿Verificación correcta?}
    J -->|No| L[Rechazar paquete y registrar error]
    J -->|Sí| M[Instalar en entorno aislado]
    M --> N[Comprobar instalación]
    N --> K
    K --> O[Entorno preparado]
    L --> P[Finalizar con error controlado]
```

---

## 5. Algoritmos y lógica de decisión

> Contenido propuesto. No existe código que ejecute estos procedimientos.

### 5.1. Detección del entorno

Procedimiento propuesto:

1. Identificar el sistema operativo.
2. Identificar la arquitectura del procesador.
3. Determinar la versión del sistema operativo y, en Ubuntu, la versión de glibc disponible.
4. Detectar las dependencias externas presentes.
5. Registrar las versiones y rutas detectadas.

Reglas de decisión:

- Si la plataforma no está soportada, la preparación se detiene con un error controlado.
- Si la arquitectura no es compatible con los paquetes disponibles, se rechaza la instalación.
- Si no se puede determinar una versión requerida, la dependencia se considera no disponible.

### 5.2. Resolución de dependencias

Criterios, en este orden:

1. Carácter obligatorio u opcional de la dependencia.
2. Compatibilidad de versión con la requerida por el programa.
3. Aislamiento respecto de las instalaciones del sistema.
4. Disponibilidad en fuentes oficiales.
5. Posibilidad de verificar la integridad.

Reglas derivadas:

- Una dependencia obligatoria ausente bloquea únicamente la funcionalidad que la requiere, no necesariamente el programa completo.
- Una dependencia opcional ausente no impide las funciones principales.
- No se instala nada en directorios del sistema salvo petición expresa de instalación por sistema.

### 5.3. Verificación de integridad

Propuesta:

- Descarga exclusivamente mediante HTTPS desde dominios oficiales.
- Comparación del resumen criptográfico publicado por el proveedor.
- Verificación de firma cuando el proveedor la ofrezca.
- Rechazo del componente si falta el resumen o no coincide.
- Registro del resultado de la verificación sin incluir credenciales.

El algoritmo de resumen concreto y la fuente de los valores de referencia se fijarán durante la implementación y se documentarán en `docs/ALGORITMOS/`.

### 5.4. Selección del runtime

Condicionado a que se confirme Python como lenguaje principal:

- **Windows:** se estudiará la distribución embebible oficial como base. Como no incorpora `pip` de la forma habitual, las dependencias se prepararán durante la construcción o el empaquetado.
- **Ubuntu:** se comprobará la compatibilidad con la versión de glibc disponible y no se modificará el Python del sistema.

### 5.5. Casos especiales y limitaciones

| Caso | Comportamiento propuesto |
|---|---|
| Sin conectividad | Error controlado; no se instala ningún componente |
| Proxy corporativo | Uso de la configuración de red del entorno, documentado |
| Espacio en disco insuficiente | Error previo a la descarga |
| Resumen criptográfico distinto | Rechazo del paquete y registro del incidente |
| Permisos insuficientes | Error que explica el ámbito requerido |
| Versión incompatible | Rechazo y propuesta de alternativa |

Limitaciones conocidas: el procedimiento no está implementado ni probado. La verificación de integridad depende de que los proveedores publiquen resúmenes o firmas.

---

## 6. Elección tecnológica

### 6.1. Lenguaje de programación

Resuelta por el [ADR-0002](ADR-0002-lenguaje-runtime-portabilidad.md): Python con runtime CPython embebido y migración posterior prevista a Rust. El repositorio contiene el esqueleto del paquete (versión `0.1.0`) y no declara dependencias externas.

### 6.2. Herramientas de preparación

- `herramientas/windows/`: reservado para los scripts de preparación en Windows. Actualmente solo contiene `.gitkeep`.
- `herramientas/ubuntu/`: reservado para los scripts de preparación en Ubuntu. Actualmente solo contiene `.gitkeep`.

### 6.3. Alternativas tecnológicas valoradas

| Alternativa | Resultado |
|---|---|
| Dependencias exclusivamente del sistema | Descartada como estrategia única |
| Distribución con todas las dependencias | Válida para componentes concretos |
| Estrategia híbrida | Propuesta seleccionada |

### 6.4. Justificación técnica

No procede todavía: al no haberse aprobado un lenguaje, no existen comparaciones de rendimiento, consumo o ecosistema que puedan respaldarse con datos reales.

### 6.5. Tecnología diferente al resto del proyecto

No aplica en el estado actual.

---

## 7. Seguridad, rendimiento y mantenimiento

### 7.1. Seguridad

Riesgos identificados:

- Cadena de suministro: un paquete manipulado podría ejecutarse con los permisos del usuario.
- Privilegios excesivos durante la instalación.
- Exposición de credenciales en registros o mensajes de error.
- Uso de dependencias abandonadas o sin mantenimiento.

Controles propuestos:

- Descarga desde fuentes oficiales y verificación de integridad.
- Instalación por usuario como opción predeterminada.
- Registro de errores sin credenciales.
- Revisión periódica de las dependencias declaradas.
- Permisos restrictivos para los archivos que contengan credenciales, que se detallarán en el ADR de almacenamiento seguro.

### 7.2. Rendimiento

La preparación del entorno es una operación puntual. Se propone reutilizar los componentes ya instalados y evitar descargas repetidas. No existen mediciones porque no hay implementación.

### 7.3. Escalabilidad

La herramienta es local y no requiere escalado horizontal. El número de dependencias puede crecer; el modelo debe admitir nuevas entradas sin rediseño.

### 7.4. Mantenimiento

- Actualizaciones controladas de las dependencias.
- Detección de versiones obsoletas.
- Limpieza de archivos temporales.
- Documentación sincronizada con las dependencias reales.

### 7.5. Deuda técnica conocida

No hay deuda técnica registrada porque no existe código que la genere. Los riesgos descritos son de diseño y deberán revisarse al implementar.

---

## 8. Integración y pruebas

### 8.1. Integración

La preparación del entorno se sitúa antes de la ejecución del gestor y de su runtime privado. Las interfaces concretas entre la preparación y el resto del programa están pendientes de definición.

### 8.2. Pruebas propuestas

| Tipo | Objetivo | Estado |
|---|---|---|
| Unitaria | Detección de sistema operativo y arquitectura con datos simulados | Pendiente |
| Unitaria | Verificación de integridad con resúmenes ficticios | Pendiente |
| Integración | Instalación en una máquina Windows limpia | Pendiente |
| Integración | Instalación en Ubuntu con la versión mínima de glibc | Pendiente |
| Seguridad | Ausencia de credenciales en registros y mensajes | Pendiente |

### 8.3. Resultados obtenidos

No se ha ejecutado ninguna prueba de este ADR. El comando `python -m unittest discover -s tests -v` devuelve 0 pruebas (código de salida 5), según se registra en `docs/PRUEBAS/estrategia_pruebas.md`.

### 8.4. Condiciones de error contempladas

Las recogidas en la sección 5.5. Ninguna está verificada.

### 8.5. Pendiente de verificar

- Funcionamiento real de la detección en Windows y Ubuntu.
- Comportamiento de la distribución embebible de Python con las dependencias del proyecto.
- Compatibilidad de glibc en las versiones de Ubuntu objetivo.

---

## 9. Historial de cambios y evolución

| Versión | Fecha | Cambio realizado | Motivo | Impacto |
|---|---|---|---|---|
| 0.1 | 2026-12-02 | Creación del ADR con las secciones 1 a 4 | Documentar la propuesta inicial | Trazabilidad inicial |
| 0.2 | 2026-12-02 | Completadas las secciones 5 a 10 y cerrado el diagrama | Cumplir la plantilla de diez apartados | Documento completo; las decisiones no cambian |
| 0.3 | 2026-12-02 | Estados y referencias actualizados tras el ADR-0002 | Reflejar la decisión de lenguaje y runtime | El runtime deja de ser condicional; el resto del ADR no cambia |

---

## 10. Referencias y trazabilidad

- **Decisiones relacionadas (ADR):** [ADR-0002 — Lenguaje, runtime embebido y portabilidad](ADR-0002-lenguaje-runtime-portabilidad.md); ADR de almacenamiento seguro (pendiente).
- **Módulos relacionados:** `src/github_token_manager/` (solo declaración del paquete).
- **Algoritmos relacionados:** `docs/ALGORITMOS/` (sin documentación todavía).
- **Tests relacionados:** [Estrategia de pruebas](../PRUEBAS/estrategia_pruebas.md).
- **Ideas relacionadas:** `docs/IDEAS/` (sin fichas todavía).

### Documentos de referencia

- [README del proyecto](../../README.md)
- [Arquitectura general](../../UNIVERSALES/arquitectura.md)
- [Índice de documentación](../README.md)
- [Plantilla de ficha técnica](../PLANTILLAS/FICHA_TECNICA.md)
