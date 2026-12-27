#!/bin/sh
# Builds and tests the parts named, without a network. Without a name: python and emulator.
#
#   docker compose run --rm dev docker/check.sh [python] [emulator] [compiler]
set -eu
[ $# -gt 0 ] || set -- python emulator
for part; do
    case $part in
        python)
            poetry run python -c 'import mstar_native; print(mstar_native.build_info())'
            poetry run ruff check .
            poetry run pytest mstarfw/tests
            poetry run pytest
            ;;
        emulator)
            (cd emulator-rs && cargo build --release --locked --offline -p emu-cli && cargo test --profile ci --locked --offline)
            ;;
        compiler)
            for step in check-pin patch configure build; do poetry run python compiler/llvm_build.py "$step"; done
            poetry run pytest compiler
            ;;
        *)
            echo "check.sh: unknown part '$part' (python, emulator, compiler)" >&2
            exit 2
            ;;
    esac
done
