"""One lost or repeated byte in any frame fwtool sends: where can it do damage?

Derived from the frame format and the MX25L12835F command table (datasheet v1.7), not from the
boundary the design document proposed. `effects` is an independent model of what the chip does with
a command; the sweeps run every destination address through the real `IspFlash` and damage every
byte position of every frame it sends, once as a lost byte and once as a repeated one.

Assumptions, all from the datasheet and never tried on the part:
  A1  a command is executed only if its length is what the datasheet shows. Erase and the register
      commands are exact (the datasheet: "CS# must go high exactly at the byte boundary ... of the
      address byte"); a page program needs at least one data byte.
  A2  a frame that loses its first byte (the bridge's write code, 0x10) does nothing.
  A3  the status register reads 0x00 (QE = 0, WPSEL = 0: no quad program, no block protection
      commands that work), as read live.
  A4  write enable is set only between a WREN frame and the command after it.
"""

import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fwtool import chipcmds, flasher, layout
from fwtool.fake import FakeBridge
from fwtool.flash import FlashError
from fwtool.isp import ISP_CHANNEL, WRITE, IspFlash
from test_write_faults import START, engine, faulty, frame, mangle

ERASE_SIZES = {0x20: 0x1000, 0x52: 0x8000, 0xD8: 0x10000}
# The model of the chip is chipcmds.COMMANDS, which test_chip_commands.py checks against the datasheet.

FIRMWARE_CODE_END = 0x2938B  # code below, erased padding from here to 0x30000, in the dump
PAD_END = 0x30000

NONE, SAME_PAGE, SAME_BLOCK, PADDING = "none", "same page", "same 64 KB block", "padding"
FIRMWARE, CROSS, ERASE_FW, ERASE_FREE, CHIP_CMD, SAME_ERASE = (
    "FIRMWARE", "OTHER BLOCK", "ERASE FIRMWARE", "ERASE OTHER FREE", "CHIP COMMAND", "own erase")
SAFE = {NONE, SAME_PAGE, SAME_BLOCK, PADDING, SAME_ERASE}
FIRMWARE_LABELS = {FIRMWARE, ERASE_FW, CHIP_CMD}


ZERO_RUN = (0x2373C, 0x23754)  # [C] in the dump; layout.MODULE_LANDING lies inside it


def program_label(address: int, data: bytes, intended: int) -> str:
    """Where a page program of `data` at `address` lands, for a chip whose free area is erased
    (the worst case: every free byte can change) and whose code is not. One data byte or 0xFF
    changes nothing."""
    if len(data) > 256:
        data = data[-256:]
    page = address & ~0xFF
    offset = address & 0xFF
    if page not in (0x023700, 0x029300):  # all of a page lies in one region: judge it once
        if all(b == 0xFF for b in data):
            return NONE
        touched = [page | offset]
    else:
        touched = [(page | (offset + i) & 0xFF) for i, b in enumerate(data) if b != 0xFF]
    # the dump has a zero run here, on which a program changes nothing (the module landing zone)
    touched = [at for at in touched if not ZERO_RUN[0] <= at < ZERO_RUN[1]]
    if not touched:
        return NONE
    labels = set()
    for at in touched:
        if at < FIRMWARE_CODE_END or PAD_END <= at < layout.FREE_AREA:
            labels.add(FIRMWARE)
        elif at < PAD_END:
            labels.add(PADDING)
        elif at >> 8 == intended >> 8:
            labels.add(SAME_PAGE)
        elif at >> 16 == intended >> 16:
            labels.add(SAME_BLOCK)
        else:
            labels.add(CROSS)
    for worst in (FIRMWARE, CROSS, PADDING, SAME_BLOCK, SAME_PAGE):
        if worst in labels:
            return worst
    return NONE


def erase_label(address: int, size: int, intended: int) -> str:
    start = address - address % size
    if start < layout.FREE_AREA:
        return ERASE_FW
    if start >> 12 == intended >> 12 and size == 0x1000:
        return SAME_ERASE
    return ERASE_FREE


