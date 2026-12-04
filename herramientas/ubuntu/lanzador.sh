#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export PYTHONPATH="${HERE}/src"

PYTHON_BIN="python3"
if ! command -v python3 >/dev/null 2>&1; then
    if [ -x "${HERE}/runtime/python/bin/python3" ]; then
        PYTHON_BIN="${HERE}/runtime/python/bin/python3"
    fi
fi

if [ "$#" -eq 0 ]; then
    exec "${PYTHON_BIN}" -m github_token_manager menu
else
    exec "${PYTHON_BIN}" -m github_token_manager "$@"
fi
