# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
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

from github_token_manager.dependencias import get_runtime_artifact  # noqa: E402
from github_token_manager.infrastructure.tools import download_and_install  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Descarga e instala runtime portable de Python verificado por SHA-256")
    parser.add_argument("--runtime", default="windows-amd64", help="Clave en dependencias.py (defecto: windows-amd64)")
    parser.add_argument("--url", help="URL HTTPS oficial alternativa del paquete Python embeddable / standalone")
    parser.add_argument("--sha256", help="Resumen SHA-256 esperado (64 caracteres hex)")
    parser.add_argument("--filename", help="Nombre alternativo del archivo descargado")
    args = parser.parse_args(argv)

    if args.url and args.sha256:
        url = args.url
        sha256 = args.sha256
        filename = args.filename
    else:
        artifact = get_runtime_artifact(args.runtime)
        url = args.url or artifact.url
        sha256 = args.sha256 or artifact.sha256
        filename = args.filename or artifact.filename

    result = download_and_install(
        url,
        sha256,
        ROOT,
        target="runtime",
        filename=filename,
    )
    # Python embeddable en Windows usa `python*._pth` e ignora PYTHONPATH si no se incluye `..\..\src`.
    # Mantenemos `#import site` desactivado para aislar el runtime embebido del sistema (ADR-0002).
    installed_dir = Path(result["installed_to"])
    for pth_file in installed_dir.glob("python*._pth"):
        lines = [ln.rstrip("\r\n") for ln in pth_file.read_text(encoding="utf-8-sig").splitlines()]
        lines = ["..\\..\\src" if ln == "../../src" else ln for ln in lines]
        if "..\\..\\src" not in lines:
            lines.insert(0, "..\\..\\src")
        pth_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Runtime instalado en: {result['installed_to']} (SHA-256: {result['sha256']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
