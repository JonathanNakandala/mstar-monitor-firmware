"""One lost or repeated byte on the way to the chip, during a flash write."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import realdump
from fwtool.dell_dump import read_image
from fwtool import chipcmds, flasher, layout, module, slots
from fwtool.flash import FlashError
from fwtool.checksums import crc32_boot
from fwtool.fake import FakeBridge
from fwtool.isp import END, ISP_CHANNEL, RDSR_WHILE_ENABLED, WRITE, IspFlash
from test_fwtool import BASE, RESOURCE  # noqa: E402

PAD = layout.SPILL  # where a repeated opcode byte puts a program of the scratch sector
ERASE, PROGRAM = 0x20, 0x02
KINDS = ["lost", "repeated"]


def blank_pad(image: bytes) -> bytes:
    """As in the real dump, where 0x029400-0x02ffff is erased padding."""
    out = bytearray(image)
    out[PAD : layout.SPILL_END] = b"\xff" * (layout.SPILL_END - PAD)
    out[layout.TRAILER_CRC_AT : layout.TRAILER_CRC_AT + 4] = crc32_boot(
        bytes(out[: layout.TRAILER_CRC_AT])).to_bytes(4, "big")
    return bytes(out)


START = blank_pad(BASE)
MODULE = module.install(START, module.pack(bytes(range(1, 101)), 0x1234))


def mangle(data: bytes, index: int, kind: str) -> bytes:
    return data[:index] + data[index : index + 1] * (0 if kind == "lost" else 2) + data[index + 1 :]


def faulty(image: bytes, matches, change, which: int = 1) -> FakeBridge:
    """A bridge that changes the `which`-th ISP frame for which `matches` is true."""
    bridge = FakeBridge(image)
    write, seen = bridge.write, [0]

    def bad_write(channel, data):
        if channel == ISP_CHANNEL and matches(data):
            seen[0] += 1
            if seen[0] == which:
                data = change(data)
        write(channel, data)

    bridge.write = bad_write
    return bridge


def frame(opcode: int):
    return lambda data: data[:2] == bytes([WRITE, opcode])


def engine(bridge: FakeBridge, link_frames: int = 3) -> flasher.Flasher:
    return flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None, halt_cores=False),
                           flasher.Config(link_frames=link_frames))


def damage(before: bytes, after: bytes) -> list[int]:
    """Sectors changed outside the free area and the blank padding."""
    return [s for s in range(0, layout.FREE_AREA, layout.SECTOR)
            if not layout.SPILL <= s < layout.SPILL_END and before[s : s + layout.SECTOR] != after[s : s + layout.SECTOR]]


def finish(bridge, target, tmp_path, base=START):
    """Apply; a fault may stop the run, but then resume must finish it."""
    try:
        engine(bridge).apply(target, base, tmp_path / "s")
    except flasher.WriteFailed:
        engine(bridge).resume(tmp_path / "s")


@pytest.mark.parametrize("index", range(6))
@pytest.mark.parametrize("kind", KINDS)
def test_a_lost_or_repeated_byte_in_an_erase_erases_nothing_else(tmp_path, index, kind):
    bridge = faulty(START, frame(ERASE), lambda d: mangle(d, index, kind))
    engine(bridge).apply(MODULE, START, tmp_path / "s")
    assert set(bridge.erased) == {layout.MODULE_AREA}
    assert bytes(bridge.memory) == MODULE
    assert bridge.hazards == []


@pytest.mark.parametrize("opcode", [ERASE, PROGRAM, 0x06])
def test_a_lost_end_of_command_stays_local(tmp_path, opcode):
    """The END after a command is lost, so the next command's bytes join it."""
    last = [b""]

    def is_end_after(data):
        hit = data == bytes([END]) and last[0][:2] == bytes([WRITE, opcode])
        last[0] = data
        return hit

    bridge = faulty(START, is_end_after, lambda d: b"\x00")  # an unknown ISP command: ignored
    finish(bridge, MODULE, tmp_path)
    assert not damage(START, bytes(bridge.memory))
    assert bytes(bridge.memory)[layout.FREE_AREA :] == MODULE[layout.FREE_AREA :]
    assert bridge.hazards == []


