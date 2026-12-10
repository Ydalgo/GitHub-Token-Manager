# Codigo - Normas universales

## Proposito
Establecer los criterios de calidad y estilo de codigo del proyecto, dentro del estandar universal.

## Contenido
- Arquitectura por capas: `domain`, `application`, `infrastructure` y `presentation` ([ADR-0003](../docs/DECISIONES/ADR-0003-arquitectura-modular.md)); la regla de dependencia se comprueba con prueba automatica.
- Layout `src/` sin instalar el paquete: se fija `PYTHONPATH=src` para ejecutar y probar (workflow `ci.yml`).
- Estilo mediante formateadores y analisis estatico cuando se incorporen.
- La deuda tecnica se registra en `docs/IDEAS/` y en los ADR afectados.

## Reglas
- El estilo se define con herramientas, no con opiniones.
- La presentacion (`presentation`) no contiene reglas de negocio; `domain` y `application` no importan de `infrastructure` ni de `presentation`.
- Cero secretos en el codigo, los registros, las salidas ni las excepciones: ningun token, JWT ni clave PEM se imprime ni se incluye en mensajes de error. Los fixtures de `tests/` son material falso de prueba.
- Nombres de ficheros y directorios en ASCII (`snake_case`); comentarios en espanol, orientados a explicar decisiones no evidentes.
- El analisis estatico y la suite forman parte de la verificacion de cambios ([PROCEDIMIENTOS/verificar-cambios.md](../PROCEDIMIENTOS/verificar-cambios.md)).

## Documentos relacionados
- [UNIVERSALES/arquitectura.md](arquitectura.md)
- [CHECKLIST.md](../CHECKLIST.md)
- [SIVP.md](../SIVP.md)
