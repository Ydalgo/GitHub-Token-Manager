#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export PYTHONPATH="${HERE}/src"
EMBED_PY="${HERE}/runtime/python/bin/python3"
SYS_PY="$(command -v python3 || true)"

PYTHON_BIN=""
# 1. Preferir Python embebido si existe y tiene PyJWT (ADR-0002)
if [ -x "${EMBED_PY}" ] && "${EMBED_PY}" -c "import jwt" >/dev/null 2>&1; then
    PYTHON_BIN="${EMBED_PY}"
# 2. Si el embebido no tiene PyJWT, usar python3 del sistema si si lo tiene
elif [ -n "${SYS_PY}" ] && "${SYS_PY}" -c "import jwt" >/dev/null 2>&1; then
    PYTHON_BIN="${SYS_PY}"
# 3. Respaldo: Python embebido aunque falte PyJWT
elif [ -x "${EMBED_PY}" ]; then
    PYTHON_BIN="${EMBED_PY}"
# 4. Respaldo: python3 del sistema aunque falte PyJWT
elif [ -n "${SYS_PY}" ]; then
    PYTHON_BIN="${SYS_PY}"
fi

if [ -z "${PYTHON_BIN}" ]; then
    echo "" >&2
    echo "========================================================================" >&2
    echo "  GitHub Token Manager - Falta Python 3" >&2
    echo "========================================================================" >&2
    echo "  No se encontro python3 en este equipo ni en runtime/python/." >&2
    echo "  Para instalarlo en Ubuntu/Debian ejecuta:" >&2
    echo "    sudo apt update && sudo apt install -y python3" >&2
    echo "" >&2
    if [ "$#" -eq 0 ] && [ -t 0 ]; then
        read -r -p "Pulsa Enter para cerrar..." _
    fi
    exit 1
fi

if [ "$#" -eq 0 ]; then
    if ! "${PYTHON_BIN}" -c "import jwt" >/dev/null 2>&1; then
        echo "[AVISO] PyJWT no esta instalado en ${PYTHON_BIN}." >&2
        echo "        Para usar GitHub Apps (RS256), ejecuta:" >&2
        echo "          ${PYTHON_BIN} -m pip install PyJWT cryptography" >&2
    fi
    exec "${PYTHON_BIN}" -m github_token_manager inicio
else
    exec "${PYTHON_BIN}" -m github_token_manager "$@"
fi