SCRATCH = bytearray(START)
SCRATCH[0xFF0000 : 0xFF1000] = bytes(range(256)) * 16
SCRATCH = bytes(SCRATCH)


# The first frame is one data byte: 10 02 ff 00 00 00. A later one has other address bytes.
@pytest.mark.parametrize("which", [1, 2, 60])
@pytest.mark.parametrize("index", range(6))
@pytest.mark.parametrize("kind", KINDS)
def test_the_scratch_write_survives_any_lost_or_repeated_byte(tmp_path, which, index, kind):
    """The first USB write. Its data starts with 0x00, which a full page frame could not survive."""
    bridge = faulty(START, frame(PROGRAM), lambda d: mangle(d, index, kind), which)
    finish(bridge, SCRATCH, tmp_path)
    assert not damage(START, bytes(bridge.memory))
    assert bytes(bridge.memory)[layout.FREE_AREA :] == SCRATCH[layout.FREE_AREA :]
    assert bridge.hazards == []


def test_everything_from_the_single_byte_limit_up_is_programmed_one_byte_per_command():
    sent = []

    class Recorder(FakeBridge):
        def write(self, channel, data):
            sent.append(bytes(data))
            super().write(channel, data)

    flash = IspFlash(Recorder(START), sleep=lambda _s: None)
    flash.enter()
    flash.program_page(0xFF0000, b"\x01\xff\x02")
    assert [d for d in sent if d[:2] == bytes([WRITE, PROGRAM])] == [
        bytes([WRITE, 2, 0xFF, 0, 0, 1]), bytes([WRITE, 2, 0xFF, 0, 2, 2])]
    # Every page, including those with a middle address byte of 0x2e or more, and the first free
    # block above the limit. Full pages remain only below it (the second slot area, patches).
    for address in (0xFF0000 + 0x2E * 256, 0xFF0000 + 0xFF * 256, layout.SAFE_FROM, 0xA10000 + 0x30 * 256):
        sent.clear()
        flash.program_page(address, bytes(range(1, 256)) + b"\x01")
        assert {len(d) for d in sent if d[:2] == bytes([WRITE, PROGRAM])} == {6}
    for address in (layout.MODULE_AREA - layout.SECTOR, layout.MODULE_AREA + layout.SECTOR,
                    layout.FREE_AREA + 0x2D00):  # landing page 0x2d0000: free flash, so a full page
        sent.clear()
        flash.program_page(address, bytes(256))
        assert [len(d) for d in sent if d[:2] == bytes([WRITE, PROGRAM])] == [261]
    sent.clear()  # the landing page of 0x2d0000 is 0x000000 (firmware): one byte per command
    flash.program_page(layout.FREE_AREA, bytes(256))
    assert {len(d) for d in sent if d[:2] == bytes([WRITE, PROGRAM])} == {6}


def test_a_spill_into_the_padding_does_not_block_the_next_write(tmp_path):
    bridge = faulty(START, frame(PROGRAM), lambda d: mangle(d, 1, "repeated"))
    engine(bridge).apply(SCRATCH, START, tmp_path / "first")
    assert bridge.memory[0x02FF00] != 0xFF  # where 0xff0000 spills to
    assert engine(bridge).apply(START, SCRATCH, tmp_path / "second") > 0


# -- the module sector: one data byte per frame ------------------------------------------------


def pm_code(image: bytes) -> bytes:
    """Stands for the standby CPU code around the landing zone, with the dump's zero run."""
    out = bytearray(image)
    out[0x20000:0x29000] = b"\xa5" * 0x9000
    out[0x2373C:0x23754] = bytes(0x18)
    return blank_pad(bytes(out))


