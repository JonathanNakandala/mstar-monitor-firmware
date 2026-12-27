"""An emulated 8051 for Python: the emulator's own core, reached through its C library.

Build the library once, from the repository root:

    (cd emulator-rs && cargo build --release --locked -p emu-ffi)

It only runs bytes you hand to it. It knows nothing of a monitor and opens no device.

The names of 8051 memory used here:
    iram    256 bytes inside the processor; R0 to R7 are its first eight bytes
    sfr     special registers 0x80 to 0xFF (stack pointer, DPTR, accumulator, ports, timers)
    xdata   up to 64 KB outside the processor, reached with MOVX. The chip's registers appear here
    code    the program. A second *bank* can take the place of the first
"""

import ctypes as C
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = "(cd emulator-rs && cargo build --release --locked -p emu-ffi)"

P2, PSW, ACC, B, SP, DPL, DPH = 0xA0, 0xD0, 0xE0, 0xF0, 0x81, 0x82, 0x83
IRAM, SFR, XDATA, CODE = range(4)
PC, ICOUNT, IN_SERVICE, BANK, MAX_SP, EVENTS, BANK_REGISTER = range(7)
SKIP_FIRST, TICK = 1, 2
KINDS = ("read", "write", "sfr")

_U8P, _U32P, _U64P = C.POINTER(C.c_uint8), C.POINTER(C.c_uint32), C.POINTER(C.c_uint64)
_SIZEP, _H = C.POINTER(C.c_size_t), C.c_void_p
_MODEL = C.CFUNCTYPE(C.c_int32, C.c_void_p, C.c_uint32, C.c_int32, _U32P)
_CALLS = {
    "create": ([C.c_char_p, _U32P, C.c_size_t], _H),
    "destroy": ([_H], C.c_int32),
    "last_error": ([_H], C.c_char_p),
    "set_model": ([_H, _MODEL, C.c_void_p], C.c_int32),
    "log": ([_H, C.c_uint32, C.c_char_p], C.c_int32),
    "events": ([_H, _U32P, C.c_size_t, _SIZEP, C.c_uint32], C.c_int32),
    "iram_written": ([_H, _U8P, C.c_uint32], C.c_int32),
    "get": ([_H, C.c_uint32, _U64P], C.c_int32),
    "set": ([_H, C.c_uint32, C.c_uint64], C.c_int32),
    "read": ([_H, C.c_uint32, C.c_uint32, _U8P, C.c_size_t], C.c_int32),
    "write": ([_H, C.c_uint32, C.c_uint32, C.c_char_p, C.c_size_t], C.c_int32),
    "run": ([_H, C.c_uint64, C.POINTER(C.c_uint16), C.c_size_t, C.c_uint32, _U64P, _U32P], C.c_int32),
}
_library = None


class McuError(RuntimeError):
    """The library is missing, or the program did something the core cannot run (such as an undefined opcode)."""


def library_path() -> Path:
    """`EMU_FFI_LIB` if set, else the release build in emulator-rs/target."""
    if os.environ.get("EMU_FFI_LIB"):
        return Path(os.environ["EMU_FFI_LIB"])
    folder = ROOT / "emulator-rs/target/release"
    names = [folder / f"libemu_ffi{end}" for end in (".dylib", ".so")] + [folder / "emu_ffi.dll"]
    return next((n for n in names if n.is_file()), names[0])


def _load():
    global _library
    if _library is None:
        path = library_path()
        if not path.is_file():
            raise McuError(f"the emulator library is not built ({path}). Run: {BUILD}")
        lib = C.CDLL(str(path))
        try:
            for name, (arguments, result) in _CALLS.items():
                call = getattr(lib, f"emu8051_{name}")
                call.argtypes, call.restype = arguments, result
        except AttributeError as e:
            raise McuError(f"{path} has no 8051 functions: {e}") from e
        _library = lib
    return _library


