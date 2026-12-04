# GitHub Token Manager

**Administrador multiplataforma de GitHub Apps, credenciales y tokens temporales de acceso a repositorios.**

GitHub Token Manager es un proyecto de software libre orientado a facilitar la gestión de credenciales de GitHub Apps y tokens temporales de instalación, permitiendo controlar el acceso a repositorios y sus permisos de forma centralizada y segura.

El proyecto está diseñado para funcionar en **Windows y Ubuntu**, con independencia de las herramientas y agentes de programación que utilice cada usuario.

> **Estado del proyecto:** fase inicial de planificación y diseño. Las funcionalidades descritas en este documento representan los objetivos del proyecto y no implican que estén implementadas actualmente.

---

## 1. Objetivo del proyecto

La finalidad de GitHub Token Manager es proporcionar una herramienta que permita gestionar de forma sencilla, controlada y segura el acceso de aplicaciones y herramientas externas a repositorios de GitHub.

GitHub permite utilizar GitHub Apps para generar tokens de instalación con permisos y alcance determinados. Sin embargo, gestionar estas aplicaciones, seleccionar repositorios, controlar los permisos y renovar los tokens puede requerir operaciones manuales o implementaciones específicas.

Este proyecto pretende centralizar esas operaciones y ofrecer una solución reutilizable, independiente del entorno de desarrollo y de las herramientas que consuman las credenciales.

## 2. Funcionalidades previstas

El proyecto contempla desarrollar las siguientes capacidades:

- **Gestión de GitHub Apps:** utilización de aplicaciones registradas en GitHub para obtener acceso autorizado.
- **Gestión de claves privadas:** administración segura de las credenciales necesarias para autenticar las aplicaciones.
- **Generación de tokens temporales:** creación de tokens de instalación mediante los mecanismos oficiales de GitHub.
- **Selección de repositorios:** posibilidad de determinar a qué repositorios se concede acceso.
- **Control de permisos:** configuración de los permisos necesarios para cada operación, aplicando el principio de mínimo privilegio.
- **Gestión de caducidad:** control del tiempo de validez de los tokens y de su renovación.
- **Gestión de sesiones:** seguimiento de los tokens generados y de su estado dentro del propio gestor.
- **Integración externa:** posibilidad de proporcionar credenciales a otras herramientas y agentes de programación mediante mecanismos de integración definidos.
- **Instalación de herramientas auxiliares:** descarga e instalación verificadas y opcionales de los componentes necesarios, incluida GitHub CLI.
- **Entorno multiplataforma:** preparación y ejecución en Windows y Ubuntu.

Las funcionalidades definitivas, sus interfaces y sus mecanismos de integración se concretarán durante el desarrollo.

## 3. Funcionamiento general previsto

El funcionamiento se organizará alrededor de GitHub Apps y sus tokens de instalación.

De forma simplificada:

1. El usuario configura una GitHub App y proporciona las credenciales necesarias.
2. El gestor autentica la aplicación ante GitHub.
3. El usuario selecciona la instalación y los repositorios a los que desea conceder acceso.
4. El gestor solicita a GitHub un token de instalación con los permisos correspondientes.
5. El token se utiliza para las operaciones autorizadas.
6. El gestor controla su caducidad y permite gestionar su renovación.

Los tokens de instalación de GitHub tienen una duración limitada, habitualmente de una hora. El gestor deberá contemplar esta circunstancia en su arquitectura.

**Importante:** mantener un token activo en GitHub Token Manager no impide que GitHub emita otros tokens de instalación. El control de sesiones y tokens descrito en este proyecto se refiere a los que gestiona la propia herramienta.

Cuando un token se entregue directamente a una herramienta externa, esta no podrá renovarlo por sí misma. Para disponer de renovación centralizada será necesario que las solicitudes de credenciales vuelvan a pasar por el gestor mediante un mecanismo de comunicación seguro.

## 4. Seguridad

La seguridad será uno de los principios fundamentales del proyecto.

Se tendrán en cuenta los siguientes criterios:

- Utilización de los mecanismos oficiales de autenticación de GitHub.
- Protección de las claves privadas de las GitHub Apps.
- Aplicación del principio de mínimo privilegio.
- Limitación del acceso a los repositorios seleccionados.
- Gestión controlada de la caducidad de los tokens.
- Evitar la exposición innecesaria de credenciales.
- Separación entre credenciales de GitHub Apps y autenticación personal de GitHub CLI.
- Validación de dependencias y componentes externos.
- Instalación aislada y con privilegios mínimos.
- Ausencia de telemetría propia y recopilación innecesaria de información.

El programa necesitará conexión con GitHub para realizar las operaciones correspondientes. La ausencia de telemetría no significa que el funcionamiento sea completamente desconectado.

La arquitectura de seguridad y el tratamiento detallado de credenciales se documentarán antes de implementar los componentes correspondientes.

## 5. Compatibilidad y plataformas

Las plataformas objetivo iniciales son:

| Plataforma | Objetivo |
|---|---|
| Windows | Compatibilidad nativa |
| Ubuntu | Compatibilidad nativa |

