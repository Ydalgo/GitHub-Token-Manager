# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Prueba de la regla de dependencia entre capas (ADR-0003, sección 4.1).

Verifica que ninguna capa importa módulos de capas superiores. En
concreto: la capa de dominio no debe importar nada del propio paquete,
y la capa de aplicación no debe importar infraestructura ni presentación.

La comprobación es textual sobre los `import` y `from`, suficiente para
una regla simple y determinista.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "src" / "github_token_manager"

# Capas que tienen prohibido importar a la izquierda de cada par.
PROHIBIDED: tuple[tuple[str, str], ...] = (
    ("domain", "github_token_manager"),
    ("application", "infrastructure"),
    ("application", "presentation"),
    ("presentation", "infrastructure"),
)


def _imports_for(py_file: Path) -> list[str]:
    text = py_file.read_text(encoding="utf-8")
    found: list[str] = []
    for match in re.finditer(r"^\s*(?:import|from)\s+([A-Za-z0-9_.]+)", text, re.MULTILINE):
        found.append(match.group(1))
    return found


class ArchitectureBoundaryTest(unittest.TestCase):
    def test_no_imports_entre_capas_prohibidas(self) -> None:
        violations: list[str] = []
        for layer_dir in ROOT.iterdir():
            if not layer_dir.is_dir() or layer_dir.name == "__pycache__":
                continue
            layer = layer_dir.name
            for py_file in layer_dir.rglob("*.py"):
                for target in _imports_for(py_file):
                    for source, forbidden in PROHIBIDED:
                        if layer == source and (target == forbidden or target.startswith(forbidden + ".")):
                            violations.append(
                                f"{py_file.relative_to(ROOT)} importa '{target}' (prohibido: {source}->{forbidden})"
                            )
        self.assertEqual(violations, [], "Se violaron las reglas de dependencia:\n" + "\n".join(violations))


if __name__ == "__main__":
    unittest.main()