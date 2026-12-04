"""Benchmark reproducible del ahorro de contexto/tokens con GitHub Token Manager.

Mide de forma determinista y verificable el tamaño en bytes, caracteres y
tokens estimados (~4 caracteres/token) que un agente de IA necesita cargar
para autenticarse y operar con GitHub sin GTM frente a usar el plugin/skill
y las salidas compactas `gtm/v1` de GitHub Token Manager.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from github_token_manager.infrastructure.agent_integrator import _skill_markdown


def _estimate_tokens(text: str) -> int:
    """Estimación estándar (~4 caracteres por token en texto/código mixto)."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def _measure_cli(project_root: Path, *args: str) -> tuple[float, str]:
    import os

    env = dict(os.environ)
    env["PYTHONPATH"] = str(project_root / "src")
    t0 = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, "-m", "github_token_manager", *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=15,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    output = proc.stdout or proc.stderr
    return elapsed_ms, output


def run_benchmark(project_root: Path) -> dict:
    """Ejecuta la comparativa real sobre archivos y comandos del repositorio."""
    readme = (project_root / "README.md").read_text(encoding="utf-8")
    arch = (project_root / "docs" / "ARQUITECTURA.md").read_text(encoding="utf-8")
    oauth_code = (project_root / "src" / "github_token_manager" / "infrastructure" / "oauth.py").read_text(encoding="utf-8")
    github_api_code = (project_root / "src" / "github_token_manager" / "infrastructure" / "github_api.py").read_text(encoding="utf-8")

    # Escenario 1: Contexto de arranque para que un agente entienda cómo operar con GitHub.
    baseline_context = readme + "\n" + arch
    gtm_skill_context = _skill_markdown('"lanzador.cmd"')

    # Escenario 2: Contexto técnico si el agente tuviera que implementar/depurar OAuth + API.
    baseline_impl_context = oauth_code + "\n" + github_api_code
    ms_platform, out_platform = _measure_cli(project_root, "platform")
    ms_tools, out_tools = _measure_cli(project_root, "tools", "status")
    gtm_runtime_output = out_platform + "\n" + out_tools

    scenarios = [
        {
            "name": "Contexto inicial del agente (documentación completa vs SKILL.md)",
            "without_gtm_chars": len(baseline_context),
            "without_gtm_tokens": _estimate_tokens(baseline_context),
            "with_gtm_chars": len(gtm_skill_context),
            "with_gtm_tokens": _estimate_tokens(gtm_skill_context),
            "calls_without_gtm": 4,
            "calls_with_gtm": 1,
        },
        {
            "name": "Inspección de entorno y credenciales (código OAuth/API vs CLI gtm/v1)",
            "without_gtm_chars": len(baseline_impl_context),
            "without_gtm_tokens": _estimate_tokens(baseline_impl_context),
            "with_gtm_chars": len(gtm_runtime_output),
            "with_gtm_tokens": _estimate_tokens(gtm_runtime_output),
            "calls_without_gtm": 5,
            "calls_with_gtm": 2,
            "gtm_latency_ms": round(ms_platform + ms_tools, 2),
        },
    ]

    for sc in scenarios:
        base_t = sc["without_gtm_tokens"]
        gtm_t = sc["with_gtm_tokens"]
        sc["token_savings_pct"] = round(((base_t - gtm_t) / base_t) * 100.0, 2) if base_t else 0.0

    total_without = sum(s["without_gtm_tokens"] for s in scenarios)
    total_with = sum(s["with_gtm_tokens"] for s in scenarios)
    total_savings = round(((total_without - total_with) / total_without) * 100.0, 2) if total_without else 0.0

    return {
        "schema": "gtm/benchmark-v1",
        "scenarios": scenarios,
        "summary": {
            "total_tokens_without_gtm": total_without,
            "total_tokens_with_gtm": total_with,
            "total_tokens_saved": total_without - total_with,
            "total_savings_pct": total_savings,
        },
    }


def format_markdown(report: dict) -> str:
    lines = [
        "# Benchmark de ahorro de tokens — GitHub Token Manager",
        "",
        "> Medición reproducible generada por `herramientas/benchmark_tokens.py` (~4 caracteres/token).",
        "",
        "| Escenario | Sin GTM (tokens) | Con GTM (tokens) | Ahorro | Llamadas (Sin → Con) |",
        "|---|---:|---:|---:|---:|",
    ]
    for sc in report["scenarios"]:
        lines.append(
            f"| {sc['name']} | {sc['without_gtm_tokens']} | {sc['with_gtm_tokens']} | "
            f"**{sc['token_savings_pct']} %** | {sc['calls_without_gtm']} → {sc['calls_with_gtm']} |"
        )
    s = report["summary"]
    lines.extend([
        "",
        f"**Total:** {s['total_tokens_without_gtm']} tokens sin GTM → **{s['total_tokens_with_gtm']} tokens con GTM** "
        f"(ahorro de **{s['total_tokens_saved']} tokens / {s['total_savings_pct']} %**).",
        "",
    ])
    return "\n".join(lines)


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    data = run_benchmark(root)
    if "--markdown" in sys.argv:
        print(format_markdown(data))
    else:
        print(json.dumps(data, ensure_ascii=False, indent=2))
