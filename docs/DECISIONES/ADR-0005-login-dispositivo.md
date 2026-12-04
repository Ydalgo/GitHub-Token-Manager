# ADR-0005 — Login de dispositivo (device flow) e integración con GitHub CLI

## 1. Identificación del componente

| Campo | Valor |
|---|---|
| Identificador | ADR-0005 |
| Nombre | Login de dispositivo (device flow) e integración con GitHub CLI |
| Proyecto | GitHub Token Manager |
| Tipo | Registro de decisión arquitectónica (ADR) |
| Versión del documento | 0.1 |
| Fecha de creación | 2026-12-03 |
| Estado | Aprobado por el propietario |
| Ámbito | Autenticación del usuario con navegador y acceso del agente |
| Plataformas objetivo | Windows y Ubuntu |

### 1.1. Resumen

El propietario quiere un flujo de login con navegador: ejecutar `gtm login`, aparecer un código y una URL, aceptar en el navegador y que el gestor obtenga el acceso "por detrás", sin pegar tokens manualmente. Ese acceso debe quedar disponible para que un agente externo trabaje.

GitHub ofrece el **OAuth device flow**, que permite exactamente esto. La decisión adoptada es:

1. **Device flow nativo** en el gestor como mecanismo principal.
2. **GitHub CLI opcional** como fallback: si `gh` está disponible, el gestor puede delegar en `gh auth login` (que también usa flujo de navegador) y consumir su token.

El token personal obtenido es distinto de las credenciales de GitHub App: representa al **usuario**, no a una aplicación instalada. Este ADR aclara esa separación, que ya estaba prevista en README (§7) y ADR-0001.

La decisión se adoptó por el propietario el 2026-12-03 respondiendo a la pregunta de diseño ("¿cómo quieres el login acepto con navegador?") con la opción "Ambos, con gh como opcional".

---

## 2. Problema y necesidad

### 2.1. Problema

Para que un agente trabaje contra GitHub hace falta una credencial de usuario autorizada. Pegar tokens manualmente no es aceptable (riesgo de exponerlos, experiencia pobre). `gh auth login` resuelve el flujo, pero el proyecto no quiere depender de `gh`.

### 2.2. Necesidad

- Obtener un token de usuario sin que el usuario lo copie o lo pegue.
- Mostrar el código y la URL de verificación (o abrir el navegador).
- Esperar la autorización y recibir el token por detrás.
- Dejar el acceso disponible para el agente (ví a variable, archivo protegido o keyring).
- Funcionar sin `gh`; usarlo solo si está instalado y el usuario lo prefiere.
- No almacenar el token en texto plano en el repositorio.

### 2.3. Objetivos

- Flujo de login con navegador funcional.
- Independencia de `gh` con fallback opcional.
- Cliente OAuth propio detrás de un puerto.
- Almacenamiento de la sesión sin exponer el token.

---

## 3. Análisis de alternativas y decisiones

### 3.1. Alternativas consideradas

#### Alternativa A: device flow nativo (elegida como principal)

Implementar los endpoints de GitHub OAuth device flow (`/login/device/code` y `/login/oauth/access_token`).

**Ventajas:** independencia total de `gh`; el gestor controla el flujo y el destino del token; coherente con la arquitectura por puertos.

**Inconvenientes:** necesita un OAuth App registrado (client_id); hay que implementar el sondeo del token; el alta de la OAuth App depende del propietario.

**Resultado:** principal.

#### Alternativa B: delegar en `gh auth login`

El gestor ejecuta `gh auth login` o consume el token de `gh`.

**Ventajas:** mantenimiento mínimo; GitHub CLI ya gestiona keyring y flujo de navegador; sin OAuth App propia.

**Inconvenientes:** dependencia de `gh`; el token queda gestionado fuera del gestor; menos control sobre el destino del acceso.

**Resultado:** fallback opcional.

#### Alternativa C: OAuth de terceros u otro mecanismo

**Resultado:** descartada por superficie de terceros innecesaria.

### 3.2. Decisiones aprobadas

| Elemento | Decisión | Estado |
|---|---|---|
| Mecanismo principal | Device flow nativo | Aprobado |
| Fallback | `gh auth login` opcional si `gh` disponible | Aprobado |
| Credencial objetivo | Token de usuario (no GitHub App) | Aprobado |
| Separación | Credencial de usuario separada de la de GitHub App | Aprobado |
| Puertos | `OAuthDeviceFlowClient` y `SessionStore` | Aprobado |

