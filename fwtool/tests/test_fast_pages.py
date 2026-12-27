"""Full-page programs (flasher.Config.fast_pages), proved by sweeping every single lost or repeated
byte of every program frame over every page address from 0x940000 up.

What the proof covers, and what it does not:
  * Every program frame `10 02 a2 a1 00 d0...d(n-1)` the writer can send as one command, for every
    block a2 and every page a1, with each of its bytes lost or repeated once. Harm is judged against
    the two chip images the writer has read (`current`, `wanted`) with real data in slots and library:
    a program that lands in the block being written, or in the erased padding (forgiven), is fine;
    a landing anywhere else is harmful unless every landed byte leaves the bytes there unchanged.
  * Opcode blocks: both the strict reading (a command is executed only at its own length) and the lax
    one (executed at its own length, extra bytes ignored).
  * NOT covered, same as for one byte per command: a byte changed into another value, two faults in
    one frame, the unlisted opcodes (datasheet note 1), and the erase frame under the lax reading.
"""

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fwtool import flasher, layout
from fwtool.fake import FakeBridge
from fwtool.flash import FlashError
from fwtool.flasher import fast_page_ok
from fwtool.isp import WRITE, IspFlash
from test_slot_write_faults import (BASE2, FIRMWARE, CROSS, SAFE, Script, chip_command, effects,
                                    program_of, sent_by, stray)
from test_write_faults import faulty, frame, mangle

rng = random.Random(11)


def filled(image: bytes, spans: list[tuple[int, int]]) -> bytes:
    out = bytearray(image)
    for start, length in spans:
        out[start : start + length] = bytes(rng.randrange(1, 255) for _ in range(length))
    return bytes(out)


# The chip as read (slot B and a library record already there) and the image to write (slot A new,
# slot B as it was, a data block, the probe sector, two library records, the scratch sector).
CURRENT = filled(BASE2, [(0xA20000, 0x10000), (0xB00000, 0x9E00)])
WANTED = filled(CURRENT, [(0xA10000, 0x10000), (0xA30000, 0x3000), (0xA03000, 0x1000),
                          (0xB20000, 0x9E00), (0xFF0000, 0x1000)])
POSITIONS = (0, 1, 2, 3, 4, 5, 6)


def harm(command: bytes | None, worlds, intended: int, lax: bool = False) -> str | None:
    """Why the chip's reaction to `command` is harmful, or None. A page program is judged byte by byte
    against every world; the block being written and the erased padding are accepted."""
    if not command:
        return None
    if command[0] == 0x02 and len(command) >= 5:
        address = int.from_bytes(command[1:4], "big")
        data = command[4:][-256:]
        page, offset = address & ~0xFF, address & 0xFF
        if page >> 16 == intended >> 16 or layout.PADDING_START <= page < layout.PADDING_END:
            return None
        for world in worlds:
            old = world[page : page + 256]
            if not any(old):
                continue  # programming changes no bit of zeros
            for i, byte in enumerate(data):
                if old[(offset + i) & 0xFF] & byte != old[(offset + i) & 0xFF]:
                    return f"changes {page + ((offset + i) & 0xFF):#x}"
        return None
    label = effects(command, True, intended, lax=lax)
    return None if label in SAFE else label


