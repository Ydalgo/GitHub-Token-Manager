# ADR-0007: Respaldo local doble append-only, recuperación para IA y preferencia de mínimo privilegio

> **Estado:** Aprobado e implementado
> **Fecha:** 2026-12-04
> **Ámbito:** `application/use_cases.py`, `application/ports.py`, `infrastructure/git_local.py`, `presentation/cli.py`, `presentation/menu.py`, `README.md`

---

## 1. Qué es

Política combinada de **mínimo privilegio**, **usabilidad guiada en la primera configuración** y **red de seguridad local transparente** para proteger repositorios frente a acciones destructivas (borrados o sustituciones totales o parciales) ejecutadas por agentes de IA o usuarios humanos mediante `gtm exec`.

Se apoya en tres pilares:
1. **Preferencia activa por GitHub App acotada por proyecto** frente al OAuth completo de cuenta, con avisos explícitos de riesgo y configuración inicial sencilla para cualquier perfil de usuario.
2. **Doble copia local Git independiente en modo *append-only*** (solo añadir, nunca borrar dentro de su ventana de caducidad), con retenciones diferenciadas y configurable por el usuario.
3. **API y comandos de recuperación y observabilidad orientados en primera instancia a agentes de IA** (estadísticas, avisos, inspección y restauración total o parcial de ficheros), reservando la intervención humana para crisis mayores.

---

## 2. Por qué existe

Un token obtenido mediante OAuth Device Flow (`gtm login`) con alcance amplio (`repo`) concede acceso a **todos los repositorios de la cuenta** del usuario. Aunque es muy cómodo y fácil de usar por inercia, un error de un agente o una instrucción ambigua de un humano puede provocar:
- **Borrados:** eliminación de ramas, tags, historial o repositorios enteros (`gh repo delete`).
- **Sustituciones totales o parciales:** `git push --force`, `git reset --hard`, sobrescritura masiva o reemplazo accidental de ficheros clave.

Con un token temporal de **GitHub App** acotado a un proyecto (`gtm app token --repo <repo> --perm contents=write`), el radio de impacto se limita a un único repositorio y sin permisos de borrado del mismo. Aun así, siguen existiendo riesgos de sustitución o pérdida de commits, por lo que hace falta una red de seguridad local que la propia IA pueda consultar y restaurar de forma autónoma sin destruir copias previas.

---

## 3. Alternativas evaluadas

| Alternativa | Ventajas | Motivo de descarte / elección |
|---|---|---|
| Confiar solo en la papelera o historial de GitHub | Cero coste local | Descartada: no cubre sustituciones/`push --force` sobre ramas no protegidas ni borrados irreversibles |
| Un único espejo (`git clone --mirror`) | Menor uso de disco | Descartada: `--mirror` con `--prune` replica el borrado/sustitución y destruye el respaldo |
| Copias comprimidas (ZIP) del directorio de trabajo | Simple de entender | Descartada: alto consumo de disco, lenta y sin trazabilidad por commit o rama remota |
| **Doble copia `--bare` independiente *append-only* + API de recuperación para IA + preferencia GitHub App** | **Cubre borrados y sustituciones; resiste errores inmediatos y tardíos; permite recuperación parcial por IA; reduce radio de daño** | **Elegida** |

---

## 4. Decisión elegida

1. **Aviso obligatorio sobre OAuth completo, preferencia por GitHub App y primera configuración accesible:**
   - Documentar de forma visible en `README.md`, en el menú interactivo y en la salida de `gtm login` / `gtm start` los riesgos de usar OAuth completo sobre toda la cuenta.
   - Instar siempre al usuario a utilizar **GitHub App acotada por proyecto** como método recomendado.
   - Garantizar un flujo guiado de primera configuración claro y asistido (sin exigir conocimientos avanzados de Git o GitHub) para crear/vincular la GitHub App y elegir la política de copias.
2. **Dos copias locales independientes (también con Git local o privado):**
   - Ubicadas fuera del repositorio de trabajo: `datos/respaldos/<perfil>/<owner>_<repo>/short.git` y `long.git`.
   - Siempre son repositorios `--bare` independientes entre sí y del Git del sistema/workspace, operando con el Git embebido o detectado por `git_local.py`, tanto si el remoto es GitHub (público o privado) como un remoto local.
3. **Política estricta *append-only* y doble caducidad:**
   - **Copia corta (`short`):** caducidad por defecto de **7 días** (actualización frecuente ante operaciones de riesgo).
   - **Copia larga (`long`):** caducidad por defecto de **45 días** (consolidación periódica para detectar fallos que pasen desapercibidos días o semanas).
   - Cada instantánea usa una referencia única (`refs/backups/<YYYYMMDDTHHMMSSZ>-<seq>/heads/*` y `tags/*`) sin `+` en el *refspec*, sin `--prune` y con `gc.auto=0`. Modificaciones separadas por un segundo (o menos) generan instantáneas distintas y coexisten sin colisión.
4. **Control de espacio en disco por el usuario:**
   - El usuario puede desactivar `short`, `long` o ambas por perfil/repositorio si no dispone de espacio en disco.
   - **Obligación de aviso:** desactivar una o ambas copias emite una advertencia explícita al usuario en CLI/menú y añade un aviso persistente (`warnings`) en la API JSON para que la IA sepa que opera sin red de seguridad completa.
