"""The no-programmer ladder: each stage, decided from the bytes alone.

  clamp    stages.is_clamp_change
  loader   the clamp image plus the fail-safe loader, and nothing else
  fixes    the loader image with the application of fixes_with_loader.json, and nothing else
           (optional: the menu block brings the same fixes at run time)
  manager  the loader image, or the fixes image, with manager-ab.module in the module sector
  copy-a   a manager image with a valid code copy in the 64 KB block of copy A
  copy-b   the same for copy B
  cal-a    over an image whose menu reads it: calibration copy A holds a calibration and nothing else, newer than
           copy B's (calstore.py), or it is erased (optional, as is cal-b)
  cal-b    the same for calibration copy B

The digests are pinned here so that editing a patch file or rebuilding a module does not widen a
stage (fwtool/tests/test_fwtool_ladder.py compares them with the files). No file name or option decides a
stage.

A code copy is checked as the manager checks it, and its code must be in LINTED_BODIES. The manager
calls that code through a register, and its lint accepts the call only because every body that
reaches a copy has passed the slot lint (firmware/loader/module_lint.json, `body_call`). `fwtool copy` lints
when it builds; the pin is what holds at flash time. A pin was chosen over linting again here
because it needs nothing but this file: the lint needs cargo, the decompressed application, the
symbol tables and the hook list of the build, none of which is in the two images, and a stage is
decided from the bytes alone. An unknown body is no stage, whatever is or is not installed.
"""

import hashlib
import struct
import zlib
from collections.abc import Callable
from dataclasses import dataclass

from . import calstore, layout, module, slot, stages
from .builder import changed_sectors
from .firmware import Descriptor, ImageError, app_stream, sha256

# sha256 of the decompressed application.
CLAMP_APP = "d76418f18a79056c5b2b9bbbe0eff4ecc76cf2692ed045d62e4c4736b61e3bd9"
FIXES_APP = "14061e97b9201cd755172b32d785a4120df3ff50a37f0a217ce4dd9e6269783e"
# sha256 of the 0x3800-byte prefix with the loader, its CRC words (SPARES) zeroed.
LOADER_PREFIX = "61c9aed7a812770f9830116583d0e260d0a24403598898f9f5c3b1a093585c83"
# sha256 of the module sector: the menu manager's module padded with ff.
MANAGER_SECTOR = "9d8b82c3e1241d6530e81a3a66b23043a5dbbf663a4dace40e151a995948ef48"
# body_digest of every code body that may go into a copy. Add one only for a body that `fwtool copy`
# built (so the slot lint passed on it) and that was reviewed; drop the ones no longer wanted.
LINTED_BODIES = frozenset({
    # the plain Custom menu, Firmware row "M2T102 C1", 25,213 bytes
    "a9a28ed6e9ee73eef3fff516b7f3f8523b343682ff99ff058e66073d1b97bc6c",
    # the live calibration build, Firmware row "M2T102 C2", 43,161 bytes
    "b09494673519970baa5a3f239fb94dc5f2f9addd0424293019d4b67189c7045d",
    # the same, Firmware row "M2T102 C3": stored 3D tables, 49,649 bytes
    "ed757102dcadd3e6ba82a65bfb790e0255ee225050036516713a2222ba7332b0",
    # the same, Firmware row "M2T102 C4": HDR modes in a list, Fast in zoned, hours used, code E7 left to stock
    "3ddd7aab2a0e4a929003df7a40f72dca2c6ce49c2901573b0fd94f5e81a7112c",
})
# The bodies above that read stored calibration data with 3D tables: C3 and C4.
CALIBRATION_READERS = frozenset({
    "ed757102dcadd3e6ba82a65bfb790e0255ee225050036516713a2222ba7332b0",
    "3ddd7aab2a0e4a929003df7a40f72dca2c6ce49c2901573b0fd94f5e81a7112c",
})
APP_ID = 0xC927621C  # module.build_id of the stock application, which the loader and manager ask for

SPARES = (layout.PREFIX_LENGTH - 4, 3964)  # where a build forces the CRC: stock place, loader's place
LOADER_SECTORS = frozenset({0x30000, 0x33000})
# The sectors in which the fixes image differs from stock (the clamp's and the loader's included).
FIXES_SECTORS = frozenset({
    0x30000, 0x33000, 0x35000, 0x41000, 0x42000, 0x50000, 0x52000, 0x63000, 0x67000, 0x69000, 0x6A000, 0x6B000,
    0x7E000, 0x7F000, 0x81000, 0x82000, 0xC3000, 0xC4000, 0xC5000, 0xC6000, 0xC7000, 0xC8000, 0xC9000})


@dataclass(frozen=True)
class Stage:
    name: str
    title: str  # in the sentence the user types
    record: str  # the ledger record that says it was seen working
    built: bool  # made by `fwtool build`: its report is asked for
    optional: bool = False  # a later stage does not ask for its record