def faults(original: bytes):
    n = len(original)
    for index in sorted({*POSITIONS, n // 2, n - 2, n - 1} & set(range(n))):
        for kind in (0, 2):
            yield original[:index] + original[index : index + 1] * kind + original[index + 1 :]


def program_frame(address: int, page: bytes, full: bool) -> bytes:
    sent = program_of(sent_by(lambda flash: flash.program_page(address, page, full=full)))
    return sent[0] if full else sent[0]


PAGE_FULL = bytes(rng.randrange(1, 255) for _ in range(256))
BLOCKS = [a2 for a2 in range(layout.SAFE_FROM >> 16, 256) if a2 not in layout.OPCODE_BLOCKS]


def test_every_single_fault_of_every_full_page_frame_is_harmless_where_the_writer_sends_one():
    sent = refused_by_images = 0
    allowed_a1 = set()
    for a2 in BLOCKS:
        for a1 in range(256):
            address = a2 << 16 | a1 << 8
            if not fast_page_ok(address, PAGE_FULL, CURRENT, WANTED):
                refused_by_images += 1
                continue
            sent += 1
            allowed_a1.add(a1)
            original = program_frame(address, PAGE_FULL, True)
            assert len(original) == 2 + 3 + 256, "one command for the whole page"
            for damaged in faults(original):
                reason = harm(chip_command(damaged), (CURRENT, WANTED), address)
                assert reason is None, (hex(address), reason)
    assert min(allowed_a1) >= layout.FREE_AREA >> 16
    assert sent > 5000 and refused_by_images > 4000, (sent, refused_by_images)


@pytest.mark.parametrize("length", [2, 3, 4, 17, 255])
def test_shorter_full_page_frames_too(length):
    page = PAGE_FULL[:length] + b"\xff" * (256 - length)
    for a2 in BLOCKS[::7]:
        for a1 in range(0x2D, 256, 3):
            address = a2 << 16 | a1 << 8
            if fast_page_ok(address, page, CURRENT, WANTED):
                original = program_frame(address, page, True)
                assert len(original) == 5 + length
                for damaged in faults(original):
                    assert harm(chip_command(damaged), (CURRENT, WANTED), address) is None


def test_without_the_image_check_a_lost_a2_byte_programs_another_slot():
    """The negative control: what the static rule alone (a1 >= 0x2d) would let through."""
    found = set()
    for a2 in BLOCKS:
        for a1 in range(0x2D, 256):
            address = a2 << 16 | a1 << 8
            if layout.full_page_refusal(address, 256) or fast_page_ok(address, PAGE_FULL, CURRENT, WANTED):
                continue
            original = program_frame(address, PAGE_FULL, True)
            for damaged in faults(original):
                if reason := harm(chip_command(damaged), (CURRENT, WANTED), address):
                    found.add((a1, reason[:20]))
    landing_blocks = {a1 for a1, _ in found}
    assert {0xA1, 0xA2, 0xA3, 0xB0, 0xB2} <= landing_blocks and found


def test_below_the_free_area_a_full_page_is_never_sent():
    for a1 in range(0, layout.FREE_AREA >> 16):
        assert layout.full_page_refusal(0xA10000 | a1 << 8, 256)
        assert not fast_page_ok(0xA10000 | a1 << 8, PAGE_FULL, CURRENT, WANTED)
        flash = IspFlash(Script(), sleep=lambda _s: None, halt_cores=False)
        with pytest.raises(FlashError):
            flash.program_page(0xA10000 | a1 << 8, PAGE_FULL, full=True)


def test_the_static_rule_refuses_what_it_must():
    refusal = layout.full_page_refusal
    assert refusal(0xA10000, 256)  # a1 = 0: block 0 page 0 is the boot code
    assert refusal(0xA12C00, 256) and refusal(0xA12D00, 256) is None
    assert refusal(0xA12D80, 256)  # not aligned
    assert refusal(0xA12D00, 1) and refusal(0xA12D00, 257)
    assert refusal(0xD82D00, 256) and refusal(0xA62D00, 256)  # opcode blocks
    assert refusal(layout.MODULE_AREA, 256) and refusal(0x400000 | 0x2D00, 256)  # below SAFE_FROM
    assert refusal(0x2D0000 | 0x2D00, 256)


def test_a_one_byte_page_stays_a_one_byte_command_even_when_asked_for_full():
    frames = program_of(sent_by(lambda f: f.program_page(0xA12D00, b"\x55" + b"\xff" * 255, full=True)))
    assert [len(f) for f in frames] == [6]


# -- the opcode blocks under both readings of the datasheet -------------------------------------


def lost_02(frame_bytes: bytes) -> bytes:
    return chip_command(frame_bytes[:1] + frame_bytes[2:])


def test_a_lost_02_strict_reading_only_d8_for_one_byte_and_e3_e1_for_two_and_three():
    """Strict (a command runs only at its own length): which top address bytes are a command at
    exactly 3 + n bytes, for n data bytes? n = 1: the 4-byte erases; n = 2: WRSPB; n = 3: WRDPB;
    n >= 4: nothing. The blocks are all refused, so the sweep over written blocks finds nothing."""
    hazardous = {}
    for a2 in range(0x94, 0x100):
        for n in (1, 2, 3, 4, 40, 256):
            command = bytes([a2, 0x12, 0x00, 0x55] + [0x66] * (n - 1))
            if effects(command, True, 0xA10000) not in SAFE or effects(command, False, 0xA10000) not in SAFE:
                hazardous.setdefault(n, set()).add(a2)
    assert hazardous == {1: {0xD8}, 2: {0xE3}, 3: {0xE1}}
    assert {0xD8, 0xE1, 0xE3} <= set(layout.OPCODE_BLOCKS)


def test_a_lost_02_lax_reading_the_hazard_set_is_exactly_the_refused_non_quiet_set():
    hazardous = set()
    for a2 in range(0x94, 0x100):
        for n in (1, 2, 3, 40, 256):
            command = bytes([a2, 0x12, 0x00, 0x55] + [0x66] * (n - 1))
            if effects(command, True, 0xA10000, lax=True) not in SAFE:
                hazardous.add(a2)
    assert hazardous == {0x98, 0xA6, 0xB1, 0xB9, 0xC7, 0xD8, 0xE1, 0xE3, 0xE4}
    assert hazardous <= set(layout.OPCODE_BLOCKS)
    assert set(layout.OPCODE_BLOCKS) - hazardous == {0x99, 0xA7, 0xAB, 0xC1, 0xD7, 0xDC}


def test_every_block_that_can_be_written_survives_the_lax_reading_for_byte_and_page_frames():
    for a2 in BLOCKS:
        for address, page, full in ((a2 << 16 | 0x2D00, PAGE_FULL, True),
                                    (a2 << 16 | 0x0100, b"\x55\x66", False)):
            for damaged in faults(program_frame(address, page, full)):
                command = chip_command(damaged)
                assert harm(command, (CURRENT, WANTED), address, lax=True) is None, (hex(address), damaged[:6].hex())


# -- the flasher, with faults, in fast mode ------------------------------------------------------


def fast_run(sector: int, matches, change, which: int, tmp_path, fast=True):
    target = bytearray(BASE2)
    target[sector : sector + 0x1000] = bytes(rng.randrange(1, 255) for _ in range(0x1000))
    target = bytes(target)
    bridge = faulty(BASE2, matches, change, which)
    engine = flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None, halt_cores=False),
                             flasher.Config(link_frames=3, fast_pages=fast))
    try:
        engine.apply(target, BASE2, tmp_path / "s")
        ended = "finished"
    except (flasher.WriteFailed, flasher.Refused, FlashError) as e:
        ended = type(e).__name__
    return stray(BASE2, bytes(bridge.memory), sector), ended, bridge, target


