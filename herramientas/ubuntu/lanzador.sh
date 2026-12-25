#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export PYTHONPATH="${HERE}/src"

PYTHON_BIN=""
if [ -x "${HERE}/runtime/python/bin/python3" ]; then
    PYTHON_BIN="${HERE}/runtime/python/bin/python3"
elif command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN="python3"
fi

if [ -z "${PYTHON_BIN}" ]; then
    echo ""
    echo "========================================================================"
    echo "  GitHub Token Manager - Falta Python 3"
    echo "========================================================================"
    echo "  No se encontro python3 en este equipo ni en runtime/python/."
    echo "  Para instalarlo en Ubuntu/Debian ejecuta:"
    echo "    sudo apt update && sudo apt install -y python3"
    echo ""
    if [ "$#" -eq 0 ] && [ -t 0 ]; then
        read -r -p "Pulsa Enter para cerrar..." _
    fi
    exit 1
fi

if [ "$#" -eq 0 ]; then
    exec "${PYTHON_BIN}" -m github_token_manager inicio
else
    exec "${PYTHON_BIN}" -m github_token_manager "$@"
fi
