# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas del modelo de dominio SystemInfo."""

from __future__ import annotations

import unittest

from github_token_manager.domain.models import SystemInfo


class SystemInfoTest(unittest.TestCase):
    def test_display_kind(self) -> None:
        info = SystemInfo(
            os_name="Windows",
            arch="AMD64",
            machine="PC1",
            python_version="3.12.10",
            config_dir="C:\\c",
            data_dir="C:\\d",
        )
        self.assertEqual(info.display_kind, "Windows/AMD64")

    def test_estructura_inmutable(self) -> None:
        info = SystemInfo(
            os_name="Linux",
            arch="x86_64",
            machine="box",
            python_version="3.12.10",
            config_dir="/c",
            data_dir="/d",
        )
        with self.assertRaises(AttributeError):
            info.os_name = "Otro"  # type: ignore[misc]


if __name__ == "__main__":
    unittest.main()