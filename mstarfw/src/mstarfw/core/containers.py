"""The firmware image: descriptor, prefix, application stream, partition table, partitions, trailer.

The model, the partition blob framing and `assemble` live in `_pycontainers` (the Python reference, kept as the
oracle and the rollback). This module is the public face and picks, per group, who finds and reads the table and the
descriptor: the shared Rust crate `mstar-image` (through the optional `mstar_native`) or the Python reference.

* `MSTAR_IMAGE_CORE=python|rust|auto` for both groups (the variable the checksum facade reads too).
* `MSTAR_IMAGE_CORE_TABLE` (`find_table`, the entry reader, `locate`) and `MSTAR_IMAGE_CORE_DESCRIPTOR`
  (`find_descriptor`, `descriptor_words`) override it for one group.
* With neither set, both use `auto`: Rust when `mstar_native` imports and has the functions, Python otherwise,
  silently. `rust` without the module raises `ImportError`.

Both cores raise the same exceptions with the same text on a damaged image (`tests/test_image_differential.py`).
The independent verifier `mstarfw.build.verify` never imports this. `active_cores()` reports the choice and
`reselect()` repeats it (tests).
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from mstarfw.core import _pycontainers as _py
from mstarfw.core._pycontainers import (  # noqa: F401  (the public names of this module)
    FLAG_COMPRESSED,
    LOAD_ADDRESS,
    OPAQUE_IDS,
    PREFIX_LENGTH,
    TABLE_MAGIC,
    TABLE_OFFSET_IN_PREFIX,
    Entry,
    Image,
    Partition,
    assemble,
    build_partition_blob,
    describe,
    parse_partition_blob,
)
from mstarfw.core.errors import BoundsError, FormatError

try:  # eager, like the checksum facade: an unusable module is recorded, and raised only when `rust` asks for it
    from mstar_native import _core as _native

    _NATIVE_ERROR: str | None = None
except ImportError as exc:  # pragma: no cover - depends on the environment
    _native = None
    _NATIVE_ERROR = f"{type(exc).__name__}: {exc}"

DEFAULT_APP_BASE = LOAD_ADDRESS + PREFIX_LENGTH  # 0x203800: every image seen so far but those of the Dell S718QL
BASE_ASSUMED = f"the file does not say where the application is loaded; run-time addresses are worked out with {DEFAULT_APP_BASE:#x}"

GROUPS = {"table": ("find_table", "partition_entries", "locate_image"), "descriptor": ("find_descriptor", "descriptor_words")}
_CHOICES = ("python", "rust", "auto")
DEFAULTS = {"table": "auto", "descriptor": "auto"}
_U32 = 1 << 32


def _choose(group: str, environ: Mapping[str, str]) -> str:
    mode = (environ.get(f"MSTAR_IMAGE_CORE_{group.upper()}") or environ.get("MSTAR_IMAGE_CORE") or DEFAULTS[group]).strip().lower()
    if mode not in _CHOICES:
        raise ValueError(f"MSTAR_IMAGE_CORE for {group} must be one of {'|'.join(_CHOICES)}, got {mode!r}")
    have = _native is not None and all(hasattr(_native, name) for name in GROUPS[group])
    if mode == "python" or (mode == "auto" and not have):
        return "python"
    if not have:
        why = _NATIVE_ERROR or "the built module lacks the image functions"
        raise ImportError(f"MSTAR_IMAGE_CORE=rust for {group}, but mstar_native cannot serve it ({why}); "
                          "build it with: poetry run maturin develop -m mstar-py/Cargo.toml --release")
    return "rust"


_CORE = {g: _choose(g, os.environ) for g in GROUPS}


def reselect(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """Choose the cores again (from `environ`, default the process environment); returns `active_cores()`."""
    global _CORE
    _CORE = {g: _choose(g, os.environ if environ is None else environ) for g in GROUPS}
    return active_cores()


def active_cores() -> dict[str, str]:
    """Which core each group uses now: `{"table": "rust", "descriptor": "rust"}`."""
    return dict(_CORE)


def _raised(exc: ValueError):
    """The Python exception for a native error: `ValueError(kind, message)` becomes BoundsError or FormatError."""
    if len(exc.args) == 2 and exc.args[0] in ("bounds", "format"):
        return (BoundsError if exc.args[0] == "bounds" else FormatError)(exc.args[1])
    return exc


def stated_app_base(desc: tuple[int, ...] | None) -> int | None:
    """The run-time address of the first byte of the unpacked application, as the descriptor words of the file give it (load
    address + 0x3800). None: there is no descriptor, or its load address cannot be one."""
    load = desc[1] if desc is not None and len(desc) > 1 else 0
    return load + PREFIX_LENGTH if 0 < load < _U32 - PREFIX_LENGTH and load % 4 == 0 else None


def app_base(desc: tuple[int, ...] | None) -> int:
    """`stated_app_base`, or `DEFAULT_APP_BASE` where the file states none (then a report says `BASE_ASSUMED`). The one place that
    decides where an application lies; a function-index label is the run-time address minus `PREFIX_LENGTH`."""
    stated = stated_app_base(desc)
    return DEFAULT_APP_BASE if stated is None else stated


def _u32(*values: int) -> bool:
    """The native core takes unsigned machine integers; anything else (negative offsets) goes the Python way."""
    return all(type(v) is int and 0 <= v < _U32 for v in values)


def find_table(data: bytes) -> int:
    if _CORE["table"] == "rust":
        try:
            return _native.find_table(data)
        except ValueError as exc:
            raise _raised(exc) from None
    return _py.find_table(data)


def find_descriptor(data: bytes, prefix: int) -> int:
    if _CORE["descriptor"] == "rust" and _u32(prefix):
        try:
            return _native.find_descriptor(data, prefix)
        except ValueError as exc:
            raise _raised(exc) from None
    return _py.find_descriptor(data, prefix)


def descriptor_words(data: bytes, at: int, count: int = 12) -> tuple[int, ...]:
    """`count` little-endian u32 words of the descriptor at `at` (BoundsError when they do not fit)."""
    if _CORE["descriptor"] == "rust" and _u32(at, count):
        try:
            return tuple(_native.descriptor_words(data, at, count))
        except ValueError as exc:
            raise _raised(exc) from None
    return _py.Reader(data).unpack(f"<{count}I", at)


def partition_entries(data: bytes, table_at: int) -> list[Entry]:
    """The table entries, bounds checked; FormatError for an empty table."""
    if _CORE["table"] == "rust" and _u32(table_at):
        try:
            return [Entry(*e) for e in _native.partition_entries(data, table_at)]
        except ValueError as exc:
            raise _raised(exc) from None
    r = _py.Reader(data)
    entries = [Entry(*r.unpack(">HIIB", table_at + 14 + 11 * i)) for i in range(r.u16be(table_at + 12))]
    if not entries:
        raise FormatError("empty partition table")
    return entries


def _locate(data: bytes):
    if _CORE["table"] == "rust":
        try:
            table_at, prefix, descriptor_at, words, entries = _native.locate_image(data)
        except ValueError as exc:
            raise _raised(exc) from None
        return table_at, prefix, descriptor_at, tuple(words), [Entry(*e) for e in entries]
    return _py._locate_py(data)


def parse_image(data: bytes) -> Image:
    return _py.parse_image(data, _locate)