def effects(command: bytes, wel: bool, intended: int, unlisted: set | None = None,
            lax: bool = False) -> str:
    """The label of what the chip does with `command` (the bytes after the bridge's write code).
    `lax`: a fixed-length command is executed once it has its own length, extra bytes ignored (the
    reading of the datasheet that assumption A1 excludes)."""
    if not command:
        return NONE
    opcode, n = command[0], len(command)
    known = chipcmds.COMMANDS.get(opcode)
    if known is None:
        if unlisted is not None:
            unlisted.add(opcode)
        return NONE
    if known.effect is chipcmds.Effect.QUIET:
        return NONE
    if known.effect is chipcmds.Effect.MODE:  # needs no write enable
        return CHIP_CMD if known.low <= n and (lax or n == known.high) else NONE
    if not wel:
        return NONE  # every command that changes the chip needs the write enable latch
    if known.effect is chipcmds.Effect.ERASE and opcode in ERASE_SIZES:
        if n == 4 or lax and n > 4:
            return erase_label(int.from_bytes(command[1:4], "big"), ERASE_SIZES[opcode], intended)
        return NONE
    if known.effect is chipcmds.Effect.PROGRAM:
        if opcode == 0x38:
            return NONE  # quad program: QE = 0 (A3)
        if n < 5:
            return NONE
        return program_label(int.from_bytes(command[1:4], "big"), command[4:], intended)
    # chip erase and the state-changing commands
    return CHIP_CMD if known.low <= n and (lax or n <= (known.high or n)) else NONE


def chip_command(data: bytes) -> bytes | None:
    """The bytes the chip receives from one ISP-channel write, or None if nothing is sent to it
    (A2: the first byte must be the bridge's write code)."""
    return data[1:] if data and data[0] == WRITE else None


class Script:
    """A transport that records every frame and answers the status polls."""

    def __init__(self) -> None:
        self.frames: list[bytes] = []
        self.wel = False

    def write(self, channel, data):
        if channel != ISP_CHANNEL:
            return
        self.frames.append(bytes(data))
        if data[:2] == bytes([WRITE, 0x06]):
            self.wel = True
        elif data[:2] == bytes([WRITE, 0x04]):
            self.wel = False

    def read(self, channel, length):
        return bytes([0x02 if self.wel else 0x00]) * length


def sent_by(action) -> list[bytes]:
    script = Script()
    flash = IspFlash(script, sleep=lambda _s: None, halt_cores=False)
    action(flash)
    return script.frames


def sweep(frames: list[bytes], intended: int, unlisted: set | None = None,
          only=lambda f: True, wel: bool = False, lax: bool = False) -> Counter:
    """Every single lost or repeated byte in every frame of one operation. The write enable state
    follows the frames in front of the damaged one, which are intact."""
    outcomes: Counter = Counter()
    for original in frames:
        if only(original):
            for index in range(len(original)):
                for kind in (0, 2):
                    damaged = original[:index] + original[index : index + 1] * kind + original[index + 1 :]
                    command = chip_command(damaged)
                    outcomes[NONE if command is None else effects(command, wel, intended, unlisted, lax)] += 1
        if original[:2] == bytes([WRITE, 0x06]):
            wel = True
        elif original[:2] in (bytes([WRITE, 0x04]), bytes([WRITE, 0x02]), bytes([WRITE, 0x20])):
            wel = False
    return outcomes


FULL_PAGE = bytes(range(1, 256)) + b"\x01"  # no 0xFF: every byte of a full frame is data
PAGE_DATA = bytes([0x55]) + b"\xff" * 255  # one data byte to program: one frame in either mode


def program_frames(address: int, data: bytes = PAGE_DATA) -> list[bytes]:
    return sent_by(lambda flash: flash.program_page(address, data))


def program_of(frames: list[bytes]) -> list[bytes]:
    return [f for f in frames if f[:2] == bytes([WRITE, 0x02])]


# -- the sweeps ----------------------------------------------------------------------------------

LAYOUT = {
    "probe 0xa03000": 0xA03000, "slot A": 0xA10000, "slot B": 0xA20000, "HDR A": 0xA30000,
    "HDR B": 0xA40000, "dimming": 0xA50000, "overdrive": 0xA80000, "library first": 0xB00000,
    "library last": 0xCF0000, "spare": 0xD00000, "log area": 0xF00000, "scratch": 0xFF0000,
    "module 0x374000": layout.MODULE_AREA,
}
A0S = (0x00, 0x01, 0x7F, 0x80, 0xFF)


