# Inteligencia artificial y agentes - Normas universales

## Proposito
Establecer los limites, controles de seguridad y trazabilidad aplicables al uso de agentes de IA en el desarrollo y operacion de GitHub Token Manager.

## Contenido
- Instrucciones explicitas: cualquier agente que opere en el repositorio debe respetar [AGENTS.md](../AGENTS.md), las reglas globales activas y las decisiones tecnicas aprobadas en `docs/DECISIONES/`.
- Autenticacion segura para agentes: el skill `github-token-manager` (`recursos/antigravity/plugin/`) permite que los agentes ejecuten `git` y `gh` mediante `gtm exec -- ...` sin leer tokens, archivos de sesion ni `.git/config`.
- Privilegio minimo y revocacion: los tokens de instalacion solicitados por un agente se acotan al repositorio y permisos minimos necesarios, caducan en 1 hora y se revocan al finalizar tareas sensibles.
- Proteccion frente a prompt injection y comandos destructivos: allowlist en `exec`, respaldo local append-only previo a operaciones destructivas ([ADR-0007](../docs/DECISIONES/ADR-0007-respaldo-local-append-only-y-privilegio-minimo.md)) y bloqueo de ramas protegidas en `gtm ship`.

## Reglas
- Un agente nunca pide, imprime, copia ni almacena tokens PAT, JWT ni claves privadas PEM en texto plano.
- Un agente nunca firma un CLA legal en nombre de una persona fisica; ante un repositorio con CLA debe detenerse y pedir intervencion humana.
- En repositorios con DCO (como este), los commits generados con asistencia deben llevar `Signed-off-by` (`git commit -s`).
- Ningun cambio tecnico se da por terminado sin verificar sus pruebas automatizadas y actualizar la documentacion correspondiente.
- La responsabilidad final de revision, aprobacion y merge de cambios en la rama principal recae en la persona mantenedora.

## Verificacion
- Pruebas automatizadas en `tests/unit/test_agent_integrator.py` (integracion con editores y agentes), `tests/unit/test_security.py` (ausencia de secretos y bloqueo de comandos no permitidos) y `tests/unit/test_auto_app.py` (permisos minimos y `gtm ship`).
- Verificacion de DCO en pull requests mediante `scripts/verificar_dco.py` en `.github/workflows/verificar.yml`.

## Documentos relacionados
- [AGENTS.md](../AGENTS.md)
- [UNIVERSALES/seguridad.md](seguridad.md)
- [CONTRIBUTING.md](../CONTRIBUTING.md)
- [docs/DECISIONES/ADR-0009-custodia-pem-y-revocacion-reforzada.md](../docs/DECISIONES/ADR-0009-custodia-pem-y-revocacion-reforzada.md)
- [docs/PRUEBAS/estrategia_pruebas.md](../docs/PRUEBAS/estrategia_pruebas.md)
