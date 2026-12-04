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
    # Python embeddable en Windows usa `python*._pth` e ignora PYTHONPATH si no se incluye `../../src`.
    installed_dir = Path(result["installed_to"])
    for pth_file in installed_dir.glob("python*._pth"):
        lines = [ln.rstrip("\r\n") for ln in pth_file.read_text(encoding="utf-8").splitlines()]
        new_lines: list[str] = []
        for ln in lines:
            if ln.strip() == "#import site":
                new_lines.append("import site")
            else:
                new_lines.append(ln)
        if "../../src" not in new_lines and "..\\..\\src" not in new_lines:
            new_lines.insert(0, "../../src")
        pth_file.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    print(f"Runtime instalado en: {result['installed_to']} (SHA-256: {result['sha256']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
