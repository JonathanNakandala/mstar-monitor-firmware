"""The checksums of the container: the boot CRC-32, the partition CRC-16 and the byte sum.

Each function has a pure-Python implementation (`_pychecksums`, the oracle) and, when the optional `mstar_native`
module is built (mstar-py/README.md), a Rust one from the shared `mstar-checksums` crate. Which one runs:

* `MSTAR_IMAGE_CORE=python|rust|auto` for every function without a more specific choice. `auto` uses Rust when the
  module imports and Python otherwise, silently. `rust` without the module raises `ImportError` (a core other than
  the one asked for is worse than a failure).
* `MSTAR_IMAGE_CORE_<NAME>` (for example `MSTAR_IMAGE_CORE_CRC16_PARTITION=python`) overrides the global for one function.
* With neither set, each function uses its entry in `DEFAULTS`: `auto` for all three (one shared Rust implementation is preferred even for a modest speedup; `crc32_boot` is only ~1.2x over the zlib based Python one). Rollback of one
  function is `MSTAR_IMAGE_CORE_<NAME>=python`; of all, `MSTAR_IMAGE_CORE=python`.

The choice is made when this module is imported (`reselect()` repeats it, for tests). `active_cores()` reports it.
Input contract: `bytes`, `bytearray`, `memoryview`, `mmap`; the Python core also takes any iterable of ints, which the
Rust core rejects with `TypeError`. `init` is the running state (0 starts a new checksum).
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping

from mstarfw.core import _pychecksums

try:  # eager: the cost is paid once, and an unusable module is recorded, not raised, until `rust` asks for it
    import mstar_native as _native

    _NATIVE_ERROR: str | None = None
except ImportError as exc:  # pragma: no cover - depends on the environment
    _native = None
    _NATIVE_ERROR = f"{type(exc).__name__}: {exc}"

NAMES = ("crc32_boot", "crc16_partition", "sum16")
_CHOICES = ("python", "rust", "auto")
# The default per function when no environment variable chooses.
DEFAULTS = {"crc32_boot": "auto", "crc16_partition": "auto", "sum16": "auto"}


def _choose(name: str, environ: Mapping[str, str]) -> tuple[str, Callable[..., int]]:
    mode = (environ.get(f"MSTAR_IMAGE_CORE_{name.upper()}") or environ.get("MSTAR_IMAGE_CORE") or DEFAULTS[name]).strip().lower()
    if mode not in _CHOICES:
        raise ValueError(f"MSTAR_IMAGE_CORE for {name} must be one of {'|'.join(_CHOICES)}, got {mode!r}")
    if mode == "python" or (mode == "auto" and _native is None):
        return "python", getattr(_pychecksums, name)
    if _native is None:
        raise ImportError(f"MSTAR_IMAGE_CORE=rust for {name}, but mstar_native is not importable ({_NATIVE_ERROR}); "
                          "build it with: poetry run maturin develop -m mstar-py/Cargo.toml --release")
    return "rust", getattr(_native, name)


def _select(environ: Mapping[str, str]) -> dict[str, tuple[str, Callable[..., int]]]:
    return {name: _choose(name, environ) for name in NAMES}


_IMPL = _select(os.environ)


def reselect(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """Choose the cores again (from `environ`, default the process environment); returns `active_cores()`."""
    global _IMPL
    _IMPL = _select(os.environ if environ is None else environ)
    return active_cores()


def active_cores() -> dict[str, str]:
    """Which core each function uses now: `{"crc32_boot": "python", ...}`."""
    return {name: core for name, (core, _) in _IMPL.items()}


def _init(init: int, bits: int) -> int:
    """The same checks the native core makes, so both cores reject the same `init` values."""
    if not isinstance(init, int):
        raise TypeError(f"init must be an int, got {type(init).__name__}")
    if not 0 <= init < 1 << bits:
        raise ValueError(f"init must be in range 0..{1 << bits}")
    return init


def crc32_boot(data: bytes, init: int = 0) -> int:
    """CRC-32 as the loader's DMA engine computes it (0x04C11DB7, seed `init`, not reflected, no final XOR)."""
    return _IMPL["crc32_boot"][1](data, _init(init, 32)) if init else _IMPL["crc32_boot"][1](data)


def crc16_partition(data: bytes, init: int = 0) -> int:
    """CRC-16 (0x8005, seed `init`, not reflected), stored big endian at the end of a compressed partition."""
    return _IMPL["crc16_partition"][1](data, _init(init, 16)) if init else _IMPL["crc16_partition"][1](data)


def sum16(data: bytes, init: int = 0) -> int:
    """16-bit sum of every byte: what Dell's updater compares between file and chip read-back [C]."""
    return _IMPL["sum16"][1](data, _init(init, 16)) if init else _IMPL["sum16"][1](data)
