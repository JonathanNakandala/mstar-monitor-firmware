"""Fixed addresses of the UP2718Q flash, and what must never be written.

The map in words: docs/dell-up2718q/custom-firmware.md; what a wrong byte can do: docs/how/write-faults.md.
"""

import json
from pathlib import Path
from typing import NamedTuple

from . import chipcmds

FLASH_SIZE = 16 * 1024 * 1024  # MX25L12835F, JEDEC C2 20 18 (read live); the part number rests on it (inferred)
JEDEC_ID = bytes([0xC2, 0x20, 0x18])
SECTOR = 4096
PAGE = 256

TRAILER_CRC_AT = 0x2C2260  # CRC-32 of [0, 0x2c2260), stored big-endian; the loader ignores it

# Offsets inside the uncompressed prefix (relative to its flash start).
PREFIX_LENGTH = 0x3800
INFO_MAGIC_AT = 0x1100
INFO_MAGIC = 0x55AA5678
MARKER_AT = 0x1147
MARKER = bytes([0xBE, 0xAD, 0xDE])
IMAGE_LENGTH_AT = 0x114A  # u32 LE: prefix + stream + 6
SECOND_MAGIC_POINTER_AT = 0x114E  # u32 LE: flash offset of the second-slot magic
SECOND_MAGIC = 0x55AAABCD

# Every program from here up is one data byte per command (isp.program_page). See "Frames and the
# chip". Not the same as the first free sector: 0x2d0000-0x93ffff is written only as below.
SAFE_FROM = 0x940000

# Top address bytes that are chip opcodes, from the complete command table of the datasheet
# (chipcmds.py; derived, not typed here). With one data byte a lost 02 leaves a 4-byte command whose
# opcode is that byte; with a full page it leaves a 259-byte one. Refused: every listed command from
# 0x94 up that is not a read or an inert one (erase, chip erase, enter OTP, deep power-down, and the
# advanced-protection commands, which only act with WPSEL = 1, never read here), the two unlisted
# erase aliases of other parts (D7, DC), and four quiet listed ones kept from the first version
# (99, A7, AB, C1). 0x20 and 0x52 are erases below SAFE_FROM, where nothing is written. Every other
# opcode from 0x94 up is either listed and quiet (9F AF B0 BB C0 E0 E2 EB F5) or not in the table, which
# note 1 says may enter a hidden mode (not known); no rule can fence those.
OPCODE_BLOCKS = chipcmds.hazards(0x94)

# The refuse ranges live in one data file shared with mstarfw's flash plan (schema mstarfw.layout-policy/2; v1 still loads).
# Read by path: The "refuse" class always holds. "locked-span" and
# "commit-last" are enforced only when a caller opts in (write_class(..., locked_span=True);
# off by default), so the default behaviour is unchanged.
POLICY_FILE = (Path(__file__).resolve().parents[1] / "mstarfw" / "src" / "mstarfw" / "data" / "layout_policy"
               / "dell-up2718q.json")
SCHEMAS = ("mstarfw.layout-policy/1", "mstarfw.layout-policy/2")
CLASSES = ("refuse", "locked-span", "commit-last", "open")
# What a v1 file did not say: the values the first version had fixed (Dell). Not a policy for any other family.
V1_DEFAULTS = {"descriptor_at": "0x10000", "table_at": "0x32080", "write_floor": "0x30000", "chip": None,
               "image_kind": None, "levels_allowed": ["L0"]}


def load_policy(path: Path = POLICY_FILE) -> dict:
    policy = json.loads(path.read_text(encoding="utf-8"))
    if policy.get("schema") not in SCHEMAS:
        raise ValueError(f"{path}: unknown layout policy schema {policy.get('schema')!r}")
    if policy["schema"].endswith("/1"):
        policy = {**V1_DEFAULTS, "family": path.stem, **policy}
    for key in ("family", "descriptor_at", "table_at", "write_floor", "chip", "image_kind", "levels_allowed"):
        if key not in policy:
            raise ValueError(f"{path}: layout policy v2 lacks {key!r}")
    if policy["chip"] is not None and not {"jedec", "size"} <= policy["chip"].keys():
        raise ValueError(f"{path}: chip must be null or have jedec and size")
    for r in policy["locked-span"]:
        if not isinstance(r.get("relocated_by", ""), str):
            raise ValueError(f"{path}: relocated_by must be a string naming how the span moves")
    floor = int(policy["write_floor"], 16)
    if not any(int(r["start"], 16) <= 0 and floor <= int(r["end"], 16) for r in policy["refuse"]):
        raise ValueError(f"{path}: no refuse range covers [0, write_floor)")
    return policy


