"""Second-slot planner and verifier (PLANNING AND VERIFYING ONLY: no function here writes a flash or a file meant to be flashed).

The arithmetic comes from the stage-2 code at 0x50cd..0x555b, read independently (`fwtool/slots.py` is the matching builder and is
only read for comparison). Stage 2 reads the u32 at descriptor+0x18 as a flash offset W; at W sits a second descriptor with the same layout as
the primary: {P, load, load_end, E, 0, CRC, 0, 0}. The slot is used when every test below passes; any failure falls back to the primary
descriptor after at most one wasted CRC pass. `plan` computes the layout of such a slot for an image (all in memory), `verify` replays the
loader's tests on an image, and `judge` asks the Rust emulator which copy of the application the boot really took.
Evidence tags: [C] listing/bytes, [I] inferred, [U] unknown. Untested on hardware.
"""

from __future__ import annotations

import json
import struct
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mstarfw.core.checksums import crc32_boot
from mstarfw.core.errors import FormatError
from mstarfw.image import emurun, layout

SECTOR = 4096
SLOT_BASE = 0x2D0000  # first free sector of the Dell flash [C]; same default as fwtool slots.SLOT_DESCRIPTOR
MAGIC_OFF = 0x40  # end magic inside the slot descriptor sector (fwtool choice)
PREFIX_OFF = 0x1080  # slot prefix after the descriptor sector (fwtool choice)
END_MAGIC, START_MAGIC, MARKER = 0x55AAABCD, 0x55AA5678, b"\xbe\xad\xde"
START_AT, MARKER_AT, LENGTH_AT, POINTER_AT, WINDOW_AT = 0x1100, 0x1147, 0x114A, 0x114E, 0x2008  # inside the prefix [C]
LOADER_BASE, DEFAULT_WINDOW, LOAD_ADDR = 0x20000, 0x400000, 0x200000  # lower bound L, window R when +0x1c != 0, the constant hand-off [C]
TOOL_LIMIT = 0x400000  # the tool stays below 4 MB: CPU-window reach above is untested [U]
MODULE_AT, MODULE_MAGIC = 0x374000, b"AEMD"
FLASH = 0x1000000
PREFIX_ENTRY = 0x200100  # stage 2 jumps here after the copy [C]
Step = tuple[str, str, str, bool, str]  # id, what, value, ok, tag


def u32(d: bytes, at: int) -> int:
    return struct.unpack_from("<I", d, at)[0]


@dataclass
class Plan:
    base: int
    desc_at: int
    armed_word: int
    prefix: int  # P of the slot
    load: int
    load_end: int
    end: int  # E of the slot
    length: int
    crc: int
    pointer: int  # value of +0x114e in the slot's prefix copy
    window: int
    source_prefix: int
    findings: list[tuple[str, str, str, str]] = field(default_factory=list)
    erase: list[int] = field(default_factory=list)  # sectors holding 0x00 bytes that need an erase before programming
    header: bytes = b""
    copy: bytes = b""

    @property
    def ok(self) -> bool:
        return not any(f[0] == "fail" for f in self.findings)

    def words(self) -> list[int]:
        return list(struct.unpack_from("<8I", self.header))

    def as_dict(self) -> dict[str, Any]:
        return {"slot_descriptor": self.base, "slot_prefix": self.prefix, "load": self.load, "load_end": self.load_end, "end": self.end,
                "length": self.length, "crc32": self.crc, "end_magic_at": self.pointer, "window": self.window, "words": self.words(),
                "below_4mb_by": TOOL_LIMIT - self.end, "descriptor_word_at": self.desc_at + 0x18, "descriptor_word_now": self.armed_word,
                "erase_sectors": len(self.erase), "ok": self.ok}


def _fixed_flash(data: bytes) -> bytearray:
    """The image padded with erased bytes to the 16 MiB chip (a shorter image has the missing flash free)."""
    if len(data) > FLASH:
        raise FormatError(f"image is {len(data)} bytes; a flash image is at most {FLASH}")
    return bytearray(data) + bytearray(b"\xff" * (FLASH - len(data)))