El proyecto pretende minimizar las dependencias de las instalaciones globales del sistema y mantener un entorno de ejecución controlado.

El programa se distribuirá con un runtime de Python embebido y no dependerá de instalaciones globales del sistema. La estrategia definitiva de empaquetado, las dependencias y las arquitecturas compatibles se concretarán mediante decisiones técnicas posteriores, según lo establecido en el ADR-0002.

## 6. Independencia de herramientas y agentes

GitHub Token Manager no estará ligado a un agente de programación concreto.

Se pretende que pueda utilizarse con distintas herramientas, entornos y agentes capaces de trabajar con repositorios GitHub.

Entre las herramientas que podrán evaluarse para su integración se encuentran:

- GitHub Copilot.
- Claude Code.
- Cursor.
- Antigravity.
- Otras herramientas compatibles con los mecanismos de integración que se implementen.

La compatibilidad dependerá de las interfaces y capacidades que ofrezca cada herramienta. No se presupone que todas permitan los mismos mecanismos de autenticación o renovación.

El objetivo es que GitHub Token Manager gestione las credenciales y que cada herramienta externa pueda consumirlas mediante una interfaz apropiada.

## 7. GitHub CLI

GitHub CLI (`gh`) se contempla como una dependencia opcional.

El núcleo del proyecto deberá poder gestionar directamente las operaciones necesarias de GitHub Apps mediante la API oficial, sin exigir que GitHub CLI esté instalado.

Cuando una funcionalidad pueda beneficiarse de `gh`, se podrá detectar su disponibilidad y ofrecer su utilización o instalación.

La autenticación personal de GitHub CLI será independiente de la autenticación de GitHub Apps.

## 8. Software libre y licencia

GitHub Token Manager se distribuye bajo los términos de la licencia **GNU General Public License v3.0 (GPL-3.0)**.

Esto permite estudiar, utilizar, modificar y redistribuir el software de acuerdo con las condiciones establecidas en dicha licencia.

Consulta el archivo [LICENSE](LICENSE) para conocer sus términos completos.

## 9. Estado del desarrollo

El proyecto se encuentra en su fase inicial.

| Área | Estado |
|---|---|
| Creación del repositorio | Inicializada |
| Estructura del proyecto | En preparación |
| Documentación inicial | En elaboración |
| Decisiones arquitectónicas | ADR-0001 y ADR-0003 propuestos; ADR-0002 aprobado |
| Arquitectura modular | Propuesta: monolito modular con puertos y adaptadores (ADR-0003) |
| Lenguaje | Decidido: Python, con migración posterior a Rust (ADR-0002) |
| Runtime de ejecución | CPython embebido, sin instalación global (ADR-0002) |
| GitHub CLI | Opcional; descarga e instalación verificadas (ADR-0002) |
| Portabilidad a Rust | Objetivo declarado; reglas definidas (ADR-0002) |
| Implementación del núcleo | Iniciada: esqueleto F0 con comando `platform` |
| Gestión de GitHub Apps | Pendiente |
| Gestión de tokens | Pendiente |
| Seguridad y almacenamiento | Pendiente |
| Integración con agentes | Pendiente |
| Pruebas automatizadas | Iniciadas: 7 unitarias en verde |
| Distribución multiplataforma | Pendiente |

Los estados se actualizarán conforme avance el desarrollo.

## 10. Estructura del proyecto

La organización del repositorio seguirá una estructura modular que separa el código fuente, las pruebas, las herramientas auxiliares, los recursos y la documentación.

```text
github-token-manager/
├── README.md
├── LICENSE
├── CHANGELOG.md
├── CONTRIBUTING.md
├── AGENTS.md
├── .gitignore
├── src/
│   └── github_token_manager/
├── tests/
│   ├── unit/
│   └── integration/
├── herramientas/
│   ├── windows/
│   └── ubuntu/
├── recursos/
│   ├── plantillas/
│   └── ejemplos/
├── docs/
│   ├── README.md
│   ├── ARQUITECTURA.md
│   ├── PLANTILLAS/
│   ├── DECISIONES/
│   ├── MODULOS/
│   ├── ALGORITMOS/
│   ├── IDEAS/
│   ├── PRUEBAS/
│   └── HISTORIAL/
├── runtime/
├── binarios/
├── datos/
├── compilaciones/
└── .github/
    ├── workflows/
    ├── ISSUE_TEMPLATE/
    └── PULL_REQUEST_TEMPLATE.md
```

Los directorios `runtime/`, `binarios/`, `datos/` y `compilaciones/` son locales y están excluidos del control de versiones mediante `.gitignore`.

## 11. Créditos

Este proyecto ha contado con asistencia de ChatGPT (OpenAI) durante el diseño arquitectónico, la planificación técnica y la elaboración de documentación.

También ha contado con asistencia de DeepSeek durante la auditoría, el saneamiento y el completado de la documentación.

Las decisiones de diseño, implementación, revisión y mantenimiento corresponden a los responsables del proyecto.