class Mcu:
    """One 8051. `banks` are its programs; each starts at code address 0. Writing the number of a bank to the xdata
    address `bank_register` switches to it, as on the scaler chip."""

    def __init__(self, *banks: bytes, bank_register: int = 0x1019) -> None:
        self._h = None
        self._lib = _load()
        lengths = (C.c_uint32 * len(banks))(*(len(b) for b in banks))
        self._h = self._lib.emu8051_create(b"".join(bytes(b) for b in banks), lengths, len(banks))
        if not self._h:
            raise McuError(self._lib.emu8051_last_error(None).decode(errors="replace"))
        self._model = self._error = None
        self._set(BANK_REGISTER, bank_register)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self) -> None:
        if self._h:
            self._lib.emu8051_destroy(self._h)
            self._h = None

    def _check(self, status: int) -> None:
        if self._error is not None:
            error, self._error = self._error, None
            raise error
        if status:
            raise McuError(self._lib.emu8051_last_error(self._h).decode(errors="replace"))

    def _get(self, field: int) -> int:
        out = C.c_uint64()
        self._check(self._lib.emu8051_get(self._h, field, C.byref(out)))
        return out.value

    def _set(self, field: int, value: int) -> None:
        self._check(self._lib.emu8051_set(self._h, field, value))

    pc = property(lambda s: s._get(PC), lambda s, v: s._set(PC, v))
    bank = property(lambda s: s._get(BANK), lambda s, v: s._set(BANK, v))
    instructions = property(lambda s: s._get(ICOUNT))
    in_interrupt = property(lambda s: bool(s._get(IN_SERVICE)))
    highest_stack = property(lambda s: s._get(MAX_SP))

    def read(self, space: int, address: int, length: int = 1) -> bytes:
        out = (C.c_uint8 * length)()
        self._check(self._lib.emu8051_read(self._h, space, address, out, length))
        return bytes(out)

    def write(self, space: int, address: int, data: bytes) -> None:
        self._check(self._lib.emu8051_write(self._h, space, address, bytes(data), len(data)))

    def peek(self, address: int) -> int:
        """One xdata byte, without the program noticing."""
        return self.read(XDATA, address)[0]

    def poke(self, address: int, value: int) -> None:
        self.write(XDATA, address, bytes([value]))

    def sfr(self, number: int) -> int:
        return self.read(SFR, number)[0]

    def set_sfr(self, number: int, value: int) -> None:
        self.write(SFR, number, bytes([value]))

    def push(self, value: int) -> None:
        top = self.sfr(SP) + 1 & 0xFF
        self.write(IRAM, top, bytes([value]))
        self.set_sfr(SP, top)

    def call(self, address: int, back_to: int) -> None:
        """Set up a call of `address` that returns to `back_to`. Then use `run_to`."""
        self.push(back_to & 0xFF)
        self.push(back_to >> 8)
        self.pc = address

    def _run(self, budget: int, stops, flags: int) -> bool:
        stops = sorted(stops)
        done, why = C.c_uint64(), C.c_uint32()
        array = (C.c_uint16 * max(len(stops), 1))(*stops)
        self._check(self._lib.emu8051_run(self._h, budget, array, len(stops), flags, C.byref(done), C.byref(why)))
        return why.value == 1

    def run(self, instructions: int, stops=()) -> bool:
        """Run with timers and their interrupts. The core counts time in instructions: a timer counts once for each.
        True if it stopped at one of `stops`."""
        return self._run(instructions, stops, TICK)

    def run_to(self, stops, budget: int = 400_000, leave: bool = False) -> bool:
        """Run without timers until the program is about to execute one of `stops`. False if the budget ran out first.
        `leave`: standing on a stop now, go on from it."""
        return self._run(budget, stops, SKIP_FIRST if leave else 0)

    def record(self, *sfrs: int) -> None:
        """Start a record of every xdata access, and of every write to the special registers `sfrs`."""
        mask = bytearray(16)
        for n in sfrs:
            mask[n - 0x80 >> 3] |= 1 << (n & 7)
        self._check(self._lib.emu8051_log(self._h, 1, bytes(mask)))

    def recorded(self) -> list[tuple[str, int, int]]:
        """What was recorded since the last call, in order: ("read"|"write"|"sfr", address, value)."""
        count = C.c_size_t()
        self._check(self._lib.emu8051_events(self._h, None, 0, C.byref(count), 0))
        out = (C.c_uint32 * max(count.value, 1))()
        self._check(self._lib.emu8051_events(self._h, out, count.value, C.byref(count), 1))
        return [(KINDS[w >> 24], w & 0xFFFF, w >> 16 & 0xFF) for w in out[: count.value]]

    def iram_written(self) -> set[int]:
        """Which internal bytes instructions have written since the last call."""
        out = (C.c_uint8 * 256)()
        self._check(self._lib.emu8051_iram_written(self._h, out, 1))
        return {i for i, hit in enumerate(out) if hit}

    def serve_xdata(self, read, write) -> None:
        """Answer every xdata access from Python: `read(address) -> value`, `write(address, value)`."""

        def answer(_context, address, is_write, value):
            try:
                if is_write:
                    write(address, value[0] & 0xFF)
                else:
                    value[0] = read(address) & 0xFF
                return 0
            except BaseException as e:  # noqa: BLE001 - it must not unwind into the library
                self._error = e
                return 1

        self._model = _MODEL(answer)
        self._check(self._lib.emu8051_set_model(self._h, self._model, None))
