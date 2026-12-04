# Guía de contribución — GitHub Token Manager

## 1. Introducción

Gracias por tu interés en contribuir a GitHub Token Manager.

Este documento establece las normas y procedimientos para colaborar en el proyecto, mantener la calidad del código, preservar la seguridad y garantizar la coherencia de la documentación.

El objetivo es que cualquier persona pueda comprender cómo contribuir y qué criterios debe respetar antes de proponer o incorporar cambios.

GitHub Token Manager es un proyecto de software libre distribuido bajo **licencia dual `EUPL-1.2 | AGPL-3.0-or-later`** (consulta [`LICENSING.md`](LICENSING.md) y [`NOTICE`](NOTICE)). Toda contribución debe certificarse bajo el **Developer Certificate of Origin v1.1** ([`DCO`](DCO)) firmando cada commit con `git commit -s` (`Signed-off-by: Nombre <correo>`).

## 2. Principios generales

Todas las contribuciones deberán respetar los siguientes principios:

- Seguridad desde el diseño (*Security by Design*).
- Principio de mínimo privilegio.
- Separación de responsabilidades.
- Modularidad y bajo acoplamiento.
- Código mantenible y comprensible.
- Compatibilidad multiplataforma.
- Ausencia de dependencias innecesarias.
- Documentación técnica y trazabilidad.
- Pruebas verificables.
- Respeto a la licencia del proyecto.

Se priorizarán las soluciones sencillas, seguras y justificadas técnicamente frente a implementaciones innecesariamente complejas.

## 3. Antes de contribuir

Antes de realizar cambios se recomienda:

1. Consultar el archivo `README.md`.
2. Revisar la documentación de `docs/`.
3. Consultar las decisiones arquitectónicas registradas en `docs/DECISIONES/`.
4. Comprobar si existe alguna idea o tarea relacionada en `docs/IDEAS/`.
5. Revisar las instrucciones de desarrollo de `AGENTS.md`.
6. Comprobar el estado actual del repositorio y la rama de trabajo.

No se deberán modificar decisiones arquitectónicas aprobadas sin revisar previamente sus implicaciones y documentar los cambios correspondientes.

## 4. Organización del código

El código fuente deberá mantenerse dentro de `src/`.

Las pruebas se ubicarán en `tests/`, separando las pruebas unitarias de las pruebas de integración.

Las herramientas auxiliares específicas de cada sistema operativo se mantendrán dentro de `herramientas/`.

Los recursos necesarios para el desarrollo se ubicarán en `recursos/`.

La documentación técnica se mantendrá en `docs/`.

Los directorios locales destinados a runtimes, binarios, datos y compilaciones no deberán incorporarse al control de versiones salvo que exista una justificación documentada y una decisión expresa.

## 5. Convenciones de código y nombres

Se deberán seguir las convenciones del lenguaje y de las herramientas que finalmente se seleccionen.

Como criterio general:

- Los nombres de archivos y directorios utilizarán caracteres ASCII.
- Se evitarán espacios, tildes y caracteres especiales.
- Se utilizará `snake_case` para nombres de archivos cuando corresponda.
- Los nombres de clases, funciones y variables deberán ser descriptivos.
- Se evitarán abreviaturas ambiguas.
- Las funciones deberán tener responsabilidades claras.
- Se evitará duplicar lógica.
- Los errores deberán gestionarse explícitamente.
- Se evitarán valores y configuraciones importantes dispersos por el código.

Las convenciones específicas del lenguaje se concretarán cuando se apruebe su elección.

## 6. Seguridad

La seguridad es un requisito obligatorio para cualquier contribución.

Se deberán respetar especialmente los siguientes criterios:

- No incorporar claves privadas, tokens, contraseñas ni credenciales al repositorio.
- No registrar secretos en logs o mensajes de error.
- No exponer credenciales en argumentos de procesos cuando existan alternativas más seguras.
- Validar las entradas externas.
- Aplicar el principio de mínimo privilegio.
- Evitar permisos innecesarios sobre repositorios.
- Verificar las descargas de dependencias.
- Utilizar fuentes oficiales y conexiones seguras.
- No ejecutar archivos externos sin validar su procedencia e integridad.
- Evitar operaciones destructivas sin autorización.
- No introducir mecanismos de telemetría o recopilación de información no documentados.

Cualquier vulnerabilidad o posible exposición de credenciales deberá comunicarse de forma responsable y no publicarse inicialmente como un problema explotable.

## 7. Dependencias

Las nuevas dependencias deberán justificarse antes de incorporarse.

Para cada dependencia relevante se deberá valorar:

- Necesidad funcional.
- Alternativas disponibles.
- Mantenimiento del proyecto.
- Licencia.
- Compatibilidad con Windows y Ubuntu.
- Superficie de ataque.
- Frecuencia de actualizaciones.
- Impacto sobre el tamaño de la distribución.
- Posibilidad de aislamiento.

No se añadirán dependencias únicamente por comodidad cuando la funcionalidad pueda resolverse razonablemente con componentes existentes.

La estrategia definitiva de gestión de dependencias se regirá por las decisiones arquitectónicas aprobadas.

## 8. Documentación

Toda modificación relevante deberá acompañarse de la documentación correspondiente.

Se utilizarán las plantillas oficiales:

- `docs/PLANTILLAS/FICHA_TECNICA.md`
- `docs/PLANTILLAS/FICHA_IDEA.md`

Se deberá documentar cuando corresponda:

