# Documentación — GitHub Token Manager

## 1. Propósito

Este directorio contiene la documentación técnica y organizativa de GitHub Token Manager.

Su finalidad es conservar de forma estructurada la información necesaria para comprender, desarrollar, mantener y evolucionar el proyecto.

La documentación debe explicar no solamente qué hace cada componente, sino también:

- Qué problema resuelve.
- Por qué existe.
- Qué alternativas se han considerado.
- Qué decisiones se han tomado y por qué.
- Cómo funciona internamente.
- Qué algoritmos y criterios utiliza.
- Qué tecnologías y dependencias emplea.
- Qué limitaciones y riesgos presenta.
- Cómo se ha probado.
- Cómo ha evolucionado.

La documentación deberá mantenerse sincronizada con la implementación real. No se presentarán como implementadas funcionalidades que únicamente estén planificadas o propuestas.

## 2. Organización

La documentación se organiza en los siguientes directorios:

| Directorio | Finalidad |
|---|---|
| `PLANTILLAS/` | Plantillas oficiales para documentar componentes e ideas. |
| `DECISIONES/` | Decisiones arquitectónicas y técnicas del proyecto (ADR). |
| `MODULOS/` | Documentación funcional y técnica de los módulos implementados. |
| `ALGORITMOS/` | Descripción de algoritmos, procedimientos y criterios de decisión. |
| `IDEAS/` | Registro y seguimiento de propuestas de evolución. |
| `PRUEBAS/` | Estrategia, planificación, resultados y evidencias de pruebas. |
| `HISTORIAL/` | Historial documental y evolución del proyecto. |

Además, este directorio contiene documentos generales:

| Archivo | Contenido |
|---|---|
| `README.md` | Índice general de documentación. |
| `ROADMAP.md` | Plan de evolución por fases del proyecto. |

La arquitectura general del proyecto reside en [`UNIVERSALES/arquitectura.md`](../UNIVERSALES/arquitectura.md) (antes `ARQUITECTURA.md` en este directorio), conforme a las zonas del estándar NORMA adoptado.

## 3. Plantillas documentales

El proyecto utiliza plantillas comunes para mantener la coherencia y profundidad de la documentación.

### 3.1. Ficha técnica

Archivo: `PLANTILLAS/FICHA_TECNICA.md`

Se utilizará para documentar componentes, módulos, algoritmos, decisiones técnicas y otros elementos que requieran un análisis técnico completo.

La ficha contempla diez apartados:

1. Identificación del componente.
2. Problema y necesidad.
3. Análisis de alternativas y decisiones.
4. Funcionamiento interno.
5. Algoritmos y lógica de decisión.
6. Elección tecnológica.
7. Seguridad, rendimiento y mantenimiento.
8. Integración y pruebas.
9. Historial de cambios y evolución.
10. Referencias y trazabilidad.

La ficha incluye al final un resumen de conocimiento destinado a reconstruir la decisión años después sin depender de la memoria de quien la tomó.

### 3.2. Ficha de idea

Archivo: `PLANTILLAS/FICHA_IDEA.md`

Se utilizará para registrar propuestas, mejoras y posibles funcionalidades antes de decidir su desarrollo.

Contempla siete apartados:

1. Identificación de la idea.
2. Origen y motivación.
3. Descripción de la propuesta.
4. Beneficios esperados.
5. Riesgos, coste y dependencias.
6. Alternativas o enfoques posibles.
7. Criterio de activación o cierre.

La ficha conserva también el funcionamiento imaginado, las dudas pendientes y la decisión final, aunque la idea todavía no se vaya a desarrollar.

Las plantillas oficiales deberán utilizarse como referencia y no modificarse arbitrariamente.

## 4. Decisiones arquitectónicas

Directorio: `DECISIONES/`

Las decisiones arquitectónicas se documentarán mediante registros ADR (*Architecture Decision Records*).

Cada ADR deberá recoger:

- Contexto y problema que origina la decisión.
- Alternativas analizadas.
- Motivos de la decisión adoptada.
- Consecuencias técnicas y operativas.
- Limitaciones y riesgos.
- Estado de aprobación.
- Referencias relacionadas.

Las decisiones deberán conservar su trazabilidad.

Una decisión propuesta no se considerará aprobada hasta que haya sido revisada y aceptada expresamente.

Cuando una decisión aprobada cambie, se actualizará su documentación o se generará un nuevo ADR que explique la evolución.

## 5. Documentación de módulos

Directorio: `MODULOS/`

Cada módulo relevante deberá disponer de documentación técnica propia.

Se documentarán, según corresponda:

