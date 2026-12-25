# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Paquete principal de GitHub Token Manager."""

import os as _os
import sys as _sys

if _os.name == "nt" and hasattr(_os, "add_dll_directory"):
    _exe_dir = _os.path.dirname(_sys.executable)
    if _exe_dir and _os.path.isdir(_exe_dir):
        try:
            _os.add_dll_directory(_exe_dir)
        except OSError:
            pass

from github_token_manager.dependencias import APP_VERSION

__version__ = APP_VERSION