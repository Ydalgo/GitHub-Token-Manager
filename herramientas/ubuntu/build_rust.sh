#!/usr/bin/env sh
# Compila el binario nativo Rust para Linux (x86_64) y genera su huella .sha256 en compilaciones/.
set -eu

ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)"
MANIFEST="$ROOT/src/rust/Cargo.toml"
OUT_DIR="$ROOT/compilaciones"
TARGET_BIN="$ROOT/src/rust/target/release/gtm"
DEST_BIN="$OUT_DIR/gtm-linux-x86_64"

if ! command -v cargo >/dev/null 2>&1 && [ -d "$HOME/.cargo/bin" ]; then
    PATH="$HOME/.cargo/bin:$PATH"
    export PATH
fi

cargo build --release --manifest-path "$MANIFEST"
mkdir -p "$OUT_DIR"
cp -f "$TARGET_BIN" "$DEST_BIN"
chmod 755 "$DEST_BIN"

SHA="$(sha256sum "$DEST_BIN" | awk '{print $1}')"
printf '%s  gtm-linux-x86_64\n' "$SHA" > "$DEST_BIN.sha256"
printf 'Generado: %s (%s)\n' "$DEST_BIN" "$SHA"