ARMED_BASE = pm_code(START)
BODY = bytes(range(256)) * 15  # most of the sector
ARMED = module.install(ARMED_BASE, module.pack(BODY, 0x1234))


def test_every_program_of_the_module_sector_is_one_data_byte(tmp_path):
    sent = []
    bridge = FakeBridge(ARMED_BASE)
    write = bridge.write
    bridge.write = lambda c, d: (sent.append((c, bytes(d))), write(c, d))
    engine(bridge).apply(ARMED, ARMED_BASE, tmp_path / "s")
    frames = [d for c, d in sent if c == ISP_CHANNEL and d[:2] == bytes([WRITE, PROGRAM])]
    assert len(frames) == sum(b != 0xFF for b in ARMED[layout.MODULE_AREA :][: layout.SECTOR])
    assert {len(d) for d in frames} == {6}
    assert bytes(bridge.memory) == ARMED


@pytest.mark.parametrize("which", [1, 2, 33, 300, -1])
@pytest.mark.parametrize("index", range(6))
@pytest.mark.parametrize("kind", KINDS)
def test_a_lost_or_repeated_byte_in_a_module_write_harms_nothing_else(tmp_path, which, index, kind):
    if which < 0:  # the last byte of the sector (a padding-free module)
        which = sum(b != 0xFF for b in ARMED[layout.MODULE_AREA :][: layout.SECTOR])
    bridge = faulty(ARMED_BASE, frame(PROGRAM), lambda d: mangle(d, index, kind), which)
    finish(bridge, ARMED, tmp_path, ARMED_BASE)
    assert bytes(bridge.memory) == ARMED  # not even the landing zone or the padding
    assert bridge.hazards == []


def test_a_repeated_opcode_on_every_module_frame_changes_nothing_outside(tmp_path):
    bridge = FakeBridge(ARMED_BASE)
    write = bridge.write

    def bad_write(channel, data):
        if channel == ISP_CHANNEL and data[:2] == bytes([WRITE, PROGRAM]):
            data = mangle(data, 1, "repeated")
        write(channel, data)

    bridge.write = bad_write
    with pytest.raises(flasher.WriteFailed):  # nothing ever arrives in the sector
        engine(bridge).apply(ARMED, ARMED_BASE, tmp_path / "s")
    assert not damage(ARMED_BASE, bytes(bridge.memory))
    after = bytes(bridge.memory)
    assert after[layout.FREE_AREA : layout.MODULE_AREA] == ARMED_BASE[layout.FREE_AREA : layout.MODULE_AREA]


def test_a_full_page_frame_would_damage_the_standby_code():
    """Why the rule exists: the zero run is only 24 bytes."""
    bridge = faulty(ARMED_BASE, frame(PROGRAM), lambda d: mangle(d, 1, "repeated"))
    flash = IspFlash(bridge, sleep=lambda _s: None, halt_cores=False)
    flash.enter()
    flash._program(layout.MODULE_AREA, bytes(256))
    assert damage(ARMED_BASE, bytes(bridge.memory)) == [0x23000]


def test_the_module_sector_is_not_written_if_the_landing_zone_is_not_zero(tmp_path):
    base = bytearray(ARMED_BASE)
    base[layout.MODULE_LANDING[1] - 1] = 1
    base = blank_pad(bytes(base))
    bridge = FakeBridge(base)
    with pytest.raises(flasher.Refused, match="not zero"):
        engine(bridge).apply(module.install(base, module.pack(BODY, 0x1234)), base, tmp_path / "s")
    assert not bridge.operations


DUMP = realdump.PATH


