# Benchmark de ahorro de tokens — GitHub Token Manager

> Medición reproducible generada por `herramientas/benchmark_tokens.py` (~4 caracteres/token).

| Escenario | Sin GTM (tokens) | Con GTM (tokens) | Ahorro | Llamadas (Sin → Con) |
|---|---:|---:|---:|---:|
| Contexto inicial del agente (documentación completa vs SKILL.md) | 5929 | 251 | **95.77 %** | 4 → 1 |
| Inspección de entorno y credenciales (código OAuth/API vs CLI gtm/v1) | 1737 | 244 | **85.95 %** | 5 → 2 |

**Total:** 7666 tokens sin GTM → **495 tokens con GTM** (ahorro de **7171 tokens / 93.54 %**).

