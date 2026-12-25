# Roadmap — GitHub Token Manager

## 1. Propósito

Plan de evolución por fases del proyecto. Cada fase usa la plantilla [PLANTILLAS/FICHA_ROADMAP.md](PLANTILLAS/FICHA_ROADMAP.md) cuando se desarrolla en detalle. El historial de cambios entregados está en [CHANGELOG.md](../CHANGELOG.md) y la estrategia de pruebas en [PRUEBAS/estrategia_pruebas.md](PRUEBAS/estrategia_pruebas.md).

## 2. Fases

### Fase 0 — Fundamentos y diseno
- [x] Estructura inicial del repositorio, convenciones documentales y plantillas (`FICHA_TECNICA`, `FICHA_IDEA`).
- [x] Decisiones fundacionales: dependencias y aislamiento (ADR-0001), lenguaje/runtime/portabilidad (ADR-0002), arquitectura modular por capas (ADR-0003), firma JWT (ADR-0004).

### Fase 1 — Implementacion funcional (v0.1)
- [x] `FileSessionStore` con DPAPI/`0600` y TTL de sesion ([ADR-0006](DECISIONES/ADR-0006-almacenamiento-sesion-y-perfiles.md)).
- [x] Comandos `start`, `logout`, `git-credential`, `exec` y menu interactivo.
- [x] Ciclo F2 completo de tokens temporales de instalacion (`app token`, cache cifrada, `app revoke`).
- [x] Perfiles multi-proyecto, herramientas con verificacion SHA-256 y CI multiplataforma (`ci.yml`).
- Versión de referencia: **0.1.0 (2026-12-04)** en [CHANGELOG.md](../CHANGELOG.md).

### Fase 2 — Seguridad, respaldo y nube
- [x] Respaldo local append-only con privilegio minimo ([ADR-0007](DECISIONES/ADR-0007-respaldo-local-append-only-y-privilegio-minimo.md)).
- [x] Respaldo remoto cifrado E2EE y conectores nativos ([ADR-0008](DECISIONES/ADR-0008-respaldo-remoto-nube-cifrado.md), [ADR-0010](DECISIONES/ADR-0010-conectores-nube-nativos-nextcloud-r2-s3-y-sincronizacion-automatica.md)).
- [x] Custodia PEM por niveles y revocacion reforzada ([ADR-0009](DECISIONES/ADR-0009-custodia-pem-y-revocacion-reforzada.md)).
- [x] Auditoria de seguridad automatizada en verde ([PRUEBAS/auditoria_seguridad.md](PRUEBAS/auditoria_seguridad.md)).

### Fase 3 — Adopcion del estandar NORMA
- [x] `norma adoptar` aplicado sobre el proyecto: [PR #1](https://github.com/Ydalgo/GitHub-Token-Manager/pull/1) mergeado el 2026-12-10 (merge commit `c256269` en `main`; SPDX en el codigo, `.gitattributes`/`.editorconfig`/`scripts/verificar_dco.py`/`.norma/config.json`).
- [x] Migracion documental a las zonas: documentos obligatorios del estandar (`CHECKLIST`, `GLOSARIO`, `INDICE`, `AREAS`, `SIVP`, `UNIVERSALES/`, `PROCEDIMIENTOS/`, `VERIFICACION/`, `docs/ROADMAP.md`) y arquitectura general en [UNIVERSALES/arquitectura.md](../UNIVERSALES/arquitectura.md).
- [x] Activacion del workflow `verificar.yml` (auditoria documental bloqueante; seguridad asesora por falsos positivos del auditor sobre identificadores `token`/`secret`).
- [ ] Ejecutar el plan de migracion postcuantica declarado en [UNIVERSALES/criptografia.md](../UNIVERSALES/criptografia.md).
- [x] Escaneo de dependencias y vulnerabilidades en el CI (`PyJWT`, `cryptography`) mediante `pip-audit` en `ci.yml`.

### Fase 3.1 — Ciclo de vida global y ahorro de tokens (v0.3.1)
- [x] Instalacion global no-editable (`gtm.exe`), puntero `config.json["project_root"]`, `setup`/`update`/`doctor`/`uninstall` y autoactualizacion con TTL de 24 h.
- [x] Alias `gtm status`, errores `argparse` compactos sin volcado de `usage:`, metricas locales (`gtm stats`) y deteccion afinada de CLA con sugerencias accionables.
- [x] Version de referencia: **0.3.1 (2026-12-25)** en [CHANGELOG.md](../CHANGELOG.md).

### Fase 4 — Portabilidad y runtime
- [ ] Runtime embebido de CPython (pendiente segun [PRUEBAS/estrategia_pruebas.md](PRUEBAS/estrategia_pruebas.md); ADR-0002).
- [ ] Port a Rust en desarrollo en la rama `feat/rust-port` (no integrada en `main`).
- [ ] Verificacion local en Ubuntu (Docker) del arranque con runtime.

### Fase 5 — Consolidacion
- [ ] Baterias SIVP completas (rendimiento, despliegue, dependencias) y cobertura registrada.
- [ ] Primera version estable publicada a partir de la 0.1.0.

## 3. Estado actual

La Fase 2 y la Fase 3.1 (v0.3.1, 2026-12-25) estan completadas y reflejadas en [CHANGELOG.md](../CHANGELOG.md): `gtm` se instala de forma global no-editable con ciclo de vida unificado, metricas locales (`gtm stats`), alias `gtm status` y errores compactos. La migracion postcuantica y el escaneo de dependencias en CI siguen en hoja de ruta.

## 4. Documentos relacionados

- [CHANGELOG.md](../CHANGELOG.md)
- [UNIVERSALES/arquitectura.md](../UNIVERSALES/arquitectura.md)
- [PRUEBAS/estrategia_pruebas.md](PRUEBAS/estrategia_pruebas.md)
- [PLANTILLAS/FICHA_ROADMAP.md](PLANTILLAS/FICHA_ROADMAP.md)
- [DECISIONES/README.md](DECISIONES/README.md)
