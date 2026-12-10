# Arquitectura de GitHub Token Manager

**Proyecto:** GitHub Token Manager  
**Documento:** Arquitectura general  
**Versión del documento:** 0.1  
**Fecha:** 2026-12-02  
**Estado:** Propuesta inicial  
**Plataformas objetivo:** Windows y Ubuntu

---

> **Ubicación actual (2026-12-10):** `UNIVERSALES/arquitectura.md` (antes `docs/ARQUITECTURA.md`), conforme a la adopción del estándar NORMA.

## 1. Propósito

Este documento describe la arquitectura general propuesta para GitHub Token Manager.

Su finalidad es establecer una organización técnica que permita desarrollar una aplicación multiplataforma para gestionar credenciales de GitHub Apps, generar tokens temporales de instalación y controlar el acceso a repositorios de GitHub.

La arquitectura deberá priorizar:

- Seguridad de las credenciales.
- Aislamiento del entorno de ejecución.
- Independencia de herramientas externas.
- Modularidad y separación de responsabilidades.
- Facilidad de mantenimiento y ampliación.
- Compatibilidad entre Windows y Ubuntu.
- Trazabilidad de las decisiones técnicas.

Este documento representa una propuesta arquitectónica inicial. No debe interpretarse como descripción de componentes ya implementados.

---

## 2. Objetivos arquitectónicos

La arquitectura deberá cumplir los siguientes objetivos:

1. Gestionar GitHub Apps sin depender obligatoriamente de GitHub CLI.
2. Generar tokens temporales de instalación mediante la API oficial de GitHub.
3. Permitir seleccionar dinámicamente repositorios y permisos.
4. Controlar el ciclo de vida de los tokens gestionados por la aplicación.
5. Evitar la exposición innecesaria de claves privadas y credenciales.
6. Mantener el entorno de ejecución independiente de las instalaciones globales del sistema.
7. Separar la lógica de negocio de la interfaz y de las particularidades de cada sistema operativo.
8. Permitir la integración con diferentes agentes de programación.
9. Facilitar las pruebas automatizadas.
10. Permitir incorporar nuevos proveedores o mecanismos de autenticación en el futuro cuando tenga sentido.

---

## 3. Principios de diseño

### 3.1. Seguridad por diseño

La seguridad deberá formar parte de todas las decisiones arquitectónicas.

Se aplicarán, entre otros, los siguientes criterios:

- No almacenar secretos en el repositorio.
- No registrar claves privadas ni tokens completos en los logs.
- Reducir el tiempo de exposición de las credenciales.
- Aplicar el principio de mínimo privilegio.
- Verificar la autenticidad e integridad de los componentes descargados.
- Separar los datos sensibles de la configuración ordinaria.
- Evitar que los agentes externos accedan directamente a las claves privadas.

### 3.2. Separación de responsabilidades

Cada componente deberá tener una responsabilidad concreta.

La lógica de autenticación no deberá depender de la interfaz gráfica, y la gestión de procesos del sistema operativo no deberá mezclarse con la lógica de negocio.

### 3.3. Independencia del sistema operativo

La lógica principal deberá funcionar de la misma manera en Windows y Ubuntu.

Las diferencias específicas de cada plataforma se resolverán mediante componentes de infraestructura y adaptadores.

### 3.4. Independencia de herramientas externas

El funcionamiento principal no deberá depender de GitHub CLI ni de un agente de programación determinado.

Las herramientas externas podrán utilizarse como integraciones opcionales.

### 3.5. Trazabilidad

Las decisiones arquitectónicas importantes deberán documentarse mediante ADR.

Los cambios en los componentes deberán reflejarse en sus fichas técnicas y en el historial del proyecto.

---

## 4. Arquitectura lógica propuesta

Se propone inicialmente una arquitectura modular por capas.

Las capas representan responsabilidades lógicas, no necesariamente procesos independientes.

```mermaid
flowchart TB
    A["Usuario / Agente externo"]
    B["Interfaz de usuario / CLI / API local"]
    C["Capa de aplicación"]
    D["Capa de dominio"]
    E["Capa de infraestructura"]

    A --> B
    B --> C
    C --> D
    D --> E

    E --> F["API oficial de GitHub"]
    E --> G["Almacenamiento seguro"]
    E --> H["Sistema operativo"]
    E --> I["GitHub CLI (opcional)"]
```

---

## 5. Componentes lógicos propuestos

El esqueleto F0 está implementado: detección de plataforma y comando `platform` con salida JSON. Los componentes de credenciales siguen siendo propuestas.

