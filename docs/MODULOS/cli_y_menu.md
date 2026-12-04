# Módulos: CLI y menú interactivo (`presentation/cli.py` y `presentation/menu.py`)

## 1. Qué son

Capa de presentación encargada de exponer todas las operaciones de GitHub Token Manager tanto en formato JSON automatizable (`gtm/v1`) como mediante menú interactivo en español.

---

## 2. Por qué existen

Permiten que tanto agentes/scripts (`lanzador.cmd <comando>`) como usuarios finales (`lanzador.cmd` sin argumentos) operen el gestor sin contener reglas de negocio ni importar infraestructura directamente.

---

## 3. Alternativas evaluadas

Se evaluó mantener scripts separados en PowerShell/CMD frente a centralizar toda la lógica en Python y dejar `lanzador.cmd` como un envoltorio mínimo. Se eligió centralizar en Python para garantizar portabilidad y pruebas unitarias deterministas.

---

## 4. Comandos y opciones disponibles

| Comando | Función |
|---|---|
| `gtm [--profile P] platform` | Información de sistema, Python y rutas |
| `gtm [--profile P] init` | Crea plantilla `config.json` |
| `gtm [--profile P] doctor [--network]` | Diagnóstico de configuración, clave, firma y red |
| `gtm [--profile P] app verify \| installations \| token \| revoke` | Verificación de App, instalaciones y ciclo F2 de tokens |
| `gtm [--profile P] login \| start \| whoami \| logout` | Sesión OAuth de usuario |
| `gtm [--profile P] exec -- <cmd...>` | Ejecuta subproceso con credenciales en memoria |
| `gtm [--profile P] git-credential {get,store,erase}` | Conector credential helper de Git |
| `gtm [--profile P] menu` | Menú interactivo numerado (0-10) |

---

## 5. Cómo funciona realmente

- `cli.py` analiza argumentos con `argparse`, delega en los casos de uso inyectados en `deps` desde `__main__.py`, emite JSON `gtm/v1` y mapea `AppError` a códigos de salida `0-8`.
- `menu.py` acepta `input_fn` y `output_fn` inyectables para pruebas, detecta identidad Git (`user.name`, `user.email`) y la rama actual antes de hacer `git push` mediante `exec_use_case`.

---

## 6. Algoritmos y reglas

- Regla de dependencia (ADR-0003): `presentation` nunca importa `infrastructure`.
- `gtm exec` retira un `--` inicial si está presente antes de pasar el comando al caso de uso.

---

## 7. Tecnología

Python 3.10+ (`argparse`, `json`, `subprocess`, `sys`).

---

## 8. Riesgos y limitaciones

- Ningún comando de presentación imprime secretos en `stdout` ni `stderr` (salvo `git-credential get`, cuyo protocolo estándar con `git` exige devolver `password=<token>` por `stdout`).

---

## 9. Pruebas

Verificadas en [test_cli.py](../../tests/unit/test_cli.py), [test_doctor.py](../../tests/unit/test_doctor.py), [test_session_store.py](../../tests/unit/test_session_store.py), [test_security.py](../../tests/unit/test_security.py) y [test_architecture.py](../../tests/unit/test_architecture.py).

---

## 10. Evolución

| Fecha | Cambio |
|---|---|
| 2026-12-03 | CLI inicial F0/F1 (`platform`, `app`, `doctor`, `whoami`, `init`) |
| 2026-12-04 | Añadidos `login`, `logout`, `git-credential`, `exec`, `start`, `menu`, `app token`, `app revoke` y `--profile` |
