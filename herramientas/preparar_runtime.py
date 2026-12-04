"""Prepara el runtime portable de Python en `runtime/python/` verificado por SHA-256 (ADR-0002).

Uso:
    python herramientas/preparar_runtime.py --url <URL_HTTPS> --sha256 <SHA256>
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from github_token_manager.infrastructure.tools import download_and_install  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Descarga e instala runtime portable de Python verificado por SHA-256")
    parser.add_argument("--url", required=True, help="URL HTTPS oficial del paquete Python embeddable / standalone")
    parser.add_argument("--sha256", required=True, help="Resumen SHA-256 esperado (64 caracteres hex)")
    parser.add_argument("--filename", help="Nombre alternativo del archivo descargado")
    args = parser.parse_args(argv)

    result = download_and_install(
        args.url,
        args.sha256,
        ROOT,
        target="runtime",
        filename=args.filename,
    )
    print(f"Runtime instalado en: {result['installed_dir']} (SHA-256: {result['sha256']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
