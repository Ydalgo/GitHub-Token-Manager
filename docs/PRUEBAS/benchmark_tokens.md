# Benchmark de ahorro de tokens y tiempo — GitHub Token Manager

> Medición reproducible generada por `herramientas/benchmark_tokens.py` (~4 caracteres/token; tiempo estimado de agente con 50 tok/s y 1.5 s de ida y vuelta por llamada + latencia real de subprocesos).

| Escenario | Sin GTM (tokens) | Con GTM (tokens) | Ahorro tokens | Sin GTM (s) | Con GTM (s) | Ahorro tiempo | Llamadas |
|---|---:|---:|---:|---:|---:|---:|---:|
| Contexto inicial del agente (documentación completa vs SKILL.md) | 5929 | 251 | **95.77 %** | 124.58 s | 6.52 s | **94.77 %** | 4 → 1 |
| Inspección de entorno y credenciales (código OAuth/API vs CLI gtm/v1) | 1737 | 244 | **85.95 %** | 42.24 s | 9.46 s | **77.6 %** | 5 → 2 |

**Total tokens:** 7666 sin GTM → **495 con GTM** (ahorro de **7171 tokens / 93.54 %**).

**Total tiempo estimado:** 166.82 s sin GTM → **15.98 s con GTM** (ahorro de **150.84 s / 90.42 %**).