def block_addresses(block: int) -> list[int]:
    return [block | a1 << 8 | a0 for a1 in range(256) for a0 in A0S]


@pytest.mark.parametrize("name", list(LAYOUT))
def test_no_single_fault_in_a_program_of_any_layout_block_reaches_beyond_its_block(name):
    """Every page of the 64 KB block holding the address, five byte offsets each."""
    block = LAYOUT[name] & ~0xFFFF
    unlisted: set[int] = set()
    seen: Counter = Counter()
    addresses = block_addresses(block)
    if block == layout.MODULE_AREA & ~0xFFFF:  # only its own sector is one byte per command
        addresses = [a for a in addresses if layout.sector_of(a) == layout.MODULE_AREA]
    for address in addresses:
        # A full page's worth of data, as the flasher sends it (not FF, so that every byte counts).
        # In one-byte mode that is one frame per byte: the first two and the last stand for them.
        sent = program_of(program_frames(address, FULL_PAGE[: 256 - address % 256]))
        seen += sweep(sent[:2] + sent[-1:], address, unlisted, wel=True)
    assert set(seen) <= SAFE, seen
    assert not unlisted & {0x38}, "the quad program is only safe because QE is 0 (A3)"


def test_every_address_from_the_free_area_up_is_either_refused_or_safe():
    """All 3,328 pages' worth of top address bytes, all middle bytes, five low bytes."""
    refused: Counter = Counter()
    danger: dict[str, Counter] = defaultdict(Counter)
    for a2 in range(layout.FREE_AREA >> 16, 256):
        for a1 in range(256):
            for a0 in (0x00, 0xFF):
                address = a2 << 16 | a1 << 8 | a0
                try:
                    sent = program_frames(address, bytes([0x55]))
                except FlashError:
                    refused[a2] += 1
                    continue
                for label, count in sweep(program_of(sent), address, wel=True).items():
                    if label not in SAFE:
                        danger[label][a2] += count
    # Above SAFE_FROM nothing dangerous at all: not firmware, not another block, no chip command.
    bad = {label: sorted(hex(a2) for a2 in counter if a2 << 16 >= layout.SAFE_FROM)
           for label, counter in danger.items()}
    assert not any(bad.values()), bad
    # The refused ranges: below SAFE_FROM (except the second slot area and the module sector,
    # which are written, documented as not covered), and the three opcode blocks above it.
    assert set(layout.OPCODE_BLOCKS) <= set(refused)
    assert not {a2 for a2 in refused if a2 >= layout.SAFE_FROM >> 16} - set(layout.OPCODE_BLOCKS)


def test_the_free_area_below_the_single_byte_rule_is_only_partly_covered():
    """0x2d0000-0x3fffff, written with the default program_page (a full page of data), by landing page.

    Since R38 (layout.landing_hazard) a page whose lost-a2 landing page (a1 00 00) lies in a refused
    sector goes one byte per command: here a1 = 0x00 and 0x01 (boot code). That closes the cross-block
    landing (no OTHER BLOCK), but a repeated 02 still programs 0x02a2a1, which for a2 < 0x94 is
    firmware code: FIRMWARE remains. Every other a1 (0x02-0xff here, including firmware pages 0x03-0x2c
    that no policy range refuses) is still one full-page frame (261 bytes): firmware and other blocks
    are both reached. Stated, not hidden."""
    guarded: Counter = Counter()
    unguarded: Counter = Counter()
    for a2 in range(layout.FREE_AREA >> 16, 0x40):
        if a2 << 16 == layout.MODULE_AREA & ~0xFFFF:
            continue
        for a1 in MIDDLE:
            address = a2 << 16 | a1 << 8
            program = program_of(program_frames(address, FULL_PAGE))
            if layout.landing_hazard(address):
                assert {len(f) for f in program} == {6}  # one data byte per command
                guarded += sweep(program, address, wel=True)
            else:
                assert [len(f) for f in program] == [261]  # one full-page frame
                unguarded += sweep(program, address, wel=True)
    assert guarded[FIRMWARE] > 0 and guarded[CROSS] == 0
    assert unguarded[FIRMWARE] > 0 and unguarded[CROSS] > 0


# -- the proposed and the previous rule, for the record -------------------------------------------