STAGES = (
    Stage("clamp", "stage 1, the record-select clamp", "E11", True),
    Stage("loader", "stage 2, the fail-safe loader", "E12", True),
    Stage("fixes", "stage 3, the fixes bundle", "E13", True, optional=True),
    Stage("manager", "stage 4, the menu manager", "E14", False),
    Stage("copy-a", "stage 5, code copy A", "E15", False),
    Stage("copy-b", "stage 6, code copy B", "E16", False),
)
if layout.CALIBRATION_COPIES:  # only while the layout policy names them
    STAGES += (Stage("cal-a", "stage 7, calibration copy A", "E17", False, optional=True),
               Stage("cal-b", "stage 8, calibration copy B", "E18", False, optional=True))
BY_NAME = {s.name: s for s in STAGES}


def records_before(stage: Stage) -> tuple[str, ...]:
    """The ledger records of the stages that `stage` cannot go without."""
    return tuple(s.record for s in STAGES[: STAGES.index(stage)] if not s.optional)


def all_sectors() -> frozenset[int]:
    """Every sector any stage writes: the most that a way back to stock on this route may touch."""
    copies = {at for base in (*layout.CODE_COPIES, *layout.CALIBRATION_COPIES)
              for at in range(base, base + layout.CODE_COPY_BYTES, layout.SECTOR)}
    return frozenset(stages.CLAMP_SECTORS | LOADER_SECTORS | FIXES_SECTORS | {layout.MODULE_AREA} | copies)


def copy_problem(block: bytes, at: int) -> str | None:
    """Why the 64 KB `block` does not hold a copy manager-ab would load from flash address `at`."""
    if block[:4] != slot.MAGIC:
        return "no code header"
    if block[0x1D] != slot.MANAGER_IF:
        return f"manager interface {block[0x1D]}, not {slot.MANAGER_IF}"
    header = bytearray(block[: slot.HEADER])
    header[0x1D] = 0  # parse_header reads the home block and the interface as one word
    try:
        parsed = slot.parse_header(bytes(header), APP_ID, at)
    except (slot.SlotError, ValueError, struct.error) as e:
        return str(e)
    if zlib.crc32(block[8 : slot.HEADER + parsed.length]) != parsed.crc:
        return "CRC"
    return None


def body_digest(body: bytes, entry: int) -> str:
    """What LINTED_BODIES holds: sha256 of the entry offset (4 bytes, little-endian), then the body. The
    sequence number, the copy's block and the CRC are left out: they differ between the two copies."""
    return hashlib.sha256(struct.pack("<I", entry) + body).hexdigest()


def copy_digest(block: bytes) -> str:
    """body_digest of the copy in `block`, which copy_problem has passed."""
    length, entry = struct.unpack_from("<II", block, 0x10)
    return body_digest(block[slot.HEADER : slot.HEADER + length], entry)


def loader_app_id(image: bytes) -> int:
    """The application id that a module or code copy for `image` must carry. The fail-safe loader and
    the manager compare it with the stock id built into them, whatever application is running."""
    app = app_stream(image).data
    return APP_ID if sha256(app) in (CLAMP_APP, FIXES_APP) else module.build_id(app)


def _app(image: bytes) -> str:
    return sha256(app_stream(image).data)


def _prefix(image: bytes) -> str:
    start = Descriptor.at(image, layout.DESCRIPTOR).prefix
    prefix = bytearray(image[start : start + layout.PREFIX_LENGTH])
    for at in SPARES:
        prefix[at : at + 4] = bytes(4)
    return sha256(bytes(prefix))


def _only(before: bytes, after: bytes, *spans: tuple[int, int]) -> bool:
    """`after` differs from `before` inside `spans` (start, length) at most."""
    rest = bytearray(after)
    for start, length in spans:
        rest[start : start + length] = before[start : start + length]
    return bytes(rest) == before


def _sector_is(image: bytes, at: int, digest: str) -> bool:
    return hashlib.sha256(image[at : at + layout.SECTOR]).hexdigest() == digest


def _on_fixes(image: bytes) -> bool:
    return _prefix(image) == LOADER_PREFIX and _app(image) == FIXES_APP


def _on_loader_or_fixes(image: bytes) -> bool:
    return _prefix(image) == LOADER_PREFIX and _app(image) in (CLAMP_APP, FIXES_APP)


def _loader(before: bytes, after: bytes, sectors: tuple[int, ...]) -> bool:
    if not set(sectors) <= LOADER_SECTORS:
        return False
    start = Descriptor.at(before, layout.DESCRIPTOR).prefix
    return (_app(before) == CLAMP_APP and _app(after) == CLAMP_APP and _prefix(before) != LOADER_PREFIX
            and _prefix(after) == LOADER_PREFIX and _only(before, after, (start, layout.PREFIX_LENGTH)))


def _fixes(before: bytes, after: bytes, sectors: tuple[int, ...]) -> bool:
    if not set(sectors) <= FIXES_SECTORS:
        return False
    old, new = Descriptor.at(before, layout.DESCRIPTOR), Descriptor.at(after, layout.DESCRIPTOR)
    stream = app_stream(before)
    return (old == new and _app(before) == CLAMP_APP and _on_fixes(after) and _prefix(before) == LOADER_PREFIX
            and _only(before, after, (old.prefix, layout.PREFIX_LENGTH), (stream.start, stream.length)))


