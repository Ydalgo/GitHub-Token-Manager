# Seguridad - Normas universales

## Proposito
Proteger las credenciales de GitHub y los datos de sesion en todo el ciclo de vida del proyecto. Este documento concreta el estandar universal para un gestor de tokens: su superficie de riesgo principal son las propias credenciales que custodia.

## Contenido
- Cifrado en reposo: sesion y cache cifradas fuera del repositorio (DPAPI en Windows, permisos `0600` en POSIX; [ADR-0006](../docs/DECISIONES/ADR-0006-almacenamiento-sesion-y-perfiles.md)).
- Caducidad: sesion local con TTL de 1 hora y limpieza automatica al caducar.
- Cero secretos en salidas: tokens, JWT y claves PEM nunca aparecen en `stdout`, `stderr`, JSON ni excepciones.
- Inyeccion minima en `exec`: la credencial viaja solo por entorno; `GIT_CONFIG_*` solo cuando el binario es `git`.
- Custodia de claves PEM por niveles y revocacion reforzada ([ADR-0009](../docs/DECISIONES/ADR-0009-custodia-pem-y-revocacion-reforzada.md)).
- Respaldo local append-only con privilegio minimo ([ADR-0007](../docs/DECISIONES/ADR-0007-respaldo-local-append-only-y-privilegio-minimo.md)) y replica en nube cifrada E2EE ([ADR-0008](../docs/DECISIONES/ADR-0008-respaldo-remoto-nube-cifrado.md)).

## Reglas
- Nunca se imprimen, registran ni devuelven secretos en texto plano; las pruebas de seguridad lo verifican ([docs/PRUEBAS/auditoria_seguridad.md](../docs/PRUEBAS/auditoria_seguridad.md)).
- Los perfiles se validan contra path-traversal (`../`, `/`, `\`, espacios, no ASCII) antes de tocar el sistema de ficheros.
- `git-credential` solo acepta protocolo `https` y host `github.com`.
- Las descargas de herramientas exigen HTTPS, verifican SHA-256 antes de instalar y bloquean ZipSlip/TarSlip.
- Las claves privadas nunca se almacenan en claro en el repositorio, la documentacion ni el historial; los fixtures PEM de `tests/` son material falso de prueba.

## Autenticacion con GitHub
- Flujo de dispositivo OAuth (`start`/`login`) para la cuenta; tokens de instalacion temporales (F2) acotados por repositorio y permisos minimos (`app token --repo <owner/name> --perm ..., --save-session`, con caducidad de 1 hora).
- La firma JWT de la GitHub App (RS256) es exigida por la API de GitHub ([ADR-0004](../docs/DECISIONES/ADR-0004-criptografia-firma-jwt.md)); su tratamiento postcuantico se declara en [criptografia.md](criptografia.md).
- Toda operacion `git`/`gh` contra GitHub se ejecuta a traves de `gtm exec -- ...`, sin leer tokens manualmente ni tocar `.git/config`.
- Tras una tarea sensible con token F2 se recomienda revocar (`app revoke` o `exec --revoke-after`).

## Proyectos colaborativos
- Cada persona usa sus propias credenciales de GitHub: credenciales personales e intransferibles, nunca compartidas entre colaboradores ni entre agentes.
- GitHub App acotada por repositorio como metodo habitual; los permisos se piden minimos por tarea (`contents=write`, `pull_requests=write`, `workflows=write` solo cuando hacen falta) y el token caduca a la hora.
- Un perfil GTM por proyecto y persona (`--profile <nombre>`) para aislar configuracion y sesion en equipos compartidos.
- Cada commit de contribucion lleva firma DCO por persona (`git commit -s`); antes de colaborar se comprueba el requisito con `gtm git contrib-check`. Si el repositorio exigiera un CLA en lugar de DCO, solo la persona fisica puede firmarlo: un agente nunca firma un CLA en nombre de nadie.
- Al salir un colaborador se revisan sus accesos e instalaciones de la App, y cada maquina mantiene su respaldo local.

## Verificacion
- Controles y pruebas que los verifican: [docs/PRUEBAS/auditoria_seguridad.md](../docs/PRUEBAS/auditoria_seguridad.md).
- En el CI, `verificar.yml` ejecuta la auditoria de seguridad de NORMA en modo asesor (marca identificadores `token`/`secret`, omnipresentes en este gestor) y bloquea con un escaneo de patrones de secreto reales; los fixtures falsos de `tests/` quedan excluidos del escaneo.
- La declaracion y el plan PQC estan en [criptografia.md](criptografia.md).

## Documentos relacionados
- [UNIVERSALES/criptografia.md](criptografia.md)
- [UNIVERSALES/licencias.md](licencias.md)
- [UNIVERSALES/repositorio.md](repositorio.md)
- [CONTRIBUTING.md](../CONTRIBUTING.md)
- [SIVP.md](../SIVP.md)
