# FICHA DE IDEA / FUNCIONALIDAD FUTURA

## 1. Identificación de la idea

- **Título:** Asistente guiado y automático para creación e inicialización de GitHub App (F2)
- **Identificador:** IDEA-001
- **Fecha de propuesta:** 2026-12-04
- **Estado:** Implementada
- **Prioridad estimada:** Alta
- **Área del sistema afectada:** Experiencia de usuario (CLI / menú interactivo) y configuración inicial de F2
- **Módulo relacionado:** `application/use_cases.py`, `presentation/cli.py`, `presentation/menu.py`
- **Ideas relacionadas:** Ninguna registrada previamente

## 2. Origen y motivación

**¿De dónde surge la idea?**

Surge durante la primera configuración real de una GitHub App (`App ID: 6053554`) en Windows para probar el flujo F2. El usuario detectó que descargar el archivo `.pem`, moverlo manualmente a `C:\Users\<usuario>\AppData\Local\github-token-manager\`, localizar el `App ID` numérico en la web de GitHub y ejecutar `gtm init` con ambos parámetros supone demasiada fricción para usuarios no técnicos.

**¿Qué necesidad o mejora aborda?**

Eliminar los pasos manuales propensos a error al dar de alta una GitHub App para F2: búsqueda/movimiento del `.pem`, creación de `config.json`, selección segura de permisos e instalación en la cuenta, y verificación inmediata con `doctor --network`.

## 3. Descripción de la propuesta

Añadir un comando o asistente guiado (por ejemplo `gtm app setup` o una ampliación interactiva de `gtm init`) que acompañe al usuario paso a paso desde la CLI y desde el menú interactivo:

**¿Cómo me gustaría que funcionase?**

1. **Modo autodetección local (mínima fricción):** si el usuario ya creó la App y descargó el `.pem`, el asistente busca automáticamente archivos `*private-key*.pem` recientes en `Descargas` (`~/Downloads`) o en el directorio de configuración del perfil, propone moverlo/copiarlo a la ruta segura del perfil, pide únicamente el `App ID` (validando que sea numérico), genera `config.json` y ejecuta `doctor --network` y `app installations`.
2. **Modo GitHub App Manifest (creación casi automática en 1 clic):** levantar un servidor HTTP local temporal en `127.0.0.1:<puerto>`, abrir el navegador con un formulario POST hacia GitHub usando la API de *GitHub App Manifests* pre-rellenada con los permisos mínimos recomendados (`Contents`, `Issues`, `Pull requests`, `Workflows`, `Enable Device Flow`, etc.) y recibir automáticamente en el callback el `code` de conversión que devuelve `app_id` y `pem` directamente para guardarlos en el perfil sin que el usuario tenga que tocar archivos ni copiar claves.

**Ejemplo de uso:**

```powershell
.\lanzador.cmd app setup
```

**Entradas necesarias:**

- Confirmación del usuario en consola o navegador.
- Opcionalmente `App ID` y ruta al `.pem` si se usa el modo manual asistido.

**Resultados esperados:**

- Archivo `.pem` ubicado de forma segura dentro del directorio del perfil (con permisos restrictivos).
- Archivo `config.json` válido creado automáticamente.
- Diagnóstico `doctor --network` en verde y comprobación de `app installations` (indicando al usuario el enlace directo de instalación si `total == 0`).

**Interacción con otros componentes:**

- `ConfigStore` y `ProfileStore` (aislamiento por `--profile`).
- `DoctorUseCase` y `AppUseCase` (`verify` / `installations`).
- `presentation/menu.py` (opción guiada en el menú interactivo).

## 4. Beneficios esperados

- **Experiencia de usuario:** reduce de varios pasos manuales y propensos a errores (rutas, escapes JSON, nombres largos de `.pem`) a un único flujo guiado.
- **Seguridad:** evita que usuarios copien o peguen accidentalmente el contenido del `.pem` o lo guarden dentro de repositorios Git.
- **Adopción:** facilita que cualquier persona o equipo pueda activar el flujo F2 (tokens efímeros por repositorio) en menos de un minuto.

## 5. Riesgos, coste y dependencias

- **Complejidad técnica estimada:** Baja para el modo de autodetección en `~/Downloads` + asistente interactivo; Media para el flujo completo con *GitHub App Manifest* (servidor local efímero + intercambio `POST /app-manifests/{code}/conversions`).
- **Riesgos de seguridad:** el `.pem` recibido vía Manifest debe escribirse directamente en disco con permisos restrictivos (`0600` / ACL de usuario) sin imprimirse nunca por stdout ni almacenarse en logs.
- **Dependencias previas:** ninguna nueva en runtime; puede implementarse con `http.server` y `urllib` de la biblioteca estándar de Python.

## 6. Alternativas o enfoques posibles

1. **Enfoque incremental (recomendado):**
   - Fase 1: asistente interactivo en `gtm init` / `gtm app setup` que detecte `.pem` en `Descargas` o carpeta de perfil, mueva/referencie la clave, genere `config.json` y lance `doctor --network` + `app installations`.
   - Fase 2: integrar creación automática mediante *GitHub App Manifest* en `127.0.0.1`.
2. **Solo documentación paso a paso:** insuficiente para usuarios no técnicos (ya comprobado en pruebas reales).

**Posibilidades técnicas, si se conocen (no obligatorio):**

- Reutilizar `http.server` en `127.0.0.1` y la librería HTTP estándar ya usada en `infrastructure/github_api.py`.
- Reutilizar `DoctorUseCase` para la validación inmediata tras guardar `config.json`.

## 7. Criterio de activación o cierre

- **Condiciones para pasar a planificación / implementación:** aprobación del propietario del proyecto para priorizar la mejora de onboarding de F2.
- **Preguntas pendientes:**
  - ¿El flujo Manifest debe preguntar al usuario si desea visibilidad `public` (*Any account*) o `private` (*Only on this account*) antes de abrir GitHub?
- **Evolución de la idea:** implementada mediante flujo *GitHub App Manifest* (`infrastructure/app_manifest.py`), `SetupUseCase`, `gtm setup` y opción 14 en `menu.py`.
- **Decisión final:** Aprobada
- **Fecha de decisión:** 2026-12-04
- **Documento técnico asociado:** [ADR-0007](../../DECISIONES/ADR-0007-respaldo-local-append-only-y-privilegio-minimo.md) (`gtm setup` y preferencia GitHub App)
- **Referencias vinculadas:** [ADR-0006](../../DECISIONES/ADR-0006-almacenamiento-sesion-y-perfiles.md), [Estrategia de pruebas](../../PRUEBAS/estrategia_pruebas.md), `tests/unit/test_backup.py`