def _ranges(policy: dict, cls: str) -> tuple[tuple[int, int, str], ...]:
    return tuple((int(r["start"], 16), int(r["end"], 16), r["label"]) for r in policy[cls])


POLICY = load_policy()
WRITE_FLOOR = int(POLICY["write_floor"], 16)  # nothing below this is ever written over ISP
DESCRIPTOR = int(POLICY["descriptor_at"], 16)
PARTITION_TABLE = int(POLICY["table_at"], 16)

# (start, end, why). Ranges the writer refuses, by sector overlap.
PROTECTED: tuple[tuple[int, int, str], ...] = (
    *_ranges(POLICY, "refuse"),
    # Free flash the writer will not touch: one entry per opcode block (see OPCODE_BLOCKS).
    *((a2 << 16, a2 + 1 << 16, f"a program here that loses its 02 byte starts with {a2:#04x}, "
       f"{why}") for a2, why in OPCODE_BLOCKS.items()),
)
# Free flash that a target image may not change (Flasher.apply refuses it before touching the chip).
# Not in PROTECTED: a repair of damage found there must still be possible. A repeated 02 lands in
# boot or standby code from here, and a lost 02 can be a 32 KB erase (52) or another chip command.
NO_NEW_DATA = (0x400000, SAFE_FROM)
PROTECTED_PARTITIONS = frozenset({0x0109, 0xD000})

FREE_AREA = 0x2D0000  # zero-filled from here to the end of the chip

# The stock flash driver believes the 16 MB chip is an 8 MiB MX25L64 (its init, 0x2a40cf, copies
# that table entry) and flash_read asserts, looping for ever, at any offset from here up. Nothing
# the running application reads may be at or above this.
APP_READ_LIMIT = 0x800000

# Frames and the chip. A program is `10 02 a2 a1 a0 d...` on the ISP channel (10 is the bridge's
# write code; the chip sees `02 a2 a1 a0 d...`). The chip checks only that the command ends on a
# byte boundary; it does not count bytes (datasheet MX25L12835F v1.7, section 8 note 5 and 9-23).
# What one lost or repeated byte does, for a program of 0xa2a1a0 with data d:
#   10 lost            no chip command (assumed: the bridge drops it)
#   10 repeated        chip opcode 10: no command
#   02 repeated        program at 0x02a2a1, data a0 d...: padding for a2 >= 0x94, else CODE
#   02 lost            opcode a2, then a1 a0 d...: an ERASE if a2 is 20/52/D8 and one data byte was
#                      sent (4 bytes). A longer frame is too long for an erase
#   a2 lost            address a1 a0 d0, data d1...: with one data byte there is none left
#   a1 or a0 lost      address shifts, same: no data left for a one-byte frame
#   d lost             no data left
#   a2 repeated        address a2 a2 a1, data a0 d: the same 64 KB block
#   a1 repeated        address a2 a1 a1, data a0 d: the same 64 KB block
#   a0 or d repeated   the same page
# So one data byte per command leaves only: a program inside the 64 KB block being written, two
# bytes in the padding at 0x02a2a1 (a2 >= 0x94: erased in the dump), and an erase if the top
# address byte is a 4-byte erase opcode. A full page (257 bytes with 02 repeated, or a2 lost) also
# lands at a1 00 d0 on a lost a2: in firmware for a1 < 0x30, and in another slot above that.
# Hence: from SAFE_FROM every program is one byte (or, opt-in, a full page where the images show that
# page 0 of block a1 is all zero: full_page_refusal), and the OPCODE_BLOCKS (and everything below
# SAFE_FROM that is not already written) are refused.
# Erase `10 20 a2 a1 a0`: every single fault changes its length (5 or 3 bytes) or its opcode, and
# the chip is ASSUMED to execute an erase only at exactly 4 bytes (the datasheet says "CS# must go
# high exactly at the byte boundary ... of the address byte", not what extra bytes do). If it
# ignored an extra byte, a repeated 20 would erase 0x20a2a1: boot code. Nothing in fwtool can
# prevent that; the tests state it as the assumption.
#
# Where the module lives: one 4 KB sector, below APP_READ_LIMIT, in free zero-filled flash (it
# is also inside the range of the dormant second slot: the two cannot be used together).
# A lost opcode byte then makes 0x37 the opcode, which is no command of the chip; a lost address or
# data byte leaves no data. A repeated 02 makes it program two bytes at MODULE_LANDING, which are
# zero, so nothing changes. With longer frames that would program over standby-CPU code.
MODULE_AREA = 0x374000
# The loader's chosen area above the second slot. Planned, and written to a simulated chip
# only: it lies inside NO_NEW_DATA, and its landing (0x024400) is NOT zero in the Dell dump, so the landing check
# below refuses it on a chip that holds that image. No other address is a module area.
SIM_MODULE_AREA = 0x440000
MODULE_AREAS = (MODULE_AREA, SIM_MODULE_AREA)


