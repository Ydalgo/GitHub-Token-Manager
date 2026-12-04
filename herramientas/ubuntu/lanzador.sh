#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
if [ -x "${HERE}/compilaciones/gtm-linux-x86_64" ]; then
    RUST_BIN="${HERE}/compilaciones/gtm-linux-x86_64"
elif [ -x "${HERE}/src/rust/target/release/gtm" ]; then
    RUST_BIN="${HERE}/src/rust/target/release/gtm"
else
    RUST_BIN=""
fi

if [ -n "${RUST_BIN}" ]; then
    if [ "$#" -eq 0 ]; then
        exec "${RUST_BIN}" menu
    else
        exec "${RUST_BIN}" "$@"
    fi
fi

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
