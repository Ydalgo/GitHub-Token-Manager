# Licencias - Normas universales

## Proposito
Definir como se licencia este proyecto dentro del estandar universal.

## Contenido
- Licencia dual **EUPL-1.2 o AGPL-3.0-or-later** (preset `dual-eupl-agpl` en `.norma/config.json`), con la explicacion completa en [LICENSING.md](../LICENSING.md).
- Ficheros de licencia en la raiz: `LICENSE`, `LICENSE-EUPL-1.2.txt`, `LICENSE-AGPL-3.0.txt`, `LICENSING.md` y `NOTICE`.
- Certificacion DCO para contribuciones; sin CLA salvo declaracion expresa.
- Personalizacion por proyecto via `.norma/config.json`.

## Reglas
- La licencia se declara de forma visible en el repositorio y en el README; la eleccion entre EUPL-1.2 y AGPL-3.0-or-later se hace por uso (ver [LICENSING.md](../LICENSING.md)).
- Se conservan los avisos de copyright y el contenido de `NOTICE`, y se senalan las modificaciones y su fecha.
- Toda contribucion externa lleva firma DCO (`git commit -s`); no se exige CLA.
- Las dependencias deben ser compatibles con la licencia elegida (PyJWT y `cryptography`, sin copyleft incompatible).
- Los nombres del proyecto no se usan para respaldar versiones derivadas.

## Personalizacion
- `.norma/config.json` admite `licencia: {preset, autor, anio, repositorio_url}`; preset actual: `dual-eupl-agpl`.
- Aplicar un preset: `norma licencia aplicar <preset> --repo .` (por defecto, `dual-eupl-agpl-only`). No destructivo sin `--force`: los ficheros existentes se conservan.
- Listar presets y preset actual: `norma licencia listar`.

## Documentos relacionados
- [UNIVERSALES/repositorio.md](repositorio.md)
- [UNIVERSALES/seguridad.md](seguridad.md)
- [LICENSING.md](../LICENSING.md)
- [CONTRIBUTING.md](../CONTRIBUTING.md)
- [DCO](../DCO)
