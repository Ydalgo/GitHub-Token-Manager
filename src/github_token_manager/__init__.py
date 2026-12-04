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

__version__ = "0.1.0"