"""The emulator's C library, as far as a debugger needs it.

Build it with `cargo build --release --locked -p emu-ffi` in `emulator-rs/`; `EMULATOR_RS_LIB` names another file.
The interface is described in `emulator-rs/crates/emu-ffi/include/emu_ffi.h`.
"""

from __future__ import annotations

import ctypes as C
import os
from pathlib import Path

RELEASE = Path(__file__).resolve().parents[1] / "target" / "release"
ABI = 4
READ, WRITE = 1, 2  # what a watch looks for
STOP = 1
MOST_SPECIAL = 4096  # special registers; the emulator knows a few dozen
RUN_ON, HOOK_STOP = 0, 2  # what a hook answers

_H, _B, _W, _N, _U, _Q, _S = C.c_void_p, C.POINTER(C.c_uint8), C.POINTER(C.c_uint32), C.c_size_t, C.c_uint32, C.c_uint64, C.c_char_p
HOOK = C.CFUNCTYPE(C.c_uint32, C.c_void_p, _W, _W)


class Hit(C.Structure):
    _fields_ = [("seq", _Q), ("icount", _Q), ("pc", _U), ("address", _U), ("value", _U), ("id", _U),
                ("size", C.c_uint8), ("kind", C.c_uint8), ("flags", C.c_uint8), ("pad", C.c_uint8), ("reserved", _U)]


class _Special(C.Structure):
    _fields_ = [("number", _U), ("value", _U)]


class _State(C.Structure):
    _fields_ = [("size", _U), ("version", _U), ("flags", _U), ("computed", _U), ("pc", _U), ("phase", _U), ("xip", _U),
                ("f", C.c_uint8 * 4), ("icount", _Q), ("rest", C.c_uint8 * 224)]


_CALLS = {
    "emu_load_flash_board": [_S, _N, _S, C.c_int32],
    "emu_read_regs": [_W, _N], "emu_write_regs": [_W, _N], "emu_set_pc": [_U],
    "emu_read_sprs": [C.POINTER(_Special), _N, C.POINTER(_N)], "emu_write_spr": [_U, _U],
    "emu_read_mem": [_U, _B, _N], "emu_write_mem": [_U, _S, _N],
    "emu_state_fields": [C.POINTER(_State)], "emu_board_id": [_S, _N, C.POINTER(_N)],
    "emu_run_until": [_W, _N, _Q], "emu_step": [_Q], "emu_step_insn": [_W],
    "emu_snapshot": [C.POINTER(_B), C.POINTER(_N)], "emu_restore": [_S, _N],
    "emu_add_hook": [_U, HOOK, C.c_void_p], "emu_remove_hook": [_U],
    "emu_watch_exact": [_U], "emu_watch_add": [_U, _U, _U, _U, _W], "emu_watch_remove": [_U],
    "emu_watch_stop": [C.POINTER(Hit), _W],
    "emu_destroy": [],
}


class Refused(Exception):
    """The emulator did not do it; the text is the emulator's own."""


def path() -> Path | None:
    named = os.environ.get("EMULATOR_RS_LIB")
    places = [Path(named)] if named else [RELEASE / "libemu_ffi.dylib", RELEASE / "libemu_ffi.so"]
    return next((p for p in places if p.is_file()), None)


def _library() -> C.CDLL:
    file = path()
    if file is None:
        raise Refused("the emulator library is not built (cargo build --release --locked -p emu-ffi, in emulator-rs/)")
    lib = C.CDLL(str(file))
    lib.emu_abi_version.restype = _U
    if lib.emu_abi_version() != ABI:
        raise Refused(f"{file} has interface version {lib.emu_abi_version()}, this program needs {ABI}")
    lib.emu_create.restype = _H
    lib.emu_last_error.argtypes, lib.emu_last_error.restype = [_H], _S
    lib.emu_free.argtypes = [_B, _N]
    for name, arguments in _CALLS.items():
        getattr(lib, name).argtypes, getattr(lib, name).restype = [_H, *arguments], C.c_int32
    return lib


class Machine:
    """One emulated monitor, standing at the first instruction after a reset. Use it from the thread that made it."""

    def __init__(self, image: bytes, board: str = "auto", learn: bool = False) -> None:
        self._lib = _library()
        self._h = self._lib.emu_create()
        if not self._h:
            raise Refused("the emulator could not start")
        self.do("emu_load_flash_board", image, len(image), board.encode(), int(learn))
        self.do("emu_watch_exact", 1)

    def close(self) -> None:
        if self._h:
            self._lib.emu_destroy(self._h)
            self._h = None

    def do(self, name: str, *args) -> None:
        if getattr(self._lib, name)(self._h, *args):
            raise Refused((self._lib.emu_last_error(self._h) or b"").decode(errors="replace") or name)

    @property
    def board(self) -> str:
        name = C.create_string_buffer(256)
        self.do("emu_board_id", name, len(name), C.byref(_N()))
        return name.value.decode()

    @property
    def instructions(self) -> int:
        state = _State(size=C.sizeof(_State), version=1)
        self.do("emu_state_fields", C.byref(state))
        return state.icount

    def registers(self) -> list[int]:
        """r0 to r31 and the program counter."""
        out = (_U * 33)()
        self.do("emu_read_regs", out, 33)
        return list(out)

    def set_registers(self, values: list[int]) -> None:
        self.do("emu_write_regs", (_U * len(values))(*values), len(values))

    def special(self) -> dict[int, int]:
        count, rows = _N(), (_Special * MOST_SPECIAL)()
        self.do("emu_read_sprs", rows, MOST_SPECIAL, C.byref(count))
        return {r.number: r.value for r in rows[: count.value]}

    def read(self, address: int, count: int) -> bytes:
        out = (C.c_uint8 * count)()
        self.do("emu_read_mem", address, out, count)
        return bytes(out)

    def write(self, address: int, data: bytes) -> None:
        self.do("emu_write_mem", address, data, len(data))

    def step_one(self) -> None:
        self.do("emu_step_insn", C.byref(_U()))

    def snapshot(self) -> bytes:
        data, count = _B(), _N()
        self.do("emu_snapshot", C.byref(data), C.byref(count))
        try:
            return C.string_at(data, count.value)
        finally:
            self._lib.emu_free(data, count.value)

    def restore(self, snapshot: bytes) -> None:
        self.do("emu_restore", snapshot, len(snapshot))

    def watch(self, address: int, count: int, kinds: int) -> int:
        number = _U()
        self.do("emu_watch_add", address, count, kinds, STOP, C.byref(number))
        return number.value

    def watch_hit(self) -> Hit | None:
        """The access that ended the last run, if one did."""
        hit, present = Hit(), _U()
        self.do("emu_watch_stop", C.byref(hit), C.byref(present))
        return hit if present.value else None
