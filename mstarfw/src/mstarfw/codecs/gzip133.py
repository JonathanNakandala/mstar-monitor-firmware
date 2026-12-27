"""The stock compressor: the output of MStar's `mscompress -c -u 0 -9`, which is that of GNU gzip 1.3.3 at level 9.

Two cores produce the same bytes ([C]: every compressed stream of the Dell, LG and Dough images, byte for byte). Both
are altered versions of zlib (see their notices), not code of gzip:

* Rust: `mstar_native.gzip133_compress` over the shared crate `emulator-rs/crates/mstar-gzip133`, the default
  when the module imports.
* Python: `mstarfw.codecs._pygzip133`, for use without that module, and what the differential tests compare it with.

`MSTAR_GZIP_CORE=python|rust|auto` (default `auto`) chooses on every call: `auto` uses Rust when the module imports
(and has the function) and Python otherwise, silently; `rust` without it raises `ImportError`. `active_core()` reports
the choice. Rollback is `MSTAR_GZIP_CORE=python`.

`mscompress -c -u 0 -9 FILE` writes: the raw DEFLATE stream (the gzip header and trailer CRC are not written), a
u32 LE with the input size, and the two bytes BE EF. `compress_mscompress` returns that whole file.
"""

from __future__ import annotations

import os
import struct

from mstarfw.codecs import _pygzip133
from mstarfw.codecs._pygzip133 import CONFIGURATION_TABLE

try:  # optional Rust core (mstar-py/README.md); an unusable module is recorded, and only `MSTAR_GZIP_CORE=rust` raises
    from mstar_native import _core as _native

    if not hasattr(_native, "gzip133_compress"):
        raise ImportError("mstar_native is too old for the gzip133 core: rebuild it")
    _NATIVE_ERROR: str | None = None
except ImportError as exc:  # pragma: no cover - depends on the environment
    _native = None
    _NATIVE_ERROR = f"{type(exc).__name__}: {exc}"

_CHOICES = ("python", "rust", "auto")


def active_core() -> str:
    """Which core `compress` uses now: "python" or "rust" (from `MSTAR_GZIP_CORE`, read on every call)."""
    mode = (os.environ.get("MSTAR_GZIP_CORE") or "auto").strip().lower()
    if mode not in _CHOICES:
        raise ValueError(f"MSTAR_GZIP_CORE must be one of {'|'.join(_CHOICES)}, got {mode!r}")
    if mode == "python" or (mode == "auto" and _native is None):
        return "python"
    if _native is None:
        raise ImportError(f"MSTAR_GZIP_CORE=rust, but mstar_native is not importable ({_NATIVE_ERROR}); "
                          "build it with: poetry run maturin develop -m mstar-py/Cargo.toml --release")
    return "rust"


def compress(data: bytes, level: int = 9) -> bytes:
    """Raw DEFLATE of `data` exactly as gzip 1.3.3 at `level` (4 to 9) writes it (no header, no trailer)."""
    if active_core() == "python":
        return _pygzip133.compress(data, level)
    if level not in CONFIGURATION_TABLE:  # the Python core raises KeyError; the Rust core must not answer differently
        raise KeyError(level)
    return _native.gzip133_compress(data, level)


def compress_mscompress(data: bytes, level: int = 9) -> bytes:
    """What `mscompress -c -u 0 -9 FILE` writes: raw DEFLATE, u32 LE input size, BE EF."""
    return compress(data, level) + struct.pack("<I", len(data)) + b"\xbe\xef"
