# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Pruebas del caso de uso de información de plataforma.

Usa un proveedor falso para no depender del sistema real.
"""

from __future__ import annotations

import unittest

from github_token_manager.application.use_cases import PlatformInfoUseCase
from github_token_manager.domain.models import SystemInfo


class _FakeSystemInfoProvider:
    """Proveedor determinista para las pruebas."""

    def get(self) -> SystemInfo:
        return SystemInfo(
            os_name="Windows",
            arch="AMD64",
            machine="PC-TEST",
            python_version="3.12.10",
            config_dir="C:/app",
            data_dir="C:/data",
        )


class PlatformInfoUseCaseTest(unittest.TestCase):
    def test_ejecuta_y_devuelve_payload(self) -> None:
        use_case = PlatformInfoUseCase(_FakeSystemInfoProvider())
        payload = use_case.execute()
        self.assertEqual(payload["schema"], "gtm/v1")
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["os"], "Windows")
        self.assertEqual(payload["data"]["python_version"], "3.12.10")


if __name__ == "__main__":
    unittest.main()