| Componente | Capa | Responsabilidad propuesta | Estado |
|---|---|---|---|
| Interfaz de usuario, CLI o API local | Presentación | Recibir solicitudes del usuario o de una herramienta externa y presentar resultados | Esqueleto implementado (`platform`) |
| Casos de uso | Aplicación | Coordinar configuración, emisión, renovación y revocación de credenciales | Propuesto |
| Modelo de dominio | Dominio | Representar GitHub App, instalación, repositorios, permisos y token de instalación | Propuesto |
| Cliente de la API de GitHub | Infraestructura | Comunicarse con la API oficial de GitHub mediante HTTPS | Implementado (urllib; sin paginación completa) |
| Firmador de JWT | Infraestructura | Construir y firmar el JWT de la GitHub App sin exponer la clave privada | Implementado (PyJWT; [ADR-0004](../docs/DECISIONES/ADR-0004-criptografia-firma-jwt.md)) |
| Almacén seguro | Infraestructura | Custodiar y recuperar credenciales fuera del código y de la configuración versionada | Propuesto; mecanismo pendiente |
| Adaptadores de plataforma | Infraestructura | Resolver diferencias de rutas, permisos y procesos entre Windows y Ubuntu | Implementado (detección de sistema) |
| Gestor de runtime y capacidades | Infraestructura | Verificar el runtime privado y descargar, verificar e instalar capacidades | Requisito aprobado en [ADR-0002](../docs/DECISIONES/ADR-0002-lenguaje-runtime-portabilidad.md); diseño pendiente |
| Instalador de GitHub CLI | Integración opcional | Detectar, descargar e instalar `gh` con verificación de integridad | Requisito aprobado en [ADR-0002](../docs/DECISIONES/ADR-0002-lenguaje-runtime-portabilidad.md); diseño pendiente |
| Integración con GitHub CLI | Integración opcional | Detectar y utilizar `gh` cuando aporte valor | Propuesto |

La separación busca que la lógica de autenticación no dependa de la interfaz y que las particularidades de cada sistema operativo queden aisladas en los adaptadores.

### 5.1. Mapa de módulos propuesto

La estructura interna del paquete se detalla en el [ADR-0003](../docs/DECISIONES/ADR-0003-arquitectura-modular.md). En resumen:

| Paquete | Responsabilidad | Depende de |
|---|---|---|
| `domain/` | Modelos y reglas puras | Biblioteca estándar |
| `application/` | Casos de uso y puertos | `domain` |
| `infrastructure/` | GitHub, JWT, almacenamiento, plataforma, descargas y `gh` | `application.ports`, `domain` |
| `presentation/` | CLI y formato de salida | `application` |
| `__main__.py` | Raíz de composición | Todos, solo para cablear |

### 5.2. Regla de dependencia

Las dependencias solo apuntan hacia dentro: el dominio no importa nada del proyecto, la aplicación importa el dominio, la infraestructura implementa los puertos y la presentación usa los casos de uso. Solo la raíz de composición conoce implementaciones concretas. La regla se comprueba con la prueba automática `tests/unit/test_architecture.py`.

### 5.3. Contratos externos

La interfaz inicial es una CLI con salida JSON versionada (`gtm/v1`) y códigos de salida estables del 0 al 8. El servicio local para renovación centralizada queda pospuesto y, si se construye, reutilizará la misma capa de aplicación. Los detalles están en el [ADR-0003](../docs/DECISIONES/ADR-0003-arquitectura-modular.md), sección 4.5.

---

## 6. Flujo funcional propuesto

El flujo siguiente representa el comportamiento previsto. No está implementado y no debe describirse como funcionalidad disponible.

```mermaid
flowchart TD
    A["Configurar GitHub App: App ID y clave privada"] --> B["Guardar credenciales en el almacén seguro"]
    B --> C["Firmar JWT de la aplicación"]
    C --> D["Consultar instalaciones disponibles"]
    D --> E["Seleccionar instalación y repositorios"]
    E --> F["Solicitar token de instalación con permisos mínimos"]
    F --> G["Entregar el token a la operación autorizada"]
    G --> H{"¿Token próximo a caducar?"}
    H -->|"Sí"| F
    H -->|"No"| I["Utilizar el token hasta completar la operación"]
    I --> J["Registrar el estado de la sesión sin guardar el token completo"]
    J --> K["Revocar o dejar caducar el token"]
```

Los tokens de instalación tienen una duración limitada. El gestor deberá controlar esa caducidad y renovar la credencial a través de su propia interfaz.

