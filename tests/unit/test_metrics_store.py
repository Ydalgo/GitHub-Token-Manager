# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas unitarias de MetricsStore y el subcomando `gtm stats`."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path

from github_token_manager.infrastructure.metrics_store import MetricsStore
from github_token_manager.presentation.cli import run


class MetricsStoreTest(unittest.TestCase):
    def test_record_y_summary_beneficios_y_costes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = MetricsStore(tmp)
            store.record("status", ok=True, duration_ms=120, output_bytes=160)
            store.record("ship", ok=True, duration_ms=900, output_bytes=200)
            store.record("exec", ok=False, duration_ms=50, output_bytes=80)

            summary = store.summary(limit_recent=5)
            self.assertEqual(summary["total_calls"], 3)
            self.assertEqual(summary["ok_calls"], 2)
            self.assertEqual(summary["failed_calls"], 1)
            self.assertEqual(summary["beneficios"]["comandos_evitados"], 3)
            self.assertEqual(summary["beneficios"]["tokens_ahorrados_estimados"], 320)
            self.assertEqual(summary["costes"]["latencia_total_ms"], 1070)
            self.assertIn("ship", summary["por_comando"])

    def test_cli_stats_devuelve_esquema_v1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = MetricsStore(tmp)
            store.record("status", ok=True, duration_ms=80, output_bytes=120)
            out = io.StringIO()
            code = run(["stats"], deps={"stdout": out, "stderr": io.StringIO(), "metrics_store": store})
            self.assertEqual(code, 0)
            payload = json.loads(out.getvalue())
            self.assertEqual(payload["schema"], "gtm/v1")
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["data"]["total_calls"], 1)


if __name__ == "__main__":
    unittest.main()