def rule_frames(address: int, single) -> list[bytes]:
    data = FULL_PAGE
    if single(address):
        return [bytes([WRITE, 0x02]) + address.to_bytes(3, "big") + bytes([0x55])]
    return [bytes([WRITE, 0x02]) + address.to_bytes(3, "big") + data]


def previous_rule(address: int) -> bool:
    return layout.sector_of(address) == layout.MODULE_AREA or (
        address >= 0xF00000 and address >> 8 & 0xFF < 0x2E)


def documented_rule(address: int) -> bool:
    """free_space_architecture.md section 4 as it stood: one byte where a1 < 0x2e, from 0x940000."""
    return layout.sector_of(address) == layout.MODULE_AREA or (
        address >= 0x940000 and address >> 8 & 0xFF < 0x2E)


# Middle bytes that matter for a full page: around the limits 0x2d/0x2e/0x30, the module, the rest
MIDDLE = (0x00, 0x01, 0x2C, 0x2D, 0x2E, 0x2F, 0x30, 0x37, 0x40, 0x80, 0xA1, 0xD8, 0xFF)


def hazards(single) -> dict[str, set[int]]:
    found: dict[str, set[int]] = defaultdict(set)
    for a2 in range(0x94, 256):
        for a1 in MIDDLE:
            address = a2 << 16 | a1 << 8
            for label, count in sweep(rule_frames(address, single), address, wel=True).items():
                if label not in SAFE and count:
                    found[label].add(a2)
    return found


def test_the_previous_rule_lets_full_pages_reach_firmware_from_every_slot():
    found = hazards(previous_rule)
    assert {0xA1, 0xA2, 0xA3, 0xA4, 0xA0} <= found[FIRMWARE]  # a lost a2: a1 a0 d0 below 0x2d0000


def test_the_documented_extension_would_have_made_0xd8_an_erase_of_firmware():
    """With one byte per command at a1 < 0x2e, a lost 02 at 0xD8xxxx is `D8 a1 a0 d`: a 64 KB erase."""
    found = hazards(documented_rule)
    assert 0xD8 in found[ERASE_FW]
    assert 0xD8 not in found[FIRMWARE]


def test_the_fixed_rule_leaves_nothing_but_padding_and_the_own_block():
    found = hazards(lambda a: True)  # the rule as built: one byte everywhere from 0x940000
    assert not {a2 for a2s in found.values() for a2 in a2s if a2 not in layout.OPCODE_BLOCKS}
    # 0xD8 is the one block where it would not hold, so the writer refuses it (checked below)
    assert found[ERASE_FW] == {0xD8} and not found[FIRMWARE] and not found[CROSS]


# -- every other frame fwtool sends -------------------------------------------------------------


def test_the_erase_frame_survives_every_single_fault_at_every_slot_address():
    outcomes: Counter = Counter()
    for a2 in range(layout.FREE_AREA >> 16, 256):
        for a1 in range(0, 256, 5):
            address = a2 << 16 | a1 << 8
            try:
                sent = sent_by(lambda flash: flash.erase_sector(address))
            except FlashError:
                continue
            outcomes += sweep(sent, address, only=lambda f: f[:2] == bytes([WRITE, 0x20]))
    # An erase with another length does nothing. A repeated or lost opcode shifts it.
    assert set(outcomes) <= SAFE | {ERASE_FREE}, outcomes
    assert not outcomes[ERASE_FW] and not outcomes[CHIP_CMD]


def test_the_erase_frame_is_only_safe_because_the_chip_counts_its_length():
    """If an erase ignored a byte after its address, a repeated 20 would erase 0x20a2a1: the one
    thing no frame prevents. Stated here so that it is not forgotten (assumption A1)."""
    frame_ = bytes([WRITE, 0x20, 0xA1, 0x00, 0x00])
    repeated = frame_[:1] + frame_[1:2] * 2 + frame_[2:]
    command = chip_command(repeated)
    assert command[:4] == bytes([0x20, 0x20, 0xA1, 0x00]) and len(command) == 5
    assert int.from_bytes(command[1:4], "big") == 0x20A100  # what an ignoring chip would erase


