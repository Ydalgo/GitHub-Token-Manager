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


def _find_rust_binary(project_root: Path) -> Path | None:
    candidates = [
        project_root / "compilaciones" / "gtm-windows-x86_64.exe",
        project_root / "src" / "rust" / "target" / "release" / "gtm.exe",
        project_root / "compilaciones" / "gtm-linux-x86_64",
        project_root / "src" / "rust" / "target" / "release" / "gtm",
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def _measure_cli(project_root: Path, *args: str, runtime: str = "python") -> tuple[float, str]:
    import os

    env = dict(os.environ)
    if runtime == "rust":
        rust_bin = _find_rust_binary(project_root)
        if rust_bin is None:
            raise FileNotFoundError("No se encontró el binario Rust compilado.")
        cmd = [str(rust_bin), *args]
    else:
        env["PYTHONPATH"] = str(project_root / "src")
        cmd = [sys.executable, "-m", "github_token_manager", *args]
    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=15,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    output = proc.stdout or proc.stderr
    return elapsed_ms, output


def run_benchmark(project_root: Path, runtime: str = "python") -> dict:
    """Ejecuta la comparativa real sobre archivos y comandos del repositorio."""
    readme = (project_root / "README.md").read_text(encoding="utf-8")
    arch = (project_root / "docs" / "ARQUITECTURA.md").read_text(encoding="utf-8")
    oauth_code = (project_root / "src" / "github_token_manager" / "infrastructure" / "oauth.py").read_text(encoding="utf-8")
    github_api_code = (project_root / "src" / "github_token_manager" / "infrastructure" / "github_api.py").read_text(encoding="utf-8")

    # Escenario 1: Contexto de arranque para que un agente entienda cómo operar con GitHub.
    t0_base1 = time.perf_counter()
    baseline_context = (
        (project_root / "README.md").read_text(encoding="utf-8")
        + "\n"
        + (project_root / "docs" / "ARQUITECTURA.md").read_text(encoding="utf-8")
    )
    ms_base1 = (time.perf_counter() - t0_base1) * 1000.0
    t0_gtm1 = time.perf_counter()
    gtm_skill_context = _skill_markdown('"lanzador.cmd"')
    ms_gtm1 = (time.perf_counter() - t0_gtm1) * 1000.0

    # Escenario 2: Contexto técnico si el agente tuviera que implementar/depurar OAuth + API.
    t0_base2 = time.perf_counter()
    baseline_impl_context = (
        (project_root / "src" / "github_token_manager" / "infrastructure" / "oauth.py").read_text(encoding="utf-8")
        + "\n"
        + (project_root / "src" / "github_token_manager" / "infrastructure" / "github_api.py").read_text(encoding="utf-8")
    )
    ms_base2 = (time.perf_counter() - t0_base2) * 1000.0
    ms_platform, out_platform = _measure_cli(project_root, "platform", runtime=runtime)
    ms_tools, out_tools = _measure_cli(project_root, "tools", "status", runtime=runtime)
    gtm_runtime_output = out_platform + "\n" + out_tools
    ms_gtm2 = ms_platform + ms_tools

    # Estimación conservadora de tiempo total de agente (IO/proceso medido + tiempo de generación LLM a ~50 tok/s + 1.5s/llamada extra).
    llm_tok_per_sec = 50.0
    roundtrip_sec = 1.5
    est_sec_without_1 = (ms_base1 / 1000.0) + (_estimate_tokens(baseline_context) / llm_tok_per_sec) + (4 * roundtrip_sec)
    est_sec_with_1 = (ms_gtm1 / 1000.0) + (_estimate_tokens(gtm_skill_context) / llm_tok_per_sec) + (1 * roundtrip_sec)
    est_sec_without_2 = (ms_base2 / 1000.0) + (_estimate_tokens(baseline_impl_context) / llm_tok_per_sec) + (5 * roundtrip_sec)
    est_sec_with_2 = (ms_gtm2 / 1000.0) + (_estimate_tokens(gtm_runtime_output) / llm_tok_per_sec) + (2 * roundtrip_sec)

    scenarios = [
        {
            "name": "Contexto inicial del agente (documentación completa vs SKILL.md)",
            "without_gtm_chars": len(baseline_context),
            "without_gtm_tokens": _estimate_tokens(baseline_context),
            "with_gtm_chars": len(gtm_skill_context),
            "with_gtm_tokens": _estimate_tokens(gtm_skill_context),
            "calls_without_gtm": 4,
            "calls_with_gtm": 1,
            "time_without_gtm_s": round(est_sec_without_1, 2),
            "time_with_gtm_s": round(est_sec_with_1, 2),
        },
        {
            "name": "Inspección de entorno y credenciales (código OAuth/API vs CLI gtm/v1)",
            "without_gtm_chars": len(baseline_impl_context),
            "without_gtm_tokens": _estimate_tokens(baseline_impl_context),
            "with_gtm_chars": len(gtm_runtime_output),
            "with_gtm_tokens": _estimate_tokens(gtm_runtime_output),
            "calls_without_gtm": 5,
            "calls_with_gtm": 2,
            "gtm_latency_ms": round(ms_gtm2, 2),
            "time_without_gtm_s": round(est_sec_without_2, 2),
            "time_with_gtm_s": round(est_sec_with_2, 2),
        },
    ]

    for sc in scenarios:
        base_t = sc["without_gtm_tokens"]
        gtm_t = sc["with_gtm_tokens"]
        sc["token_savings_pct"] = round(((base_t - gtm_t) / base_t) * 100.0, 2) if base_t else 0.0
        t_base = sc["time_without_gtm_s"]
        t_gtm = sc["time_with_gtm_s"]
        sc["time_savings_pct"] = round(((t_base - t_gtm) / t_base) * 100.0, 2) if t_base else 0.0

    total_without = sum(s["without_gtm_tokens"] for s in scenarios)
    total_with = sum(s["with_gtm_tokens"] for s in scenarios)
    total_savings = round(((total_without - total_with) / total_without) * 100.0, 2) if total_without else 0.0
    total_time_without = round(sum(s["time_without_gtm_s"] for s in scenarios), 2)
    total_time_with = round(sum(s["time_with_gtm_s"] for s in scenarios), 2)
    total_time_savings = round(((total_time_without - total_time_with) / total_time_without) * 100.0, 2) if total_time_without else 0.0

    return {
        "schema": "gtm/benchmark-v1",
        "runtime": runtime,
        "scenarios": scenarios,
        "summary": {
            "total_tokens_without_gtm": total_without,
            "total_tokens_with_gtm": total_with,
            "total_tokens_saved": total_without - total_with,
            "total_savings_pct": total_savings,
            "total_time_without_gtm_s": total_time_without,
            "total_time_with_gtm_s": total_time_with,
            "total_time_saved_s": round(total_time_without - total_time_with, 2),
            "total_time_savings_pct": total_time_savings,
        },
    }


def format_markdown(report: dict) -> str:
    lines = [
        "# Benchmark de ahorro de tokens y tiempo — GitHub Token Manager",
        "",
        "> Medición reproducible generada por `herramientas/benchmark_tokens.py` (~4 caracteres/token; tiempo estimado de agente con 50 tok/s y 1.5 s de ida y vuelta por llamada + latencia real de subprocesos).",
        "",
        "| Escenario | Sin GTM (tokens) | Con GTM (tokens) | Ahorro tokens | Sin GTM (s) | Con GTM (s) | Ahorro tiempo | Llamadas |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for sc in report["scenarios"]:
        lines.append(
            f"| {sc['name']} | {sc['without_gtm_tokens']} | {sc['with_gtm_tokens']} | "
            f"**{sc['token_savings_pct']} %** | {sc['time_without_gtm_s']} s | {sc['time_with_gtm_s']} s | "
            f"**{sc['time_savings_pct']} %** | {sc['calls_without_gtm']} → {sc['calls_with_gtm']} |"
        )
    s = report["summary"]
    lines.extend([
        "",
        f"**Total tokens:** {s['total_tokens_without_gtm']} sin GTM → **{s['total_tokens_with_gtm']} con GTM** "
        f"(ahorro de **{s['total_tokens_saved']} tokens / {s['total_savings_pct']} %**).",
        "",
        f"**Total tiempo estimado:** {s['total_time_without_gtm_s']} s sin GTM → **{s['total_time_with_gtm_s']} s con GTM** "
        f"(ahorro de **{s['total_time_saved_s']} s / {s['total_time_savings_pct']} %**).",
        "",
    ])
    return "\n".join(lines)


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    if "--compare" in sys.argv:
        py_data = run_benchmark(root, runtime="python")
        rs_data = run_benchmark(root, runtime="rust")
        print(json.dumps({"python": py_data, "rust": rs_data}, ensure_ascii=False, indent=2))
    else:
        rt = "rust" if "--rust" in sys.argv else "python"
        data = run_benchmark(root, runtime=rt)
        if "--markdown" in sys.argv:
            print(format_markdown(data))
        else:
            print(json.dumps(data, ensure_ascii=False, indent=2))