def module_landing(area: int) -> tuple[int, int]:
    """(start, end) that a repeated 02 programs while the module sector at `area` is written: must be all zero."""
    start = padding_page_of(area) | area >> 8 & 0xFF
    return start, start + 17


MODULE_LANDING = (0x023740, 0x023751)  # module_landing(MODULE_AREA), checked before writing the sector

# The menu manager's two code copies (loader/slot.py), each a 64 KB block above SAFE_FROM.
CODE_COPIES = (0xA10000, 0xA20000)
CODE_COPY_BYTES = 0x10000

# The two copies of the stored HDR calibration (calstore.py), 64 KB each. The block is here whatever the policy says, so
# that no write can reach it by another way; the copies exist for fwtool only if the policy file names exactly them.
CALIBRATION_AREA = (0xA30000, 0xA50000)
CALIBRATION_BYTES = 0x10000


def calibration_copies(policy: dict) -> tuple[int, ...]:
    found = tuple((int(c["start"], 16), int(c["end"], 16)) for c in policy.get("calibration-copies", []))
    whole = tuple((at, at + CALIBRATION_BYTES) for at in range(*CALIBRATION_AREA, CALIBRATION_BYTES))
    if found and found != whole:
        raise ValueError(f"the calibration copies of the policy are not {[(hex(a), hex(b)) for a, b in whole]}")
    return tuple(at for at, _ in found)


CALIBRATION_COPIES = calibration_copies(POLICY)


def calibration_heads(sectors) -> list[int]:
    """The first sector of each calibration copy that `sectors` touch. It holds the block that makes a copy count, so it
    is erased before any other sector of the copy and written after all of them (flasher.py)."""
    start, end = CALIBRATION_AREA
    return sorted({s - s % CALIBRATION_BYTES for s in sectors if start <= s < end})


SLOT_MAGIC_AT = FREE_AREA + 0x40  # where an installed second slot has SECOND_MAGIC

# Erased padding in the PM bank, where a repeated opcode byte moves programs above SAFE_FROM: the frame
# `02 02 a2 a1 a0 d...` programs at 0x02a2a1, so a program in block a2 (0x94 or more) can damage the
# page 0x02a200 and no other. Every such page lies in 0x029400-0x02ffff, which is erased in the dump
#. The loader does not check it and nothing was found that reads it (inferred); the trailer CRC covers it
# and the loader ignores that. The flasher forgives damage there (flasher.forgive_padding): it can
# only clear bits, cannot be repaired over ISP (below the write floor) and needs no repair.
PADDING_START = 0x029400
PADDING_END = 0x030000
# The earlier, narrower range: only the last 4 KB of the padding was forgiven. Kept for importers.
SPILL = 0x02F000
SPILL_END = PADDING_END


def padding_page_of(address: int) -> int:
    """The page that a repeated 02 turns a program at `address` into (frame 02 02 a2 a1 ...)."""
    return 0x020000 | (address >> 8 & 0xFFFF) & ~0xFF


# Full-page programs (opt-in, flasher.Config.fast_pages). One page program of 2 to 256 data bytes at a
# 256-byte aligned address `a2 a1 00`; where can one lost or repeated byte put the data?
#   10 lost or repeated      nowhere (assumed, A2)
#   02 lost                  opcode a2 with 3 + n bytes: no listed non-quiet command has that length
#                            except WRSPB/WRDPB (5, 6 bytes), whose blocks are refused with the rest
#   02 repeated              the padding page 0x02a200 (see PADDING_START)
#   a2 lost                  PP at a1 00 d0, data d1...: PAGE 0 OF BLOCK a1, wrapping in that page
#   a1 lost                  PP at a2 00 d0: page 0 of the block being written
#   a2 repeated              PP at a2 a2 a1: page a2 of the block being written
#   a1 repeated, a0 lost or repeated, data lost or repeated   the page being written
# So the one new landing outside the block is page 0 of block a1. A program changes no bit of an
# all-zero page, so a full page is allowed only where that page is all zero in the chip as read and
# in the image to be written (flasher.fast_page_ok). From a1 < 0x2d that is never so (firmware).
FAST_MIN_BYTES = 2  # one data byte is the single-byte frame: a lost 02 would be a 4-byte erase