def test_every_other_frame_kind_is_harmless_under_one_fault():
    """Status, id, read, link-check read (page contents as filler), write enable and disable,
    recover and the end-of-command frame. Judged at their own place in a write sequence."""
    def reads(flash):
        flash.enter()
        flash.recover()
        flash.identify()
        flash.status()
        flash.read(0xD80000, 16)
        flash.read(0x020000, 16)
        flash.read_after(bytes(range(256)), 32)
        flash.read_after(b"\x02\x20\xd8\x52\x60\xc7" * 40, 32)
        flash.reset()

    operations = [
        (reads, 0),
        (lambda flash: flash.erase_sector(0xA10000), 0xA10000),
        (lambda flash: flash.program_page(0xA10000, bytes([0x55, 0xFF, 0xAA])), 0xA10000),
        (lambda flash: flash.program_page(layout.MODULE_AREA, bytes([0x55])), layout.MODULE_AREA),
    ]
    unlisted: set[int] = set()
    kinds: set[bytes] = set()
    for action, intended in operations:
        frames = sent_by(action)
        kinds |= {f[:2] for f in frames if f[0] == WRITE and len(f) > 1}
        outcomes = sweep(frames, intended, unlisted)
        assert set(outcomes) <= SAFE | {ERASE_FREE}, outcomes
    assert kinds >= {bytes([WRITE, op]) for op in (0x06, 0x04, 0x05, 0x9F, 0x03, 0x02, 0x20)}
    # Opcodes the datasheet does not list: the bridge's write code repeated, and the top address
    # byte when the 02 is lost. Datasheet note 1 says such a code may enter a hidden mode (U).
    assert unlisted <= {0x10, 0x37, 0xA1}, unlisted


def test_a_program_whose_end_of_command_is_lost_stays_in_its_page():
    """The next frame joins it. In the model the extra bytes are more data: the same page."""
    sent = program_frames(0xA10040, bytes([0x55]))
    chip_bytes = chip_command(program_of(sent)[0]) + b"\x05"  # + the next frame's status opcode
    assert program_label(int.from_bytes(chip_bytes[1:4], "big"), chip_bytes[4:], 0xA10040) == SAME_PAGE


def test_the_refused_blocks_are_refused_by_every_way_in():
    for address in (0xA60000, 0xA70000, 0xD80000, 0xD8F000, 0xD70000, 0xC70000, 0xB90000):
        flash = IspFlash(Script(), sleep=lambda _s: None, halt_cores=False)
        with pytest.raises(FlashError):
            flash.program_page(address, b"\x55")
        with pytest.raises(FlashError):
            flash.erase_sector(address)
    for address in (0xA5F000, 0xA80000, 0xD6F000, 0xD90000, 0x940000, 0xB00000, 0xCF0000):
        assert layout.protected_reason(address) is None
    plan_start = bytearray(layout.FLASH_SIZE)
    wanted = bytearray(plan_start)
    wanted[0xD80000] = 1
    with pytest.raises(flasher.Refused, match="0xd80000"):
        flasher.Flasher._plan(bytes(plan_start), bytes(wanted), True, ())


@pytest.mark.parametrize("address", [0x400000, 0x7FF000, 0x93F000])
def test_a_target_may_not_put_data_between_the_second_slot_and_the_single_byte_area(
        tmp_path, address):
    wanted = bytearray(START)
    wanted[address] = 1
    bridge = FakeBridge(START)
    with pytest.raises(flasher.Refused, match="no data is written"):
        engine(bridge).apply(bytes(wanted), START, tmp_path / "s")
    assert not bridge.operations and not bridge.resets


# -- the whole flasher, one fault at a time -------------------------------------------------------


def real_like(image: bytes) -> bytes:
    """Code up to 0x2938b, erased padding to 0x30000, as in the dump, so that a stray program
    there is a visible change."""
    out = bytearray(image)
    out[0x20000:FIRMWARE_CODE_END] = b"\xa5" * (FIRMWARE_CODE_END - 0x20000)
    out[FIRMWARE_CODE_END:PAD_END] = b"\xff" * (PAD_END - FIRMWARE_CODE_END)
    from fwtool.checksums import crc32_boot

    out[layout.TRAILER_CRC_AT : layout.TRAILER_CRC_AT + 4] = crc32_boot(
        bytes(out[: layout.TRAILER_CRC_AT])).to_bytes(4, "big")
    return bytes(out)


