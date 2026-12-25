#!/bin/sh
# Genera dist/collector-linux: ejecutable estático x86_64, sin dependencias de
# la distribución. Requiere rustup y musl-gcc (Debian/Ubuntu: musl-tools).
set -eu
cd "$(dirname "$0")"
rustup target add x86_64-unknown-linux-musl
cargo build --release --locked --target x86_64-unknown-linux-musl
mkdir -p dist
cp target/x86_64-unknown-linux-musl/release/collector dist/collector-linux
echo "Listo: dist/collector-linux"
