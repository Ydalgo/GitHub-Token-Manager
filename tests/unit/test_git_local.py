# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas de compatibilidad con Git local (comprobación, instalación y configuración)."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import subprocess
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

from github_token_manager.application.use_cases import LocalGitUseCase
from github_token_manager.errors import UsageError
from github_token_manager.infrastructure.git_local import (
    check_contribution_policy,
    check_git_installation,
    configure_git_identity,
    install_git_optional,
)
from github_token_manager.presentation.cli import run

_TMP_ROOT = Path(__file__).resolve().parents[2] / "tmp_tests"


class LocalGitTest(unittest.TestCase):
    def setUp(self) -> None:
        _TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.dir = _TMP_ROOT / f"gitlocal_{uuid4().hex}"
        self.dir.mkdir(parents=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_status_detecta_git_y_configure_guarda_identidad_local(self) -> None:
        repo = self.dir / "repo"
        repo.mkdir()
        init = subprocess.run(["git", "init"], cwd=str(repo), capture_output=True, text=True)
        if init.returncode != 0:
            self.skipTest("git no disponible en este entorno")

        uc = LocalGitUseCase(check_git_installation, install_git_optional, configure_git_identity, self.dir)
        out_status = io.StringIO()
        code = run(["git", "status"], deps={"local_git_use_case": uc, "stdout": out_status, "stderr": io.StringIO()})
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out_status.getvalue())["data"]["installed"])

        out_cfg = io.StringIO()
        code_cfg = run(
            ["git", "configure", "--name", "Ada Lovelace", "--email", "ada@example.org", "--dir", str(repo)],
            deps={"local_git_use_case": uc, "stdout": out_cfg, "stderr": io.StringIO()},
        )
        self.assertEqual(code_cfg, 0)
        cfg_data = json.loads(out_cfg.getvalue())["data"]
        self.assertTrue(cfg_data["configured"])
        self.assertEqual(cfg_data["user_name"], "Ada Lovelace")

        got = subprocess.run(["git", "config", "--local", "user.name"], cwd=str(repo), capture_output=True, text=True)
        self.assertEqual(got.stdout.strip(), "Ada Lovelace")

    def test_configure_rechaza_datos_vacios_o_scope_invalido(self) -> None:
        with self.assertRaises(UsageError):
            configure_git_identity("", "a@b.c")
        with self.assertRaises(UsageError):
            configure_git_identity("Ana", "a@b.c", scope="otro")

    def test_install_opcional_verificada_sha256(self) -> None:
        pkg = self.dir / "mingit.zip"
        with zipfile.ZipFile(pkg, "w") as zf:
            zf.writestr("cmd/git.txt", "git-simulado")
        data = pkg.read_bytes()
        sha = hashlib.sha256(data).hexdigest()

        class _Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args) -> None:
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            proj = self.dir / "proj"
            proj.mkdir()
            uc = LocalGitUseCase(check_git_installation, install_git_optional, configure_git_identity, proj)
            out = io.StringIO()
            code = run(
                ["git", "install", "--url", f"http://127.0.0.1:{server.server_address[1]}/mingit.zip", "--sha256", sha],
                deps={"local_git_use_case": uc, "stdout": out, "stderr": io.StringIO()},
            )
            self.assertEqual(code, 0)
            self.assertTrue((proj / "binarios" / "cmd" / "git.txt").is_file())
            self.assertTrue(json.loads(out.getvalue())["data"]["verified"])
        finally:
            server.shutdown()
            server.server_close()

    def test_contrib_check_detecta_dco_cla_y_activa_signoff(self) -> None:
        repo = self.dir / "ext_repo"
        (repo / ".github").mkdir(parents=True)
        init = subprocess.run(["git", "init"], cwd=str(repo), capture_output=True, text=True)
        if init.returncode != 0:
            self.skipTest("git no disponible en este entorno")

        (repo / "CONTRIBUTING.md").write_text(
            "All commits must include a Signed-off-by line (Developer Certificate of Origin).\n"
            "Contributors must also sign our Contributor License Agreement via cla-assistant.\n",
            encoding="utf-8",
        )
        uc = LocalGitUseCase(
            check_git_installation,
            install_git_optional,
            configure_git_identity,
            self.dir,
            contrib_checker=check_contribution_policy,
        )
        out = io.StringIO()
        code = run(["git", "contrib-check", "--dir", str(repo)], deps={"local_git_use_case": uc, "stdout": out, "stderr": io.StringIO()})
        self.assertEqual(code, 0)
        data = json.loads(out.getvalue())["data"]
        self.assertTrue(data["dco_detected"])
        self.assertTrue(data["cla_detected"])
        self.assertTrue(data["requires_human_cla_signature"])

        out_cfg = io.StringIO()
        code_cfg = run(
            ["git", "configure", "--name", "Ada", "--email", "ada@example.org", "--dir", str(repo), "--signoff"],
            deps={"local_git_use_case": uc, "stdout": out_cfg, "stderr": io.StringIO()},
        )
        self.assertEqual(code_cfg, 0)
        so = subprocess.run(["git", "config", "--local", "format.signoff"], cwd=str(repo), capture_output=True, text=True)
        self.assertEqual(so.stdout.strip(), "true")

    def test_contrib_check_ignora_menciones_negadas_de_cla_y_reporta_fuente(self) -> None:
        repo_neg = self.dir / "repo_neg"
        repo_neg.mkdir(parents=True)
        (repo_neg / "CONTRIBUTING.md").write_text(
            "Este proyecto usa DCO (Signed-off-by) y no exige CLA.\n"
            "Does not require a CLA or Contributor License Agreement.\n",
            encoding="utf-8",
        )
        policy_neg = check_contribution_policy(repo_dir=str(repo_neg))
        self.assertTrue(policy_neg["dco_detected"])
        self.assertFalse(policy_neg["cla_detected"])
        self.assertIsNone(policy_neg["cla_source"])

        repo_real = self.dir / "repo_real"
        repo_real.mkdir(parents=True)
        (repo_real / "CONTRIBUTING.md").write_text(
            "Linea 1\nContributors must sign our CLA before merging.\n",
            encoding="utf-8",
        )
        policy_real = check_contribution_policy(repo_dir=str(repo_real))
        self.assertTrue(policy_real["cla_detected"])
        self.assertEqual(policy_real["cla_source"], "CONTRIBUTING.md:2")

    def test_git_summary_incluye_archivos_y_prohibidos(self) -> None:
        from github_token_manager.infrastructure.git_local import get_git_summary

        repo = self.dir / "summary_repo"
        repo.mkdir()
        init = subprocess.run(["git", "init"], cwd=str(repo), capture_output=True, text=True)
        if init.returncode != 0:
            self.skipTest("git no disponible en este entorno")
        subprocess.run(["git", "config", "user.name", "Ada"], cwd=str(repo), capture_output=True)
        subprocess.run(["git", "config", "user.email", "ada@example.org"], cwd=str(repo), capture_output=True)
        (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "app.py"], cwd=str(repo), capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), capture_output=True)
        (repo / "app.py").write_text("x = 2\n", encoding="utf-8")
        (repo / "staged.py").write_text("y = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "staged.py"], cwd=str(repo), capture_output=True)
        (repo / "new.py").write_text("z = 1\n", encoding="utf-8")
        (repo / "local.db").write_text("sqlite", encoding="utf-8")

        summary = get_git_summary(repo_dir=str(repo))
        self.assertEqual(summary["staged"], ["staged.py"])
        self.assertEqual(summary["modified"], ["app.py"])
        self.assertIn("new.py", summary["untracked"])
        self.assertIn("local.db", summary["untracked"])
        self.assertEqual(summary["forbidden"], ["local.db"])
        self.assertFalse(summary["files_truncated"])


if __name__ == "__main__":
    unittest.main()