BASE2 = real_like(START)
rng = random.Random(7)
TARGET_SECTORS = {"slot A": 0xA10000, "slot B": 0xA21000, "HDR B": 0xA43000, "probe": 0xA03000,
                  "library": 0xB05000}


def target_for(sector: int) -> bytes:
    out = bytearray(BASE2)
    out[sector : sector + layout.SECTOR] = bytes(rng.randrange(1, 255) for _ in range(layout.SECTOR))
    return bytes(out)


def stray(before: bytes, after: bytes, sector: int) -> dict[str, list[int]]:
    """Bytes that differ, outside the sector written and sorted into where they are."""
    found: dict[str, list[int]] = defaultdict(list)
    for start in range(0, layout.FLASH_SIZE, layout.SECTOR):
        if start == sector or before[start : start + layout.SECTOR] == after[start : start + layout.SECTOR]:
            continue
        if start < FIRMWARE_CODE_END - FIRMWARE_CODE_END % layout.SECTOR + layout.SECTOR - layout.SECTOR \
                and start + layout.SECTOR <= FIRMWARE_CODE_END:
            found[FIRMWARE].append(start)
        elif start < PAD_END and start >= FIRMWARE_CODE_END - FIRMWARE_CODE_END % layout.SECTOR:
            changed = [at for at in range(start, start + layout.SECTOR)
                       if before[at] != after[at]]
            found[FIRMWARE if min(changed) < FIRMWARE_CODE_END else PADDING].append(start)
        elif start < layout.FREE_AREA:
            found[FIRMWARE].append(start)
        elif start >> 16 == sector >> 16:
            found[SAME_BLOCK].append(start)
        else:
            found[CROSS].append(start)
    return found


def run(target_name: str, matches, change, which: int):
    sector = TARGET_SECTORS[target_name]
    target = target_for(sector)
    bridge = faulty(BASE2, matches, change, which)
    engine = flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None, halt_cores=False),
                             flasher.Config(link_frames=3))
    import tempfile

    with tempfile.TemporaryDirectory() as work:
        try:
            engine.apply(target, BASE2, Path(work) / "s")
            ended = "finished"
        except (flasher.WriteFailed, flasher.Refused, FlashError) as e:
            ended = type(e).__name__
    return stray(BASE2, bytes(bridge.memory), sector), ended, bridge, target


@pytest.mark.parametrize("which", [1, 2, 4096])
@pytest.mark.parametrize("index", range(6))
@pytest.mark.parametrize("kind", ["lost", "repeated"])
@pytest.mark.parametrize("name", ["slot A", "HDR B", "probe"])
def test_a_lost_or_repeated_byte_in_a_slot_write_never_reaches_firmware_or_another_slot(
        name, kind, index, which):
    found, _, bridge, _ = run(name, frame(0x02), lambda d: mangle(d, index, kind), which)
    assert not found.get(FIRMWARE) and not found.get(CROSS), dict(found)
    assert bridge.hazards == []


@pytest.mark.parametrize("index", range(5))
@pytest.mark.parametrize("kind", ["lost", "repeated"])
@pytest.mark.parametrize("name", ["slot B", "library"])
def test_a_lost_or_repeated_byte_in_a_slot_erase_does_no_harm(name, kind, index):
    found, ended, bridge, target = run(name, frame(0x20), lambda d: mangle(d, index, kind), 1)
    assert not found
    assert ended == "finished" and bytes(bridge.memory) == target
    assert bridge.hazards == []


@pytest.mark.parametrize("kind", ["lost", "repeated"])
def test_a_repeated_opcode_leaves_padding_damage_that_the_flasher_forgives(kind):
    """Not preventable by any frame: a repeated 02 programs two bytes at 0x02a2a1 (here 0x02a100).
    It is erased padding below the write floor: the run finishes, the damage stays and is reported."""
    found, ended, bridge, target = run("slot A", frame(0x02), lambda d: mangle(d, 1, kind), 1)
    assert bridge.hazards == []
    if kind == "repeated":
        assert found.get(PADDING) and not found.get(FIRMWARE) and not found.get(CROSS)
        assert ended == "finished"
        assert bytes(bridge.memory)[0xA10000 : 0xA11000] == target[0xA10000 : 0xA11000]
        assert bytes(bridge.memory)[0x2A100:0x2A200] != b"\xff" * 256
    else:
        assert not found and ended == "finished"