def _manager(before: bytes, after: bytes, sectors: tuple[int, ...]) -> bool:
    return (sectors == (layout.MODULE_AREA,) and _on_loader_or_fixes(before)
            and _sector_is(after, layout.MODULE_AREA, MANAGER_SECTOR))


def _copy(at: int) -> Callable[[bytes, bytes, tuple[int, ...]], bool]:
    def judge(before: bytes, after: bytes, sectors: tuple[int, ...]) -> bool:
        block = after[at : at + layout.CODE_COPY_BYTES]
        return (all(at <= s < at + layout.CODE_COPY_BYTES for s in sectors)
                and _sector_is(before, layout.MODULE_AREA, MANAGER_SECTOR) and _on_loader_or_fixes(before)
                and copy_problem(block, at) is None and copy_digest(block) in LINTED_BODIES)

    return judge


def unreviewed_copy(before: bytes, after: bytes) -> str | None:
    """The digest of a sound code copy that `after` brings and LINTED_BODIES does not hold, or None."""
    for at in layout.CODE_COPIES:
        block = after[at : at + layout.CODE_COPY_BYTES]
        if block != before[at : at + layout.CODE_COPY_BYTES] and copy_problem(block, at) is None:
            if (digest := copy_digest(block)) not in LINTED_BODIES:
                return digest
    return None


def running_body(image: bytes) -> str | None:
    """The digest of the code the manager runs: the valid copy with the higher sequence number."""
    found = []
    for at in layout.CODE_COPIES:
        block = image[at : at + layout.CODE_COPY_BYTES]
        if copy_problem(block, at) is None:
            found.append((struct.unpack_from("<I", block, 0x18)[0], copy_digest(block)))
    return max(found)[1] if found else None


def _calibration(at: int) -> Callable[[bytes, bytes, tuple[int, ...]], bool]:
    return lambda before, after, sectors: calibration_refusal(before, after, sectors, at) is None


def calibration_refusal(before: bytes, after: bytes, sectors: tuple[int, ...], at: int) -> str | None:
    """Why writing `sectors` is not one new or erased calibration in the copy at `at`, and nothing else."""
    if not all(at <= s < at + layout.CALIBRATION_BYTES for s in sectors):
        return "a calibration is written alone, into one copy: sectors outside that copy change too"
    if at not in sectors:
        return "the sector with the calibration's block does not change: give the new data a higher sequence number"
    if not _sector_is(before, layout.MODULE_AREA, MANAGER_SECTOR) or not _on_loader_or_fixes(before):
        return "the image under it has no loader and menu manager"
    if running_body(before) not in CALIBRATION_READERS:
        return "the menu that runs on the image under it does not read stored calibration data"
    copy = calstore.block_of(after, at)
    if calstore.blank(copy):
        erased = all(after[s : s + layout.SECTOR] == b"\xff" * layout.SECTOR for s in sectors)
        return None if erased else "a copy is taken away by erasing it (ff), or by restoring the session that wrote it"
    return calstore.problem(copy, app_stream(before).data) or calstore.number_problem(after, at)


def calibration_problem(before: bytes, after: bytes) -> str | None:
    """None if this change leaves the calibration area alone or is exactly one of its two stages; else why not."""
    sectors = changed_sectors(before, after)
    heads = layout.calibration_heads(sectors)
    if not heads:
        return None
    if not layout.CALIBRATION_COPIES:
        return f"the layout policy has no calibration copies: {heads[0]:#x} and up may not be written"
    if len(heads) > 1:
        return "both calibration copies change: one at a time, so that the other stays whole"
    try:
        return calibration_refusal(before, after, sectors, heads[0])
    except (ImageError, ValueError, IndexError, OverflowError, struct.error) as e:
        return f"the images cannot be read: {e}"


def erases_calibration(after: bytes, stage: Stage) -> bool:
    at = {"cal-a": 0, "cal-b": 1}.get(stage.name)
    return at is not None and calstore.blank(calstore.block_of(after, layout.CALIBRATION_COPIES[at]))


def identify(before: bytes, after: bytes) -> Stage | None:
    """The stage that writing `after` over `before` performs, or None. Forward only; anything that
    cannot be read is no stage."""
    sectors = changed_sectors(before, after)
    if not sectors:
        return None
    if stages.is_clamp_change(before, after, sectors, forward_only=True):
        return BY_NAME["clamp"]
    judges = (("loader", _loader), ("fixes", _fixes), ("manager", _manager),
              ("copy-a", _copy(layout.CODE_COPIES[0])), ("copy-b", _copy(layout.CODE_COPIES[1])),
              *((f"cal-{n}", _calibration(at)) for n, at in zip(calstore.NAMES, layout.CALIBRATION_COPIES)))
    for name, judge in judges:
        try:
            if judge(before, after, sectors):
                return BY_NAME[name]
        except (ImageError, ValueError, IndexError, OverflowError, struct.error):
            continue
    return None
