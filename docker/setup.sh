#!/bin/sh
# Downloads what the project needs and builds the Python module. Uses the network. Run it once, and again when a lock file changes.
set -eu
poetry install
cargo fetch --locked --manifest-path emulator-rs/Cargo.toml
cargo fetch --locked --manifest-path mstar-py/Cargo.toml
poetry run maturin develop -m mstar-py/Cargo.toml --release --locked --offline
