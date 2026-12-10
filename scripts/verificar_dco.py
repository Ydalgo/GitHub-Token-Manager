# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Verifica la certificacion DCO (Signed-off-by) en un rango de commits."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from typing import List, Optional, Tuple

FIRMA_DCO = re.compile(
    r"^Signed-off-by:\s+.+\s+<[^<>\s]+@[^<>\s]+>\s*$",
    re.MULTILINE,
)
SHA_CERO = "0" * 40


def _git(*args: str) -> str:
    resultado = subprocess.run(
        ["git", *args],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return resultado.stdout


def _existe_commit(ref: str) -> bool:
    return (
        subprocess.run(
            ["git", "cat-file", "-e", f"{ref}^{{commit}}"],
            capture_output=True,
        ).returncode
        == 0
    )


def _tiene_padre(ref: str) -> bool:
    return (
        subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", f"{ref}^"],
            capture_output=True,
        ).returncode
        == 0
    )


def _rango(base: str, head: str) -> str:
    if base and base != SHA_CERO and _existe_commit(base):
        return f"{base}..{head}"
    if _tiene_padre(head):
        return f"{head}~1..{head}"
    return head


def _commits(rango: str) -> List[str]:
    salida = _git("rev-list", "--no-merges", rango)
    return [linea.strip() for linea in salida.splitlines() if linea.strip()]


def _asunto(sha: str) -> str:
    return _git("log", "-1", "--format=%s", sha).strip()


def verificar(base: str, head: str) -> Tuple[List[str], int]:
    commits = _commits(_rango(base, head))
    fallidos = [
        sha
        for sha in commits
        if not FIRMA_DCO.search(_git("log", "-1", "--format=%B", sha))
    ]
    return fallidos, len(commits)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="", help="Commit base del rango (exclusivo).")
    parser.add_argument("--head", default="HEAD", help="Commit final del rango (inclusivo).")
    args = parser.parse_args(argv)

    try:
        fallidos, total = verificar(args.base, args.head)
    except subprocess.CalledProcessError as exc:
        detalle = (exc.stderr or "").strip()
        print(f"Error al ejecutar git: {detalle or exc}", file=sys.stderr)
        return 2

    if not total:
        print("DCO: no hay commits que verificar.")
        return 0

    if fallidos:
        unidad = "commit" if total == 1 else "commits"
        print(
            f"DCO: {len(fallidos)} de {total} {unidad} sin firma Signed-off-by:",
            file=sys.stderr,
        )
        for sha in fallidos:
            print(f"  {sha[:7]} {_asunto(sha)}", file=sys.stderr)
        print(
            "\nAnade la firma con 'git commit -s' o 'git rebase --signoff <base>'.",
            file=sys.stderr,
        )
        return 1

    if total == 1:
        print("DCO: 1 commit verificado con Signed-off-by.")
    else:
        print(f"DCO: {total} commits verificados, todos con Signed-off-by.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
