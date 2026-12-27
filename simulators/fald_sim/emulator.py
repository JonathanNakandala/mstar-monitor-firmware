"""The emulator's C library, as far as the simulator needs it: boot the Dell's firmware, call a function, read memory.

Build it with `cargo build --release --locked -p emu-ffi` in `emulator-rs/`. `EMULATOR_RS_LIB` names another file.
`unavailable()` says why it cannot be used. The interface is described in `emulator-rs/crates/emu-ffi/include/emu_ffi.h`.
"""

from __future__ import annotations

import ctypes as C
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DUMP = ROOT / "firmware-library" / "UP2718Q-full-1.bin"
RELEASE = ROOT / "emulator-rs" / "target" / "release"
ABI = 4
DUMP_SIZE = 0x1000000
# Places in the dump that are never read: part of the small processor's code (both copies) and a signed partition.
BANKS = (0x10080, 0x20080)
HOLES = (*((bank + 0x2520, bank + 0x2650) for bank in BANKS), (0x15E478, 0x17E480))


class _State(C.Structure):
    _fields_ = [("size", C.c_uint32), ("version", C.c_uint32), ("flags", C.c_uint32), ("computed", C.c_uint32),
                ("pc", C.c_uint32), ("phase", C.c_uint32), ("xip", C.c_uint32), ("f", C.c_uint8 * 4),
                ("icount", C.c_uint64), ("interrupts", C.c_uint64), ("skipped_delays", C.c_uint64),
                ("executed_len", C.c_uint64), ("sprs_len", C.c_uint32), ("latch_len", C.c_uint32),
                ("r", C.c_uint32 * 32), ("dram_sha256", C.c_uint8 * 32), ("sram_sha256", C.c_uint8 * 32)]


_H, _B, _W, _N, _Q = C.c_void_p, C.POINTER(C.c_uint8), C.POINTER(C.c_uint32), C.c_size_t, C.c_uint64
_CALLS = {
    "emu_load_flash": [_H, C.c_char_p, _N],
    "emu_run_until": [_H, _W, _N, _Q],
    "emu_read_mem": [_H, C.c_uint32, _B, _N],
    "emu_write_mem": [_H, C.c_uint32, C.c_char_p, _N],
    "emu_state_fields": [_H, C.POINTER(_State)],
    "emu_snapshot": [_H, C.POINTER(_B), C.POINTER(_N)],
    "emu_restore": [_H, C.c_char_p, _N],
    "emu_free": [_B, _N],
    "emu_call": [_H, C.c_uint32, _W, _N, _W, _N, _Q, _W, _W],
    "emu_destroy": [_H],
}


def library_path() -> Path | None:
    named = os.environ.get("EMULATOR_RS_LIB")
    places = [Path(named)] if named else [RELEASE / "libemu_ffi.dylib", RELEASE / "libemu_ffi.so"]
    return next((p for p in places if p.is_file()), None)


def _library() -> C.CDLL:
    path = library_path()
    if path is None:
        raise RuntimeError("the emulator library is not built (cargo build --release --locked -p emu-ffi, in emulator-rs/)")
    lib = C.CDLL(str(path))
    lib.emu_abi_version.restype = C.c_uint32
    if lib.emu_abi_version() != ABI:
        raise RuntimeError(f"{path} has interface version {lib.emu_abi_version()}, this program needs {ABI}")
    lib.emu_create.restype = _H
    lib.emu_last_error.argtypes, lib.emu_last_error.restype = [_H], C.c_char_p
    for name, arguments in _CALLS.items():
        getattr(lib, name).argtypes, getattr(lib, name).restype = arguments, C.c_int32
    return lib


def unavailable() -> str:
    """Why the firmware cannot be run here, or an empty string."""
    if not DUMP.is_file() or DUMP.stat().st_size != DUMP_SIZE:
        return f"no 16 MiB Dell dump at {DUMP.relative_to(ROOT)}"
    try:
        _library()
    except (RuntimeError, OSError, AttributeError) as error:
        return str(error)
    return ""


def read_dump() -> bytes:
    """The dump without its `HOLES`, which stay 0xFF. One small routine at the edge of a hole is needed to boot: it is
    filled in from its twin just behind the hole."""
    image = bytearray(b"\xff" * DUMP_SIZE)
    view, at = memoryview(image), 0
    with open(DUMP, "rb", buffering=0) as f:  # unbuffered: a buffer would read ahead into the holes
        for start, end in (*HOLES, (DUMP_SIZE, DUMP_SIZE)):
            f.seek(at)
            while at < start:
                got = f.readinto(view[at:start])
                if not got:
                    raise ValueError(f"{DUMP}: shorter than its size")
                at += got
            at = end
    for bank in BANKS:
        image[bank + 0x2649 : bank + 0x2650] = image[bank + 0x265B : bank + 0x2662]
    return bytes(image)


class Core:
    """One emulated monitor. Use it from the thread that made it."""

    def __init__(self, image: bytes) -> None:
        self._lib = _library()
        self._h = self._lib.emu_create()
        if not self._h:
            raise RuntimeError("the emulator could not start")
        self._do("emu_load_flash", image, len(image))

    def __del__(self) -> None:
        if getattr(self, "_h", None):
            self._lib.emu_destroy(self._h)
            self._h = None

    def _do(self, name: str, *args) -> None:
        if getattr(self._lib, name)(self._h, *args):
            raise RuntimeError(f"{name}: {self._lib.emu_last_error(self._h).decode(errors='replace')}")

    def run_until(self, stops: list[int], limit: int) -> None:
        self._do("emu_run_until", (C.c_uint32 * len(stops))(*stops), len(stops), limit)

    def call(self, address: int, args, limit: int) -> None:
        """Run one function until it returns."""
        returned, reason = C.c_uint32(), C.c_uint32()
        self._do("emu_call", address, (C.c_uint32 * max(len(args), 1))(*args), len(args), (C.c_uint32 * 1)(), 0,
                 limit, C.byref(returned), C.byref(reason))
        if reason.value:
            raise RuntimeError(f"the function at {address:#x} did not return (reason {reason.value})")

    def read(self, address: int, count: int) -> bytes:
        out = (C.c_uint8 * count)()
        self._do("emu_read_mem", address, out, count)
        return bytes(out)

    def write(self, address: int, data: bytes) -> None:
        self._do("emu_write_mem", address, bytes(data), len(data))

    def _state(self) -> _State:
        state = _State(size=C.sizeof(_State), version=1, flags=0)
        self._do("emu_state_fields", C.byref(state))
        return state

    @property
    def result(self) -> int:
        """What the last function returned (register r3)."""
        return self._state().r[3]

    @property
    def instructions(self) -> int:
        return self._state().icount

    def snapshot(self) -> bytes:
        data, count = _B(), _N()
        self._do("emu_snapshot", C.byref(data), C.byref(count))
        try:
            return C.string_at(data, count.value)
        finally:
            self._lib.emu_free(data, count.value)

    def restore(self, snapshot: bytes) -> None:
        self._do("emu_restore", snapshot, len(snapshot))