5. **Barrera preventiva en `gtm exec`:**
   - Antes de comandos con riesgo de borrado o sustitución total/parcial (`git push --force`, `-f`, `--force-with-lease`, `--delete`, `git branch -D`, `git reset --hard`, `git clean -fd`, `git restore`/`checkout` destructivos, `gh repo delete`, `gh release delete`), `gtm` sincroniza de forma transparente la copia local completa desde el remoto y el estado local antes de ejecutar el comando. Si el respaldo falla estando habilitado, la operación se aborta.
6. **Recuperación orientada a IA (total y parcial) e inmutabilidad post-recuperación:**
   - `gtm backup list`, `gtm backup inspect`, `gtm backup diff` y `gtm backup restore` ofrecen salida JSON estructurada (`gtm/v1`) pensada para que **un agente de IA** diagnostique y recupere en primera instancia, dejando al humano para crisis mayores.
   - Soporta **recuperación parcial de ficheros o directorios** (`--path <ruta>`) además de restauración de ramas o repositorios completos (`--push-mirror`).
   - **Regla de conservación:** tras cualquier recuperación, las copias e instantáneas **no se borran ni se alteran**; permanecen disponibles hasta cumplir su fecha de caducidad normal.
7. **Estadísticas y avisos para la IA:**
   - `gtm backup status --json` y `gtm backup stats --json` exponen para cada copia: estado (activa/desactivada), número de instantáneas, tamaño en disco, fecha del último respaldo, próxima caducidad y lista de `warnings` activos (ej. uso de OAuth completo, respaldo desactivado, espacio bajo o copia desactualizada).

---

## 5. Cómo funciona realmente

```text
Agente / Usuario -> gtm exec -- <comando>
                         |
                         v
              [Detector de riesgo: borrado o sustitución]
               /                                      \
      (Lectura / sin riesgo)                    (Riesgo detectado)
             |                                         |
             v                                         v
       Ejecuta normal                    1. Si copia activa: sincroniza remoto+local -> short.git
                                         2. Consolida en long.git si toca por ventana
                                         3. Verifica referencias creadas
                                                |
                                        (OK) ---+--- (Fallo) -> Aborta y devuelve error/aviso
                                         |
                                         v
                                  Ejecuta comando real
```

Flujo de recuperación (prioritario para IA):
1. La IA detecta un error o recibe reporte y consulta `gtm backup status --json` y `gtm backup list --repo <owner/repo> --json`.
2. Inspecciona diferencias con `gtm backup diff --snapshot <id> --path <ruta> --json`.
3. Ejecuta recuperación parcial (`gtm backup restore --snapshot <id> --path <fichero_o_dir> --target <destino>`) o recuperación completa de rama/repositorio si hubo `push --force` o `gh repo delete`.
4. La instantánea utilizada permanece intacta hasta su caducidad natural.

---

## 6. Algoritmos y reglas

- **Identificador único de instantánea:** `<YYYYMMDDTHHMMSSZ>-<seq>` monotónico por repositorio, garantizando ausencia de colisiones incluso en múltiples cambios en el mismo segundo.
- **Deduplicación y conservación:** Git almacena un *blob* por versión de contenido; dos versiones separadas por 1 segundo conservan ambos *blobs* y comparten todos los demás objetos inalterados.
- **Caducidad selectiva:** solo se eliminan referencias `refs/backups/<id>/*` cuya antigüedad supere `TTL_short` o `TTL_long`, ejecutando poda únicamente tras expirar dichas referencias y **nunca** eliminando la última instantánea completa sana de `long.git` si no hay otra posterior válida.

---

## 7. Tecnología empleada

- Python 3.12 (biblioteca estándar: `subprocess`, `pathlib`, `datetime`, `json`, `re`).
- Git local o embebido en `binarios/` mediante `git_local.py`.
- Persistencia local en `datos/respaldos/` (excluido por `.gitignore`).

---

## 8. Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|---|---|---|
| Espacio en disco insuficiente | Alto en repositorios grandes | Desactivación selectiva por copia (`short`/`long`) con aviso obligatorio al usuario y a la IA; futura extensión a nube cifrada (ver [IDEA-002](../IDEAS/IMPLEMENTADAS/IDEA-002-respaldo-remoto-nube-cifrado.md)) |
| Uso habitual de OAuth completo por comodidad | Compromiso potencial de toda la cuenta | Avisos prominentes en repositorio, CLI y menú; asistente guiado fácil para configurar GitHub App por proyecto |
| Fallo de red previo a comando destructivo | Bloqueo temporal del comando | Aborto seguro por defecto; omisión solo bajo confirmación explícita consciente |
| Complejidad inicial para usuarios no técnicos | Abandono o mala configuración | Flujo de primera configuración asistido paso a paso en `gtm start` y menú |

---

## 9. Pruebas requeridas / verificadas

- Pruebas unitarias de detección de borrados y sustituciones (`git` y `gh`) y generación de `warnings` en API JSON.
- Pruebas de integración verificando:
  - Dos instantáneas separadas por < 1 segundo coexisten sin sobrescribirse y permiten recuperar ambas versiones de la misma línea.
  - Recuperación parcial de un fichero y recuperación completa de rama/repositorio sin borrar la copia tras restaurar.
  - Desactivación de una o ambas copias emitiendo aviso obligatorio al usuario y en `stats --json`.
  - Aviso de riesgo OAuth completo en `login`/`start`.

---

## 10. Evolución

- **2026-12-04:** Propuesta inicial de ADR-0007 incorporando protección frente a sustituciones totales/parciales, recuperación parcial orientada a IA, estadísticas/avisos en API, control de espacio en disco, aviso de OAuth completo y facilidad de primera configuración.