- Nuevos módulos.
- Cambios en el funcionamiento interno.
- Nuevos algoritmos.
- Cambios de arquitectura.
- Nuevas dependencias.
- Modificaciones de seguridad.
- Nuevas funcionalidades.
- Limitaciones detectadas.
- Resultados de pruebas.

Las decisiones arquitectónicas relevantes se documentarán mediante ADR.

La documentación deberá describir el funcionamiento real del código y diferenciar claramente entre propuestas, funcionalidades planificadas e implementaciones terminadas.

## 9. Pruebas

Toda contribución deberá incluir las pruebas necesarias para comprobar su funcionamiento.

Se contemplan:

- Pruebas unitarias.
- Pruebas de integración.
- Pruebas de seguridad.
- Pruebas de compatibilidad.
- Pruebas de regresión.

Las pruebas deberán ejecutarse en los entornos correspondientes siempre que sea posible.

No se considerará válida una prueba simplemente porque esté escrita: deberá ejecutarse y registrarse su resultado.

El comando oficial de pruebas se encuentra definido en `AGENTS.md` y podrá cambiar cuando se determine el lenguaje y el sistema de pruebas definitivo.

## 10. Compatibilidad multiplataforma

Las contribuciones deberán tener en cuenta Windows y Ubuntu.

Se evitará introducir dependencias innecesarias de:

- Rutas específicas de un sistema operativo.
- Variables de entorno particulares.
- Ejecutables disponibles únicamente en una plataforma.
- Permisos exclusivos de administración.
- Comportamientos específicos de una terminal.

Cuando una funcionalidad requiera un tratamiento diferente por plataforma, deberá separarse y documentarse.

## 11. Git y flujo de trabajo

Se recomienda trabajar mediante ramas independientes para cada funcionalidad, corrección o modificación relevante.

Convención orientativa de nombres:

| Prefijo | Finalidad |
|---|---|
| `feature/` | Nuevas funcionalidades |
| `fix/` | Corrección de errores |
| `security/` | Cambios relacionados con seguridad |
| `docs/` | Modificaciones documentales |
| `refactor/` | Reestructuración interna |
| `test/` | Incorporación o modificación de pruebas |

Los mensajes de commit deberán ser descriptivos y permitir identificar claramente el cambio realizado.

Se recomienda seguir una convención similar a Conventional Commits:

- `feat:` nueva funcionalidad.
- `fix:` corrección.
- `docs:` documentación.
- `test:` pruebas.
- `refactor:` refactorización.
- `security:` mejora de seguridad.
- `build:` construcción o empaquetado.
- `chore:` tareas de mantenimiento.

Antes de realizar un commit se deberá comprobar:

1. Que los cambios son los esperados.
2. Que las pruebas correspondientes se han ejecutado.
3. Que no se han incluido secretos.
4. Que no existen archivos temporales o binarios innecesarios.
5. Que la documentación está actualizada.

## 12. Pull Requests

Las contribuciones al repositorio deberán presentarse mediante Pull Requests cuando se utilice un flujo de colaboración basado en ellas.

Cada Pull Request deberá explicar:

- Qué problema resuelve.
- Qué cambios incorpora.
- Por qué se ha elegido esa solución.
- Qué archivos o módulos modifica.
- Qué pruebas se han ejecutado.
- Qué resultados se han obtenido.
- Qué limitaciones o riesgos presenta.

Los cambios arquitectónicos importantes deberán enlazar los ADR correspondientes.

No se deberán presentar como superadas pruebas que no se hayan ejecutado.

## 13. Uso de agentes de programación

El proyecto pretende ser independiente de agentes de programación concretos.

Los agentes que participen en el desarrollo deberán respetar las instrucciones de `AGENTS.md`, la documentación técnica y las decisiones arquitectónicas aprobadas.

Se aplicarán los mismos criterios de seguridad, calidad, pruebas y trazabilidad que a las contribuciones humanas.

Los agentes no deberán:

- Inventar funcionalidades o resultados de pruebas.
- Modificar decisiones aprobadas sin autorización.
- Eliminar documentación o pruebas sin justificación.
- Incorporar credenciales reales.
- Ejecutar operaciones destructivas sin autorización.
- Realizar commits o publicaciones remotas sin autorización expresa del responsable del proyecto.

## 14. Licencia y propiedad intelectual

Las contribuciones deberán ser compatibles con la licencia dual del proyecto (`EUPL-1.2` o `AGPL-3.0-or-later`, consulta `LICENSING.md` y `DCO`).

No se incorporará código, documentación, imágenes o recursos de terceros sin comprobar previamente sus condiciones de uso y redistribución.

El colaborador será responsable de disponer de los derechos necesarios para aportar el material que incorpore.

## 15. Criterios de aceptación

Una contribución podrá considerarse apta para su integración cuando:

- Cumpla los objetivos definidos.
- Respete la arquitectura aprobada.
- No introduzca vulnerabilidades conocidas.
- Mantenga la compatibilidad prevista.
- Incluya las pruebas necesarias.
- Disponga de documentación actualizada.
- No incorpore secretos ni archivos locales.
- Respete las convenciones del proyecto.
- Supere la revisión correspondiente.

## 16. Créditos

Este proyecto ha contado con asistencia de ChatGPT (OpenAI) durante el diseño arquitectónico, la planificación técnica y la elaboración de documentación.

También ha contado con asistencia de DeepSeek durante la auditoría, el saneamiento y el completado de la documentación.

Las decisiones de diseño, implementación, revisión y mantenimiento corresponden a los responsables del proyecto.

---

**GitHub Token Manager**  
Software libre para la gestión centralizada y segura de credenciales temporales de GitHub.
