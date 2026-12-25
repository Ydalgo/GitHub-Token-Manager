# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas del registro canonico de dependencias y anti-deriva de constantes/assets."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from github_token_manager import __version__, dependencias

ROOT = Path(__file__).resolve().parents[2]


class DependenciasRegistryTest(unittest.TestCase):
    def test_version_coincide_con_dependencias(self) -> None:
        self.assertEqual(__version__, dependencias.APP_VERSION)
        self.assertEqual(dependencias.USER_AGENT, f"{dependencias.APP_DIR_NAME}/{dependencias.APP_VERSION}")

    def test_artefactos_runtime_tienen_https_y_sha256_valido(self) -> None:
        self.assertIn("windows-amd64", dependencias.PYTHON_PORTABLE_ARTIFACTS)
        for key, art in dependencias.PYTHON_PORTABLE_ARTIFACTS.items():
            with self.subTest(runtime=key):
                self.assertTrue(art.url.startswith("https://"))
                self.assertRegex(art.sha256, r"^[0-9a-f]{64}$")
                self.assertTrue(art.filename.endswith((".zip", ".tar.gz", ".tgz")))

    def test_asegurar_python_ps1_no_se_desvia_del_registro_canonico(self) -> None:
        ps1_path = ROOT / "herramientas" / "windows" / "asegurar_python.ps1"
        content = ps1_path.read_text(encoding="utf-8")
        art = dependencias.get_runtime_artifact("windows-amd64")
        self.assertIn(art.filename, content)
        self.assertIn(art.url, content)
        self.assertIn(art.sha256, content)

    def test_cli_json_exporta_registro_completo(self) -> None:
        data = dependencias.as_dict()
        self.assertEqual(data["app_version"], dependencias.APP_VERSION)
        self.assertIn("windows-amd64", data["runtime_artifacts"])
        self.assertTrue(len(data["external_tools"]) >= 1)

    def test_infraestructura_sin_user_agent_hardcodeado(self) -> None:
        infra_dir = ROOT / "src" / "github_token_manager" / "infrastructure"
        forbidden = re.compile(r'["\']github-token-manager/\d+\.\d+\.\d+["\']')
        hits: list[str] = []
        for py_file in infra_dir.glob("*.py"):
            text = py_file.read_text(encoding="utf-8")
            if forbidden.search(text):
                hits.append(py_file.name)
        self.assertEqual(hits, [], f"User-Agent hardcodeado encontrado en: {hits}")

    def test_web_assets_existen_y_no_estan_embebidos_en_python(self) -> None:
        web_dir = ROOT / "recursos" / "web"
        for name in ("gtm.css", "gtm.js", "inicio.html", "manifest_redirect.html", "manifest_resultado.html"):
            self.assertTrue((web_dir / name).is_file(), f"Falta asset web: {name}")

        for rel in (
            "src/github_token_manager/infrastructure/web_guide.py",
            "src/github_token_manager/infrastructure/app_manifest.py",
        ):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("<style>", text, f"CSS inline encontrado en {rel}")
            self.assertNotIn("<script>", text, f"JS inline encontrado en {rel}")


if __name__ == "__main__":
    unittest.main()