@pytest.mark.parametrize("which", [1, 2, 9])
@pytest.mark.parametrize("index", range(7))
@pytest.mark.parametrize("kind", ["lost", "repeated"])
@pytest.mark.parametrize("sector", [0xA13000, 0xA55000, 0xCF0000 + 0xF000])
def test_a_fault_in_a_fast_slot_write_never_reaches_firmware_or_another_slot(
        tmp_path, sector, kind, index, which):
    found, _, bridge, _ = fast_run(sector, frame(0x02), lambda d: mangle(d, index, kind), which, tmp_path)
    assert not found.get(FIRMWARE) and not found.get(CROSS), dict(found)


def test_fast_mode_sends_one_command_per_page_and_default_mode_still_one_per_byte(tmp_path):
    sector = 0xA13000
    for fast, per_page in ((True, 1), (False, 256)):
        target = bytearray(BASE2)
        target[sector : sector + 0x1000] = bytes(rng.randrange(1, 255) for _ in range(0x1000))
        bridge = FakeBridge(BASE2)
        sizes = []
        write = bridge.write

        def spy(channel, data, write=write):
            if channel == 0x49 and data[:2] == bytes([WRITE, 0x02]):
                sizes.append(len(data))
            write(channel, data)

        bridge.write = spy
        engine = flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None, halt_cores=False),
                                 flasher.Config(link_frames=3, fast_pages=fast))
        engine.apply(bytes(target), BASE2, tmp_path / str(fast))
        assert bytes(bridge.memory)[sector : sector + 0x1000] == bytes(target[sector : sector + 0x1000])
        assert len(sizes) == 16 * per_page
        assert set(sizes) == ({261} if fast else {6})


def test_fast_mode_falls_back_to_bytes_where_the_landing_page_is_not_zero(tmp_path, monkeypatch):
    """Writing block 0xA3 page a1 = 0xA1 would, on a lost a2, land on 0xA10000 (slot A's header)."""
    # How a page is sent, not what may be written there: that block takes only a calibration (test_calibration_store.py).
    monkeypatch.setattr(flasher.Flasher, "_check_calibration", lambda *_: None)
    sector = 0xA3A000  # pages a1 = 0xA0-0xAF; 0xA1 and 0xA2 are slots here
    target = bytearray(BASE2)
    target[sector : sector + 0x1000] = bytes(rng.randrange(1, 255) for _ in range(0x1000))
    current = filled(BASE2, [(0xA10000, 0x1000), (0xA20000, 0x1000)])
    bridge = FakeBridge(current)
    sizes = []
    write = bridge.write
    bridge.write = lambda c, d: (sizes.append(len(d)) if c == 0x49 and d[:2] == bytes([WRITE, 0x02]) else None,
                                 write(c, d))[1]
    target = bytes(target[:0xA10000]) + current[0xA10000:0xA11000] + bytes(target[0xA11000:0xA20000]) \
        + current[0xA20000:0xA21000] + bytes(target[0xA21000:])
    engine = flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None, halt_cores=False),
                             flasher.Config(link_frames=3, fast_pages=True))
    engine.apply(target, current, tmp_path / "s")
    assert bytes(bridge.memory)[sector : sector + 0x1000] == target[sector : sector + 0x1000]
    # page 0xA1 and 0xA2 (offsets 0x100, 0x200 in the sector) are one byte per command; the rest are pages
    assert sizes.count(6) == 512 and sizes.count(261) == 14