- Responsabilidad y finalidad.
- Problema que resuelve.
- Entradas y salidas.
- Funcionamiento interno.
- Dependencias.
- Interfaces y comunicaciones.
- Algoritmos utilizados.
- Gestión de errores.
- Seguridad.
- Pruebas.
- Limitaciones conocidas.

La documentación deberá reflejar el comportamiento real del código y no solamente su diseño inicial.

## 6. Algoritmos

Directorio: `ALGORITMOS/`

Se documentarán los algoritmos y procedimientos cuya comprensión sea importante para el mantenimiento o la seguridad del proyecto.

Se prestará especial atención a:

- Generación y firma de JWT.
- Obtención de tokens de instalación.
- Selección de repositorios.
- Aplicación de permisos.
- Gestión de caducidad y renovación.
- Validación de credenciales.
- Selección de dependencias.
- Procesos de seguridad y verificación.

Cada documentación deberá explicar los criterios utilizados, las alternativas consideradas y las implicaciones de su funcionamiento.

## 7. Gestión de ideas

Directorio: `IDEAS/`

Las ideas se clasificarán según su estado:

| Subdirectorio | Estado | Descripción |
|---|---|---|
| `PENDIENTES/` | Pendiente | Ideas registradas que todavía no se han evaluado. |
| `PLANIFICADAS/` | Planificada | Ideas evaluadas y aceptadas para un posible desarrollo futuro. |
| `EN_DESARROLLO/` | En desarrollo | Ideas cuya implementación está en curso. |
| `IMPLEMENTADAS/` | Implementada | Ideas desarrolladas e integradas en el proyecto. |
| `DESCARTADAS/` | Descartada | Ideas que se han decidido no desarrollar. |

Cada idea deberá contar con su correspondiente ficha.

Cuando una idea cambie de estado, se trasladará al directorio correspondiente, manteniendo su historial y referencias.

## 8. Pruebas

Directorio: `PRUEBAS/`

Este directorio recogerá la estrategia de pruebas y sus resultados.

Se documentarán:

- Objetivos de las pruebas.
- Tipos de pruebas.
- Casos de prueba.
- Entornos utilizados.
- Resultados obtenidos.
- Errores detectados.
- Evidencias relevantes.
- Limitaciones de cobertura.

Se distinguirá siempre entre pruebas planificadas, pruebas ejecutadas y pruebas superadas.

No se atribuirán resultados a pruebas que no se hayan ejecutado realmente.

## 9. Historial

Directorio: `HISTORIAL/`

Contendrá la documentación relacionada con la evolución del proyecto y de su documentación.

Se mantendrá la trazabilidad de los cambios relevantes, las modificaciones arquitectónicas y las revisiones documentales.

El historial técnico deberá ser coherente con el historial de versiones del repositorio.

## 10. Convenciones documentales

Todos los documentos del proyecto se redactarán en español.

Se aplicarán las siguientes convenciones:

- Nombres de directorios en MAYÚSCULAS ASCII.
- Nombres de archivos en `snake_case`, utilizando exclusivamente caracteres ASCII.
- Sin tildes, espacios ni caracteres especiales en nombres de archivos y directorios.
- Formato Markdown (`.md`) para la documentación.
- Enlaces relativos entre documentos del repositorio.
- Tablas cuando faciliten la comparación de información.
- Diagramas Mermaid cuando ayuden a explicar procesos o arquitectura.
- Identificadores únicos para decisiones, pruebas y componentes cuando sea necesario.

Se conservarán las convenciones internacionales reconocidas por GitHub, como `README.md`, `LICENSE`, `CHANGELOG.md` y el directorio `.github/`.

## 11. Actualización y mantenimiento

La documentación deberá actualizarse cuando se produzcan cambios que afecten a:

- Arquitectura.
- Funcionamiento de los módulos.
- Algoritmos.
- Dependencias.
- Seguridad.
- Interfaces.
- Pruebas.
- Decisiones técnicas.
- Limitaciones conocidas.

Antes de integrar cambios relevantes se comprobará:

1. Que la documentación coincide con la implementación.
2. Que los enlaces relativos apuntan a documentos existentes.
3. Que los nombres respetan las convenciones.
4. Que no se han incluido credenciales, secretos, registros o datos privados.
5. Que las decisiones importantes están documentadas.
6. Que los resultados de pruebas reflejan ejecuciones reales.

## 12. Criterio general

La documentación es parte integrante del proyecto y debe evolucionar junto con el código.

Su objetivo es que cualquier persona autorizada para trabajar en GitHub Token Manager pueda comprender su funcionamiento, conocer las razones de sus decisiones y continuar su desarrollo sin depender exclusivamente del conocimiento de quienes participaron inicialmente.

La prioridad será mantener una documentación clara, verificable, actualizada y técnicamente fiel al proyecto.