def full_page_refusal(address: int, length: int) -> str | None:
    """Why a program of `length` bytes at `address` may not be sent as one command, from the address
    alone (the images decide the rest: landing_page)."""
    if address % PAGE or not FAST_MIN_BYTES <= length <= PAGE:
        return "a full-page program is 2-256 bytes at a 256-byte aligned address"
    if address < SAFE_FROM or sector_of(address) == MODULE_AREA:
        return f"below {SAFE_FROM:#x}, or the module sector: one byte per command"
    if reason := protected_reason(sector_of(address)):
        return reason
    if landing_page(address) < FREE_AREA:
        return f"a lost a2 byte would program {landing_page(address):#x}, which is firmware"
    return None


def landing_page(address: int) -> int:
    """Where a full-page program at `address` (a2 a1 00) goes if its a2 byte is lost: a1 00 d0."""
    return (address >> 8 & 0xFF) << 16


def sector_of(address: int) -> int:
    return address - address % SECTOR


LOCKED_SPANS = _ranges(POLICY, "locked-span")
COMMIT_LAST = _ranges(POLICY, "commit-last")


def landing_hazard(address: int) -> bool:
    """True if a full-page program at `address` must not be sent as one command: its lost-a2 landing
    page (landing_page) lies in a sector that overlaps a policy refuse, locked-span or commit-last range.
    Such pages go one data byte per command, where a lost a2 byte leaves no data to program (found
    by the fault tests). Independent of Config.locked_span (the trailer area is guarded
    either way). Opcode blocks are not included: a stray page there lands in unused flash, which the
    final verify reports and a resume repairs. Checked in isp.program_page, so no caller can skip it."""
    start = sector_of(landing_page(address))
    return any(_hits(start, lo, hi) for lo, hi, *_ in (*_ranges(POLICY, "refuse"), *LOCKED_SPANS, *COMMIT_LAST))


# Refuse ranges that a locked-span range supersedes when locked spans are enabled (the trailer area:
# its bytes are then carried and compared, and only the CRC word between them may change).
_SUPERSEDED = tuple(r for r in _ranges(POLICY, "refuse")
                    if any(r[0] <= lo and hi <= r[1] for lo, hi, _ in LOCKED_SPANS))


class WriteClass(NamedTuple):
    """kind: refuse | locked-span | commit-last | open. `reason` is set for refuse only."""
    kind: str
    reason: str | None = None


def _hits(sector: int, start: int, end: int) -> bool:
    return sector < end and sector + SECTOR > start


def write_class(sector: int, chip: bytes | None = None, target: bytes | None = None, *,
                locked_span: bool = False) -> WriteClass:
    """How the 4 KB sector at `sector` may be written.

    refuse: never (boot code, partition 0109, opcode blocks, outside the chip).
    locked-span (needs locked_span=True): the sector holds spans that are carried from the chip; given
      `chip` and `target`, the sector is refused if the target differs from the chip inside a span.
    commit-last: written after every other sector (the trailer sector), still subject to its spans.
    open: ordinary.
    With locked_span=False the trailer area stays in the refuse class, exactly as before."""
    for rng in PROTECTED:
        if locked_span and rng in _SUPERSEDED:
            continue
        if _hits(sector, rng[0], rng[1]):
            return WriteClass("refuse", rng[2])
    if sector < 0 or sector + SECTOR > FLASH_SIZE:
        return WriteClass("refuse", "outside the chip")
    if not locked_span:
        return WriteClass("open")
    kind = "open"
    for start, end, why in LOCKED_SPANS:
        if not _hits(sector, start, end):
            continue
        kind = "locked-span"
        if chip is not None and target is not None:
            a, b = max(sector, start), min(sector + SECTOR, end)
            if chip[a:b] != target[a:b]:
                return WriteClass("refuse", f"the target changes {a:#x}-{b:#x}, a locked span ({why}): "
                                  "carried from the chip, never rewritten")
    if any(_hits(sector, start, end) for start, end, _ in COMMIT_LAST):
        return WriteClass("commit-last")
    return WriteClass(kind)


def protected_reason(sector: int, *, locked_span: bool = False) -> str | None:
    """Why the 4 KB sector at `sector` must not be erased, or None (the refuse class of write_class)."""
    return write_class(sector, locked_span=locked_span).reason
