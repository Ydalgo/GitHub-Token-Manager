# AREAS — Catálogo del marco de proceso de desarrollo

## 1. Modelo de dimensiones

El marco se estructura sobre tres dimensiones:

| Dimensión | Qué establece |
|---|---|
| Estática | Qué debe existir, cómo debe diseñarse y qué requisitos deben cumplirse. |
| Dinámica | Cómo se implementa, ejecuta, utiliza y mantiene. |
| Verificación | Cómo se demuestra que se cumplen las normas. |

Ejemplo: seguridad — estática (requisitos de cifrado), dinámica (implementación de autenticación), verificación (auditorías y pruebas).

## 2. Seis bloques del catálogo

### I. Fundamentos y diseño

- Requisitos y especificaciones (funcionales, no funcionales, restricciones).
- Arquitectura.
- Modularidad y escalabilidad.
- Diseño de software y UX/UI.
- Accesibilidad.

### II. Ingeniería y construcción

- Código, calidad y patrones.
- Gestión de datos.
- Bases de datos.
- APIs e interoperabilidad.
- Integración de sistemas.
- Dependencias y componentes.
- Compilación.

### III. Seguridad y cumplimiento

- Seguridad y protección de datos.
- Ciberseguridad y privacidad.
- Criptografía postcuántica (almacenamiento y transmisión).
- Normativa europea y española, IA europea, documentación oficial exigible.

### IV. Operación e infraestructura

- Observabilidad y monitorización.
- Disponibilidad y resiliencia.
- Copias de seguridad y recuperación.
- Instalación y distribución.
- Servidores, servicios, Docker, despliegue.

### V. Control y gobernanza

- Git y control de versiones.
- Licencias de software y estructura de repositorio.
- Documentación.
- Trazabilidad y replicación.
- Auditoría, pruebas y validación.
- Gestión de proyectos.
- Gestión de cambios y versiones.
- Ciclo de vida del software.

### VI. Inteligencia artificial y evolución

- Agentes de IA y generación de código.
- Guardrails y automatización.
- IA europea y española.
- Mantenimiento, compatibilidad y ciclo de vida.

## 3. Tres niveles de normas

1. **Normas universales**: obligatorias para todos los proyectos.
2. **Normas tecnológicas**: específicas de tecnologías (Python, Java, JavaScript, Docker, PostgreSQL, etc.).
3. **Normas del proyecto**: decisiones particulares de arquitectura, negocio, infraestructura y funcionamiento.

## 4. Facilitación mediante scripts

- Posibilidad de scripts en Python, usables por humanos o IAs, para aplicar las normas y reducir el gasto de tokens en la interpretación.

## 5. Aplicación en GitHub Token Manager

Este catálogo procede del estándar NORMA y se aplica con énfasis en:

- **Seguridad y cumplimiento (III):** el núcleo del proyecto es custodiar credenciales; cifrado en reposo, caducidad, cero secretos en salidas y criptografía postcuántica son requisitos permanentes ([UNIVERSALES/seguridad.md](UNIVERSALES/seguridad.md)).
- **Control y gobernanza (V):** DCO por persona, ramas y pull requests, auditorías `norma` en el CI ([UNIVERSALES/repositorio.md](UNIVERSALES/repositorio.md)).
- **IA y evolución (VI):** los agentes operan `git`/`gh` a través de `gtm exec` sin exponer credenciales, nunca firmando un CLA en nombre de nadie.