def plan(data: bytes, base: int = SLOT_BASE) -> Plan:
    lay = layout.scan(data)
    if lay.desc is None or lay.descriptor_at is None:
        raise FormatError("no descriptor found: the second-slot arithmetic needs a Dell-shaped image")
    p, load, load_end, end0, _, _, word, _ = lay.desc[:8]
    d = lay.descriptor_at
    if p + 0x200C > len(data) or end0 > len(data) or p >= end0:
        raise FormatError(f"descriptor prefix {p:#x} / end {end0:#x} do not lie inside the image")
    length = u32(data, p + LENGTH_AT)
    pl = Plan(base, d, word, base + PREFIX_OFF, load, load_end, base + PREFIX_OFF + length, length, 0, base + MAGIC_OFF,
              int.from_bytes(data[p + WINDOW_AT:p + WINDOW_AT + 4], "big"), p)
    add = lambda lv, code, msg, tag="[C]": pl.findings.append((lv, code, msg, tag))  # noqa: E731
    if d != 0x10000:
        add("warn", "descriptor-at", f"descriptor at {d:#x}: the arithmetic was read on the Dell (descriptor 0x10000); HP differs in the constant [I]", "[I]")
    if base % SECTOR:
        add("fail", "base-aligned", f"slot descriptor {base:#x} is not sector aligned")
    if p + length != end0:
        add("warn", "length-vs-end", f"primary E {end0:#x} differs from P + length ({p + length:#x})", "[I]")
    if load != LOAD_ADDR:
        add("fail", "load-address", f"load {load:#x}: stage 2 jumps to the constant {PREFIX_ENTRY:#x}, so the slot copy must load at {LOAD_ADDR:#x}")
    if load_end - load != length:
        add("fail", "copy-length", f"descriptor copy length {load_end - load:#x} differs from the length at +{LENGTH_AT:#x} ({length:#x}); the copy length comes from the descriptor")
    if u32(data, p + START_AT) != START_MAGIC:
        add("fail", "start-magic", f"prefix +{START_AT:#x} is not {START_MAGIC:#x}: stage 2 would reject the slot")
    if data[p + MARKER_AT:p + MARKER_AT + 3] != MARKER:
        add("fail", "marker", f"prefix +{MARKER_AT:#x} is not be ad de: stage 2 would take the uncompressed copy path (not used by Dell images)")
    if u32(data, p + POINTER_AT) == pl.pointer:
        add("warn", "pointer-same", "the source prefix already points at the slot magic address", "[I]")
    if pl.end > TOOL_LIMIT:
        add("fail", "below-4mb", f"slot would end at {pl.end:#x}, past 4 MB (reach above 4 MB is untested)", "[U]")
    if pl.prefix < LOADER_BASE or pl.end >= LOADER_BASE + pl.window or pl.end > FLASH:
        add("fail", "window", f"slot [{pl.prefix:#x}, {pl.end:#x}) is outside the loader's window [{LOADER_BASE:#x}, {LOADER_BASE + pl.window:#x})")
    mem = _fixed_flash(data)
    region = bytes(mem[base:min(pl.end, FLASH)])
    used = len(region.translate(None, b"\x00\xff"))
    if used:
        first = next(i for i, b in enumerate(region) if b not in (0, 0xFF))
        add("fail", "free-flash", f"flash at {base + first:#x} is not free ({used} bytes neither 0x00 nor 0xFF in the slot range)")
    if mem[MODULE_AT:MODULE_AT + 4] == MODULE_MAGIC:
        add("fail", "module", f"a module (AEMD) is installed at {MODULE_AT:#x}; the loader silently boots the primary when a module and an armed slot coexist [C fwtool slots]")
    elif base <= MODULE_AT < pl.end:
        add("info", "module-area", f"the slot covers the module sector {MODULE_AT:#x}: slot and module exclude each other", "[C]")
    if word not in (0, base):
        add("warn", "armed-other", f"descriptor+0x18 is already {word:#x}: another slot is armed", "[I]")
    elif word == base:
        add("info", "already-armed", "descriptor+0x18 already points at this slot")
    if pl.end <= FLASH:
        pl.erase = sorted({a // SECTOR for a in range(base, pl.end) if mem[a] == 0})
    copy = bytearray(data[p:p + length])
    if len(copy) == length and length > POINTER_AT + 4:
        struct.pack_into("<I", copy, POINTER_AT, pl.pointer)  # edit first: the CRC covers it [C 66a]
        pl.copy, pl.crc = bytes(copy), crc32_boot(bytes(copy))
    else:
        add("fail", "prefix-length", f"length {length:#x} at +{LENGTH_AT:#x} does not fit the image")
    h = bytearray(struct.pack("<8I", pl.prefix, load, load_end, pl.end, 0, pl.crc, 0, 0).ljust(SECTOR, b"\xff"))
    struct.pack_into("<I", h, MAGIC_OFF, END_MAGIC)
    pl.header = bytes(h)
    return pl


# Written to desc+0x1c when arming, as fwtool does: the loader then takes a 4 MiB window as given. With 0 it first reads
# the window size through the slot's start address, so a half-written address is followed before it is checked.
FIXED_WINDOW = 1


def apply(data: bytes, pl: Plan, arm: bool = True) -> bytes:
    """The 16 MiB image with the slot written (and descriptor+0x18 and +0x1c set when `arm`), IN MEMORY, for verify/judge. Never written to a device."""
    if not pl.ok:
        raise FormatError("the plan has failing findings; refusing to build the slot image")
    out = _fixed_flash(data)
    out[pl.base:pl.base + SECTOR] = pl.header
    out[pl.prefix:pl.end] = pl.copy
    if arm:
        struct.pack_into("<2I", out, pl.desc_at + 0x18, pl.base, FIXED_WINDOW)
    return bytes(out)


@dataclass
class Verdict:
    state: str  # dormant, blank, rejected, crc-bad, good, accepted-broken
    reason: str
    steps: list[Step] = field(default_factory=list)
    slot: dict[str, int] = field(default_factory=dict)

    @property
    def boots(self) -> str:
        return "slot B" if self.state in ("good", "accepted-broken") else "primary"

    def as_dict(self) -> dict[str, Any]:
        return {"state": self.state, "reason": self.reason, "boots": self.boots, "slot": self.slot, "steps": [list(s) for s in self.steps]}


def verify(data: bytes) -> Verdict:
    """Replay stage 2's second-slot tests (66a section 1, listing 0x50cd..0x555b) on `data`. Bytes outside the image count as missing."""
    lay = layout.scan(data)
    if lay.desc is None or lay.descriptor_at is None:
        raise FormatError("no descriptor found")
    w, w1c = lay.desc[6], lay.desc[7]
    steps: list[Step] = []

    def st(i, what, value, ok, tag="[C]"):
        steps.append((i, what, value, bool(ok), tag))
        return bool(ok)

    def done(state, reason, slot=None):
        if state == "blank":
            reason = f"the slot descriptor is blank (all 0x00 or all 0xFF) and fails the loader's test ({reason}); the primary boots after one wasted CRC pass"
        return Verdict(state, reason, steps, slot or {})

    if not st("armed", "descriptor+0x18", f"{w:#x}", w != 0):
        return done("dormant", "descriptor+0x18 is 0: the loader probes offset 0, falls back and boots the primary (one extra CRC pass)")
    if not st("desc-in-image", "second descriptor inside the image", f"{w:#x}+32", w + 32 <= len(data)):
        return done("rejected", "second descriptor outside the image")
    words = struct.unpack_from("<8I", data, w)
    p, load, load_end, e, _, crc, _, _ = words
    blank = all(x == 0 for x in words) or all(x == 0xFFFFFFFF for x in words)
    slot = {"descriptor": w, "prefix": p, "load": load, "load_end": load_end, "end": e, "crc_stored": crc}
    st("window-source", "desc+0x1c (non-zero: R = 4 MB; zero: R = BE u32 at P+0x2008)", f"{w1c:#x}", True)
    window = DEFAULT_WINDOW if w1c != 0 else None
    if window is None:
        if not st("window-read", "R = BE u32 at P+0x2008 readable", f"{p:#x}", p + 0x200C <= len(data)):
            return done("blank" if blank else "rejected", "prefix outside the image")
        window = int.from_bytes(data[p + WINDOW_AT:p + WINDOW_AT + 4], "big")
    slot["window"] = window
    lo, hi = LOADER_BASE, LOADER_BASE + window
    bad = ("blank" if blank else "rejected")
    for what, ok in (("P >= L", p >= lo), ("P < L+R", p < hi), ("E >= L", e >= lo), ("E < L+R", e < hi)):
        if not st("range", what, f"P {p:#x} E {e:#x} L {lo:#x} R {window:#x}", ok):
            return done(bad, "descriptor words fail the range test: " + what, slot)
    if not st("prefix-in-image", "P + 0x3800 and E inside the image", f"{p:#x}", p + 0x3800 <= len(data) and e <= len(data)):
        return done("rejected", "slot outside the image", slot)
    ptr = u32(data, p + POINTER_AT)
    if not st("end-magic", f"u32 at flash[P+0x114e -> {ptr:#x}] == {END_MAGIC:#x}", f"{ptr:#x}", ptr + 4 <= len(data) and u32(data, ptr) == END_MAGIC):
        return done("rejected", "end magic missing at the pointed address", slot)
    if not st("start-magic", f"u32 at P+{START_AT:#x} == {START_MAGIC:#x}", "", u32(data, p + START_AT) == START_MAGIC):
        return done("rejected", "start magic missing", slot)
    if not st("marker", "be ad de at P+0x1147", "", data[p + MARKER_AT:p + MARKER_AT + 3] == MARKER):
        return done("rejected", "compression marker missing (uncompressed path, not emulated)", slot)
    calc = crc32_boot(data[p:e]) if p < e else None
    slot["crc_computed"] = calc
    if not st("crc", "CRC-32 over [P, E) equals desc+0x14", f"stored {crc:#010x} computed {calc if calc is None else format(calc, '#010x')}", calc == crc):
        return done("crc-bad", "CRC mismatch: one wasted pass, then the primary descriptor is reloaded and boots", slot)
    length = u32(data, p + LENGTH_AT)
    ok = st("handoff", "load == 0x200000 and load_end-load == length at +0x114a", f"load {load:#x} copy {load_end - load:#x} length {length:#x}", load == LOAD_ADDR and load_end - load == length)
    if not ok:
        return done("accepted-broken", "the loader accepts the slot but copies or jumps wrongly: the chip would hang", slot)
    return done("good", "all tests pass: stage 2 boots slot B", slot)


# ---- Rust boot judge ----
def _arm_off(data: bytes) -> bytes:
    d = layout.scan(data).descriptor_at
    out = bytearray(data)
    struct.pack_into("<I", out, d + 0x18, 0)
    return bytes(out)


def _until_prefix(binary: Path, img: Path, timeout: float) -> dict[str, Any]:
    out = emurun.run_emu(binary, ["run", str(img), "--until-pc", hex(PREFIX_ENTRY), "--limit", "100000000", "--json"], timeout)
    try:
        rec = json.loads(out)
    except ValueError as e:
        raise emurun.EmuError(f"emu run: output is not JSON ({e})") from None
    return {"icount": rec["icount"], "dram_sha256": rec["dram_sha256"]}


def judge(data: bytes, binary: Path, timeout: float = 120.0, workdir: Path | None = None) -> dict[str, Any]:
    """Boot `data` and its disarmed twin (descriptor+0x18 = 0) in the Rust emulator, up to the prefix entry 0x200100. The slot was taken exactly
    when the loaded DRAM differs from the twin's (the pointer at +0x114e alone makes a slot copy differ from the primary). Temporary files only."""
    if len(data) != FLASH:
        raise emurun.EmuError(f"the Rust judge takes a 16 MiB image, got {len(data)} bytes")
    with tempfile.TemporaryDirectory(prefix="mstarfw-slot-", dir=workdir) as td:
        a, b = Path(td) / "image.bin", Path(td) / "twin.bin"
        a.write_bytes(data)
        b.write_bytes(_arm_off(data))
        try:
            ra, rb = _until_prefix(binary, a, timeout), _until_prefix(binary, b, timeout)
        except emurun.EmuError as e:
            return {"reached": False, "slot_used": False, "error": str(e)}
        ms = emurun.parse_boot(emurun.run_emu(binary, ["boot", str(a)], timeout))
    return {"reached": True, "slot_used": ra["dram_sha256"] != rb["dram_sha256"], "icount": ra["icount"], "twin_icount": rb["icount"],
            "dram_sha256": ra["dram_sha256"][:16], "twin_dram_sha256": rb["dram_sha256"][:16], "app": bool(ms) and ms[-1]["phase"] == "app"}