---

## 4. Funcionamiento interno

### 4.1. Device flow nativo

1. `gtm login` lee el OAuth App `client_id` de la configuración o de la variable `GHM_OAUTH_CLIENT_ID`.
2. El cliente `OAuthDeviceFlowClient` publica `POST /login/device/code` con `client_id` y pide el scope mínimo.
3. GitHub devuelve `device_code`, `user_code`, `verification_uri`, `expires_in` e `interval`.
4. El gestor muestra el código y la URL, y abre el navegador si es posible (`webbrowser`).
5. El gestor sondea `POST /login/oauth/access_token` con el `device_code` a intervalos hasta obtener el token o agotar `expires_in`.
6. El token se entrega al `SessionStore` para que el agente pueda usarlo (ví variable de entorno o archivo protegido).

### 4.2. Fallback con GitHub CLI

- Si `gh` está instalado y el flujo nativo no puede completarse (falta `client_id`), se ofrece `gh auth login`.
- En ese caso el token lo gestiona `gh`; el gestor puede exponerlo temporalmente al agente mediante `gh auth token`.

### 4.3. Puertos

| Puerto | Operaciones |
|---|---|
| `OAuthDeviceFlowClient` | `request_device_code`, `poll_access_token` |
| `SessionStore` | `save`, `load` (referencia al secreto), `clear` |

### 4.4. Seguridad de la sesión

- El token no se imprime ni se registra.
- El `SessionStore` apunta a un secreto gestionado seguro (keyring/DPAPI en Windows, libsecret en Ubuntu) o, temporalmente, a un archivo con permisos restrictivos. El mecanismo definitivo se decide en el ADR de almacenamiento seguro; hasta entonces, el token se expone solo como variable de entorno para la operación en curso.

---

## 5. Algoritmos y lógica de decisión

1. Si existe `client_id`, se usa el device flow nativo.
2. Si no existe `client_id` pero `gh` está disponible, se usa `gh auth login`.
3. Si no se puede ninguno, error claro con las dos opciones de configuración.
4. El sondeo del token respeta `expires_in` e `interval` devueltos por GitHub.
5. Un `interval` corto podría provocar saturación; se aplicará un mínimo razonable.

**Casos especiales:** el usuario cancela la autorización → error controlado sin estado inconsistente; el código expira → se reinicia el flujo o se indica; `gh` no autenticado → se inicia `gh auth login`.

**Limitaciones conocidas:** el device flow requiere una OAuth App; el alta de la app y su `client_id` quedan pendientes del propietario.

---

## 6. Elección tecnológica

- Cliente HTTP: `urllib` (biblioteca estándar).
- Apertura del navegador: `webbrowser`.
- Sin dependencias nuevas para el device flow.

---

## 7. Seguridad

- El token de usuario no se almacena en el repositorio ni en texto plano versionado.
- El `SessionStore` separa la referencia del secreto del secreto mismo.
- El token solo se expone al proceso agente autorizado mediante variable de entorno.
- Se aplica mínimo privilegio al solicitar scopes.

---

## 8. Integración y pruebas

| Prueba | Estado |
|---|---|
| `request_device_code` con cliente simulado | Pendiente |
| `poll_access_token` con sondeo y agotamiento | Pendiente |
| Exposición del token solo por entorno, nunca en salida | Pendiente |
| Fallback a `gh` cuando falta `client_id` | Pendiente |

---

## 9. Historial de cambios y evolución

| Versión | Fecha | Cambio realizado | Motivo | Impacto |
|---|---|---|---|---|
| 0.1 | 2026-12-03 | Creación del ADR | Registrar la elección del propietario | Define el flujo de login |

---

## 10. Referencias y trazabilidad

- **Decisiones relacionadas (ADR):** [ADR-0002](ADR-0002-lenguaje-runtime-portabilidad.md) (`gh` opcional), [ADR-0003](ADR-0003-arquitectura-modular.md), [ADR-0004](ADR-0004-criptografia-firma-jwt.md).
- **Módulos relacionados:** `application/use_cases.py`, `infrastructure/`.
- **Tests relacionados:** [Estrategia de pruebas](../PRUEBAS/estrategia_pruebas.md).