@pytest.mark.skipif(not DUMP.is_file(), reason="no flash dump")
def test_the_dump_has_zeros_where_a_repeated_byte_lands_and_in_the_module_sector():
    dump = read_image(DUMP)
    a2, a1 = layout.MODULE_AREA >> 16, layout.MODULE_AREA >> 8 & 0xFF
    for twin in (0x020000 | a2 << 8 | a1, a2 << 16 | a2 << 8 | a1):  # 02 or a2 repeated
        assert dump[twin : twin + 17] == bytes(17)
    assert layout.MODULE_LANDING == (0x020000 | a2 << 8 | a1, (0x020000 | a2 << 8 | a1) + 17)
    assert dump[layout.MODULE_AREA :][: layout.SECTOR] == bytes(layout.SECTOR)


def test_a_module_and_the_second_slot_exclude_each_other():
    slot = bytearray(START)
    slot[layout.SLOT_MAGIC_AT : layout.SLOT_MAGIC_AT + 4] = layout.SECOND_MAGIC.to_bytes(4, "little")
    for packed in (module.pack(BODY, 0x1234), None):
        with pytest.raises(module.ModuleError, match="second slot"):
            module.install(bytes(slot), packed)
    with pytest.raises(slots.SlotError, match="module"):
        slots.add_second_slot(ARMED, START)
    with pytest.raises(ValueError):
        module.pack(bytes(module.MAX_BODY + 1), 0x1234)


# -- what the protocol cannot prevent -----------------------------------------------------------


def test_a_repeated_opcode_in_a_patch_write_still_damages_the_pm_code(tmp_path):
    """No frame prevents this. It is seen at once, and the PM code is written back from the backup."""
    code = bytearray(blank_pad(RESOURCE))
    code[0x20000:0x29000] = b"\xa5" * 0x9000  # stands for the PM 8051 code
    target = blank_pad(bytes(code))
    base = bytearray(blank_pad(BASE))
    base[0x20000:0x29000] = b"\xa5" * 0x9000
    base = blank_pad(bytes(base))
    bridge = faulty(base, frame(PROGRAM), lambda d: mangle(d, 1, "repeated"))
    with pytest.raises(flasher.Repaired):
        engine(bridge).apply(target, base, tmp_path / "s")
    assert bytes(bridge.memory) == base and not bridge.resets


# -- the link check -----------------------------------------------------------------------------


@pytest.mark.parametrize("index", [1, 4, 100])
@pytest.mark.parametrize("kind", KINDS)
def test_a_lossy_link_is_refused_before_anything_is_erased(tmp_path, index, kind):
    bridge = faulty(BASE, lambda d: d[:2] == bytes([WRITE, 0x03]) and len(d) > 200,
                    lambda d: mangle(d, index, kind), which=7)
    with pytest.raises(flasher.Refused, match="link check"):
        engine(bridge, link_frames=20).apply(RESOURCE, BASE, tmp_path / "s")
    assert not bridge.erased and not bridge.programmed and not bridge.resets
    assert bytes(bridge.memory) == BASE


def test_the_link_is_checked_again_before_a_sector_is_retried(tmp_path):
    bridge = FakeBridge(BASE)
    write, broken = bridge.write, [False]

    def bad_write(channel, data):
        if data[:2] == bytes([WRITE, PROGRAM]):
            broken[0] = True  # from the first program on, long frames lose a byte
        if broken[0] and len(data) > 200:
            data = mangle(data, 50, "lost")
        write(channel, data)

    bridge.write = bad_write
    with pytest.raises(flasher.WriteFailed, match="link check"):
        engine(bridge).apply(RESOURCE, BASE, tmp_path / "s")
    assert len(bridge.erased) == 1


# -- the fake chip sees hazardous commands, and no campaign may produce one ----------------------------


