# mstar-py

Shared Rust code as a Python module, `mstar_native`. It is optional: the tools that use it also have plain Python code that gives
the same results, only slower. One command needs it: `mstarfw code`.

## Build

From the repository root, with Rust installed:

```sh
poetry install
poetry run maturin develop -m mstar-py/Cargo.toml --release --locked
poetry run python -c 'import mstar_native; print(mstar_native.build_info())'
```

Build in release mode; a debug build is slow. The first build downloads the Rust packages; after that, `--offline` works.

## What is in it

| Functions | Rust crate in `emulator-rs/crates/` | Used by |
|---|---|---|
| `sum16`, `crc32_boot`, `crc16_partition` | `mstar-checksums` | `mstarfw.core.checksums` |
| `locate_image`, `find_table`, `partition_entries`, ... | `mstar-image` | `mstarfw.core.containers` |
| `gzip133_compress` | `mstar-gzip133` | `mstarfw.codecs.gzip133` |
| `AeonIsa`, `aeon_*` | `emu-aeon-decode`, `emu-core` | `mstarfw.image.isacore`, `shingle` |
| `shingle_*` | `mstar-match` | `mstarfw.image.matchcore` |
| `parse_listing`, `index_ngrams` | `mstar-listing` | `mstarfw.image.transfer` |
| `code_scan` | `mstar-codescan` | `mstarfw code` |
| `pmscan_*` | `mstar-pmscan` | `mstarfw pm` |
| `bulk_*` | `mstar-bulk` | bitmaps, fonts, `mstarfw compare runs` |
| `FlashFit` | `mstar-flashfit`, `emu-deflate` | the compiler's `flashfit.py` |
| `Dimmer`, `run_scene`, ... (`mstar_native.fald`) | `fald-core` | the backlight simulator |

This folder is its own Cargo workspace with its own `Cargo.lock`. The variables that choose between Rust and Python are listed in
the [mstarfw README](../mstarfw/README.md#rust-core).

## Test

```sh
poetry run pytest tests mstarfw/tests                                   # compares Rust with Python
(cd emulator-rs && cargo test --locked)                                 # the crates alone
(cd mstar-py && cargo clippy --locked -- -D warnings)
poetry run python mstar-py/scripts/gen_checksum_vectors.py --check      # the shared test values are current
poetry run python mstar-py/scripts/gen_gzip133_vectors.py --check
```

## Wheels

```sh
poetry run maturin build --release --locked -m mstar-py/Cargo.toml --features abi3 -o DIR     # Python 3.12 and later
poetry run maturin build --release --locked -m mstar-py/Cargo.toml --features abi3t -o DIR    # free-threaded, 3.15 and later
```