---

## 7. Criterios de seguridad de la arquitectura

- La clave privada de la GitHub App solo la utiliza el firmador de JWT. No se entrega a herramientas externas ni se escribe en registros.
- El JWT de la aplicación tiene una validez mínima. GitHub limita su duración máxima; el valor concreto se fijará en la implementación.
- Los tokens de instalación se solicitan con los permisos y repositorios estrictamente necesarios, conforme al principio de mínimo privilegio.
- La autenticación personal de GitHub CLI es independiente de la autenticación de la GitHub App y no se reutiliza.
- Los diagnósticos muestran presencia, tipo o validez de una credencial, nunca su valor.
- El almacenamiento de credenciales se resolverá mediante una decisión arquitectónica específica antes de implementarlo.

---

## 8. Compatibilidad multiplataforma

- La lógica común no dependerá de rutas, variables de entorno ni permisos específicos de un sistema operativo.
- Las diferencias entre plataformas se resolverán en los adaptadores de plataforma.
- En Windows se utilizará la distribución embebible oficial de Python, sin `pip` ni `venv`, con las dependencias incorporadas durante la construcción (ADR-0002).
- En Ubuntu se utilizará una compilación portátil de CPython compatible con la línea base de glibc que se fije en el empaquetado (ADR-0002).
- La instalación por defecto no requerirá privilegios administrativos.
- El runtime se distribuirá con el programa y se verificará al arrancar.

La decisión de lenguaje y runtime está aprobada en el ADR-0002. El empaquetado concreto y su verificación siguen pendientes y no se han probado en ninguna plataforma.

---

## 9. Estado de la arquitectura y cuestiones abiertas

| Cuestión | Estado | Referencia |
|---|---|---|
| Lenguaje y runtime | Decididos: Python con CPython embebido | [ADR-0002](../docs/DECISIONES/ADR-0002-lenguaje-runtime-portabilidad.md) |
| Estilo arquitectónico | Monolito modular con puertos y adaptadores | [ADR-0003](../docs/DECISIONES/ADR-0003-arquitectura-modular.md), aprobado |
| Interfaz inicial | CLI; servicio local pospuesto | ADR-0003, sección 3.2 |
| Contratos externos | JSON versionado y códigos de salida estables | ADR-0003, sección 4.5 |
| Empaquetado del runtime en Ubuntu | Pendiente | ADR-0002, sección 6.3 |
| Instalación opcional de GitHub CLI | Pendiente de diseño | ADR-0002, sección 4.5 |
| Suite de conformidad para la migración a Rust | Pendiente | ADR-0002, sección 8.2 |
| Mecanismo de almacenamiento seguro | Pendiente | `docs/DECISIONES/` |
| Entrega de credenciales a herramientas externas | Implementada (`exec`, `git-credential`, `integrate`) | `README.md`, sección 3 |
| Compatibilidad con Git local (comprobación, descarga/instalación/configuración opcional) | Implementada (`gtm git`, opción 12 del menú) | `README.md`, sección 9 |
| Política de registros y diagnóstico | Pendiente | Sección 7 de este documento |
| Interfaz de usuario | Pendiente | Sección 5 de este documento |
| Suite de pruebas | 28 pruebas en verde (unitarias e integración) | [Estrategia de pruebas](../docs/PRUEBAS/estrategia_pruebas.md) |
| Aprobación de esta arquitectura | Aprobada mediante ADR-0003 | [ADR-0003](../docs/DECISIONES/ADR-0003-arquitectura-modular.md) |

Ninguna de las cuestiones abiertas puede presentarse como resuelta.

---

## 10. Referencias

- [README del proyecto](../README.md)
- [Índice de documentación](../docs/README.md)
- [ADR-0001 — Gestión de dependencias y aislamiento del entorno](../docs/DECISIONES/ADR-0001-gestion-dependencias.md)
- [ADR-0002 — Lenguaje, runtime embebido y portabilidad](../docs/DECISIONES/ADR-0002-lenguaje-runtime-portabilidad.md)
- [ADR-0003 — Arquitectura modular, contratos y límites](../docs/DECISIONES/ADR-0003-arquitectura-modular.md)
- [ADR-0004 — Criptografía y firma de JWT](../docs/DECISIONES/ADR-0004-criptografia-firma-jwt.md)
- [Plantilla de ficha técnica](../docs/PLANTILLAS/FICHA_TECNICA.md)
- [Estrategia de pruebas](../docs/PRUEBAS/estrategia_pruebas.md)