@pytest.mark.parametrize("opcode", sorted(set(chipcmds.hazards(0)) - FakeBridge.INTENDED))
def test_the_fake_chip_notices_every_hazardous_command_it_would_act_on(opcode):
    """The detector itself: a command of a listed hazardous opcode at a length it runs at, or an
    unlisted alias, is recorded. (An unlisted opcode is [U] and cannot be judged.)"""
    spec = chipcmds.COMMANDS.get(opcode)
    length = spec.low if spec else 4
    bridge = FakeBridge(START)
    bridge.in_isp = True
    bridge.write(ISP_CHANNEL, bytes([WRITE, opcode]) + bytes(length - 1))
    bridge.write(ISP_CHANNEL, bytes([END]))
    assert bridge.hazards == [opcode]


def test_the_fake_chip_does_not_flag_what_fwtool_sends_on_purpose_or_wrong_lengths():
    bridge = FakeBridge(START)
    bridge.in_isp = True
    for command in (b"\x9f", b"\x05", b"\x06", b"\x04", b"\x03\x00\x00\x00", b"\x20\x37\x40\x00",
                    b"\xd8\x37\x40\x00\x00"):  # BE with a byte too many is rejected [A1]
        bridge.write(ISP_CHANNEL, bytes([WRITE]) + command)
        bridge.write(ISP_CHANNEL, bytes([END]))
    assert bridge.hazards == []


def test_a_clean_apply_sends_no_hazardous_command(tmp_path):
    bridge = FakeBridge(START)
    engine(bridge).apply(MODULE, START, tmp_path / "s")
    assert bridge.hazards == []


@pytest.mark.parametrize("a2", range(0x94, 0x100))
def test_every_fault_of_a_program_at_every_top_address_byte_is_refused_or_hazard_free(a2):
    """The code review's campaign: for each top address byte from SAFE_FROM up, a program whose
    frame is damaged in every byte position, lost or repeated, either is refused before anything
    is sent (the opcode-block rule) or sends no hazardous chip command."""
    address = a2 << 16 | 0x0100
    refused = bool(layout.protected_reason(layout.sector_of(address)))
    for kind in KINDS:
        for index in range(6):
            bridge = faulty(START, frame(PROGRAM), lambda d: mangle(d, index, kind))
            bridge.in_isp = True
            flash = IspFlash(bridge, sleep=lambda _s: None, halt_cores=False)
            if refused:
                with pytest.raises(FlashError):
                    flash.program_page(address, b"\x12")
                assert bridge.writes == 0
            else:
                flash.program_page(address, b"\x12")
            assert bridge.hazards == [], (hex(a2), kind, index)
    assert refused == (a2 in layout.OPCODE_BLOCKS)


@pytest.mark.parametrize("opcode", [v for v in range(256) if v != 0x05])
def test_a_changed_byte_in_the_write_enabled_status_poll_writes_nothing(opcode):
    """One wrong opcode in the poll sent while write enable is set, its read clocks counted as part of
    the command: no erase, no status write, and no program that changes a bit of this chip."""
    spec = chipcmds.COMMANDS.get(opcode)
    command = bytes([opcode]) + RDSR_WHILE_ENABLED[1:]
    total = len(command) + 1  # one status byte is read
    if opcode in (0x02, 0x38):  # programs FF from 0x9fffff, then one unknown byte in the zero-filled area
        assert command[1:4] == b"\x9f\xff\xff" and set(command[4:]) == {0xFF}
        assert 0x9F0000 >= layout.FREE_AREA  # nothing the monitor needs to start
    elif spec is not None and spec.effect is not chipcmds.Effect.QUIET:
        assert not spec.low <= total <= (spec.high or total)


@pytest.mark.parametrize("index", range(len(RDSR_WHILE_ENABLED)))
def test_a_lost_byte_in_the_write_enabled_status_poll_leaves_a_listed_command_that_changes_nothing(index):
    """With the 05 lost, the chip's opcode is the first filler byte: it must be a listed read, not FF."""
    command = RDSR_WHILE_ENABLED[:index] + RDSR_WHILE_ENABLED[index + 1 :]
    spec = chipcmds.COMMANDS[command[0]]
    assert spec.effect is chipcmds.Effect.QUIET and spec.high is None