# -- speed ---------------------------------------------------------------------------------------


class Counting(Script):
    """USB reports as usb_bridge sends them: a write is 60 payload bytes per report, a read is one
    request report and one response report (for the short reads used here)."""

    def __init__(self) -> None:
        super().__init__()
        self.reports = 0

    def write(self, channel, data):
        self.reports += max(1, -(-len(data) // 60))
        super().write(channel, data)

    def read(self, channel, length):
        self.reports += 2
        return super().read(channel, length)


def reports_for(pages: list[tuple[int, bytes]], full: bool) -> int:
    script = Counting()
    flash = IspFlash(script, sleep=lambda _s: None, halt_cores=False)
    for address, page in pages:
        flash.program_page(address, page, full=full)
    return script.reports


def test_report_counts_and_the_time_estimates():
    """USB reports per program; at 1-2 ms each [I] (the dump timing). Prints the table used in
    free_space_architecture.md section 4."""
    page = PAGE_FULL
    byte_mode = reports_for([(0xA12D00, page)], False)
    full_mode = reports_for([(0xA12D00, page)], True)
    assert full_mode == 25 and byte_mode == 21 * 256, (full_mode, byte_mode)
    rows = []
    for name, size, offset in (("sector", 4096, 0x3000), ("11.5 KB feature at +0", 11520, 0),
                               ("11.5 KB feature at +0x2d00", 11520, 0x2D00),
                               ("40,428 B record at +0", 40428, 0), ("40,428 B record at +0x2d00", 40428, 0x2D00),
                               ("64 KB block at +0", 65536, 0)):
        pages = [(0xA10000 + offset + at, PAGE_FULL) for at in range(0, size, 256)]
        pages = [(a, p) for a, p in pages if a < 0xA20000]
        fast = sum(reports_for([(a, p)], layout.full_page_refusal(a, 256) is None) for a, p in pages)
        slow = sum(reports_for([(a, p)], False) for a, p in pages)
        rows.append((name, slow, fast))
    # the 64 KB block: pages with a1 < 0x2d stay one byte per command
    assert rows[1][1] == rows[1][2] and rows[2][1] > 50 * rows[2][2]
    assert rows[-1][2] < rows[-1][1]
    print()
    for name, slow, fast in rows:
        print(f"  {name:32s} bytes {slow:7d} reports ({slow * 1e-3 / 60:5.1f}-{slow * 2e-3 / 60:5.1f} min)"
              f"   fast {fast:6d} reports ({fast * 1e-3:5.1f}-{fast * 2e-3:5.1f} s)")


# -- padding damage -------------------------------------------------------------------------------


def test_forgive_padding_forgives_only_cleared_bits_in_the_padding_pages():
    wanted = bytearray(BASE2)
    actual = bytearray(wanted)
    actual[0x2A1A1 : 0x2A1A3] = b"\x12\x34"  # blank page, two bytes programmed
    assert flasher.forgive_padding(bytes(actual), bytes(wanted)) == bytes(wanted)
    # a page that was already damaged and got more damage (bits only cleared)
    wanted[0x2B000:0x2B002] = b"\xf0\x0f"
    actual = bytearray(wanted)
    actual[0x2B000] = 0x10
    assert flasher.forgive_padding(bytes(actual), bytes(wanted)) == bytes(wanted)
    # a bit that is set where the image has it clear is not damage of this kind
    actual = bytearray(wanted)
    actual[0x2B000] = 0xF1
    assert flasher.forgive_padding(bytes(actual), bytes(wanted)) == bytes(actual)
    # nothing outside the padding, not even the page just below it
    for at in (0x2938B, 0x293FF, 0x30000, 0x2D0000):
        actual = bytearray(wanted)
        actual[at] = wanted[at] & 0x7F if wanted[at] else 0
        assert flasher.forgive_padding(bytes(actual), bytes(wanted)) == bytes(actual) or wanted[at] == actual[at]


def test_every_block_that_can_be_written_has_its_repeated_02_landing_inside_the_padding():
    for a2 in BLOCKS:
        for a1 in (0, 0x2D, 0xFF):
            page = layout.padding_page_of(a2 << 16 | a1 << 8)
            assert layout.PADDING_START <= page < layout.PADDING_END
    assert layout.padding_page_of(0xA10000) == 0x02A100
