# Uso rápido de GitHub Token Manager

El lanzador `gtm.ps1` (PowerShell) o `gtm.cmd` (cmd) prepara la ruta del paquete y ejecuta el programa. Desde la raíz del repositorio:

```powershell
.\gtm.ps1 platform        # Diagnóstico del sistema
.\gtm.ps1 doctor          # Comprueba configuración, clave y firma (sin red)
.\gtm.ps1 doctor --network  # Además comprueba el acceso real a GitHub
.\gtm.ps1 whoami --token <TU_TOKEN>   # Verifica conectividad con tu token
```

## Probar contra GitHub real en dos pasos

**1. Comprobar que hay conexión con tu cuenta sin montar nada:**

```powershell
.\gtm.ps1 whoami --token <tu-token>
```

Introduce el token que GitHub CLI guarda (consúltalo con `gh auth token` en tu terminal, sin mostrarlo por aquí). Devolverá tu `login`. El token nunca se registra ni se muestra. Si no quieres pasarlo por argumentos, define antes `$env:GTM_TOKEN = "..."`.

**2. Autenticar la GitHub App (requiere crear una app):**

Necesitas una GitHub App con su clave `.pem`. En `github.com/settings/apps/new` se crea en dos minutos; GitHub te da el **App ID** y el `.pem`.

```powershell
.\gtm.ps1 init            # crea config.json de plantilla
#   edita config.json con tu app_id y private_key_path
.\gtm.ps1 doctor --network  # debe mostrar: configuración ✓, clave ✓, firma ✓, GitHub ✓
```

Sin esos datos, `doctor` te indica exactamente qué falta y qué paso seguir; no bloquea el diagnóstico de lo demás.

## Ejemplo de configuración

El archivo `config.json` de este directorio es una plantilla con valores de marcador. Cambia `app_id` por el número de tu app y `private_key_path` por la ruta de tu `.pem`. Nunca incluyas el contenido de la clave ni tokens reales en archivos versionados.
