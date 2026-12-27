"""The loader's module at layout.SIM_MODULE_AREA: planned, and written to the fake chip only. Nothing here
touches a device."""

import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import realdump
from fwtool.dell_dump import read_image
from fwtool import builder, cli, flasher, layout, module
from fwtool.checksums import crc32_boot
from fwtool.fake import FakeBridge, Faults, PowerLost
from fwtool.isp import ISP_CHANNEL, WRITE, IspFlash
from fwtool.manifest import PatchSet
from test_fwtool import BASE

ROOT = Path(__file__).resolve().parents[1]
DUMP = realdump.PATH
AREA = layout.SIM_MODULE_AREA
LANDING = layout.module_landing(AREA)
BUILD_ID = 0x1234


def prepared() -> bytes:
    """BASE with blank padding and zeros where a repeated byte lands (NOT what the Dell dump holds at 0x024400)."""
    out = bytearray(BASE)
    out[layout.PADDING_START : layout.PADDING_END] = b"\xff" * (layout.PADDING_END - layout.PADDING_START)
    for area in layout.MODULE_AREAS:
        start, end = layout.module_landing(area)
        out[start:end] = bytes(end - start)
    return sealed(out)


def sealed(image: bytearray) -> bytes:
    """With the trailer CRC the loader emulation expects."""
    image[layout.TRAILER_CRC_AT : layout.TRAILER_CRC_AT + 4] = crc32_boot(
        bytes(image[: layout.TRAILER_CRC_AT])).to_bytes(4, "big")
    return bytes(image)


START = prepared()
BODY = bytes(range(1, 201))  # made up; no code
PACKED = module.pack(BODY, BUILD_ID)
INSTALLED = module.install(START, PACKED, AREA)


class NotSimulated:
    """The same fake chip behind a transport that does not say it is simulated: what a real monitor looks like."""

    def __init__(self, bridge: FakeBridge) -> None:
        self.write, self.read, self.set_speed = bridge.write, bridge.read, bridge.set_speed


def engine(transport) -> flasher.Flasher:
    return flasher.Flasher(IspFlash(transport, sleep=lambda _s: None, halt_cores=False),
                           flasher.Config(link_frames=3))


def outside(image: bytes, sector: int = AREA) -> bytes:
    return image[:sector] + image[sector + layout.SECTOR :]


def test_the_areas_and_their_landings():
    assert layout.MODULE_AREAS == (0x374000, 0x440000)
    assert layout.module_landing(layout.MODULE_AREA) == layout.MODULE_LANDING
    assert LANDING == (0x024400, 0x024411)


def test_the_module_is_planned_and_written_on_the_fake_one_byte_per_command(tmp_path):
    assert builder.changed_sectors(START, INSTALLED) == (AREA,)
    assert flasher.Flasher._plan(START, INSTALLED, False, ()) == [AREA]
    assert module.unpack(INSTALLED[AREA : AREA + layout.SECTOR], BUILD_ID)[1] == BODY
    bridge, sent = FakeBridge(START), []
    write = bridge.write
    bridge.write = lambda c, d: (sent.append((c, bytes(d))), write(c, d))
    assert engine(bridge).apply(INSTALLED, START, tmp_path / "s") == 1
    assert bytes(bridge.memory) == INSTALLED and bridge.erased == [AREA] and bridge.hazards == []
    assert {len(d) for c, d in sent if c == ISP_CHANNEL and d[:2] == bytes([WRITE, 0x02])} == {6}


@pytest.mark.parametrize("finish", ["resume", "restore"])
@pytest.mark.parametrize("remove", [False, True], ids=["install", "remove"])
def test_a_power_cut_at_every_operation_of_the_module_write(tmp_path, finish, remove):
    before, target = (INSTALLED, START) if remove else (START, INSTALLED)
    if remove:
        target = module.install(before, None, AREA)
    clean = FakeBridge(before)
    engine(clean).apply(target, before, tmp_path / "clean")
    assert clean.operations == 1 + sum(b != 0xFF for b in target[AREA : AREA + layout.SECTOR])
    for point in range(1, clean.operations + 1):
        session = tmp_path / str(point)
        bridge = FakeBridge(before, Faults(power_loss_at=point))
        with pytest.raises(PowerLost):
            engine(bridge).apply(target, before, session)
        cut = bytes(bridge.memory)
        assert outside(cut) == outside(before), point  # the landing and the padding included
        try:  # what the loader would do with the sector as it is now: skip it, or run the whole module
            assert module.unpack(cut[AREA : AREA + layout.SECTOR], BUILD_ID)[1] == BODY, point
        except module.ModuleError:
            pass
        bridge.reconnect()
        getattr(engine(bridge), finish)(session)
        assert bytes(bridge.memory) == (target if finish == "resume" else before), point
        assert bridge.hazards == []
        shutil.rmtree(session)


def test_a_repeated_opcode_on_every_frame_reaches_only_the_landing(tmp_path):
    bridge = FakeBridge(START)
    write = bridge.write

    def bad_write(channel, data):
        if channel == ISP_CHANNEL and data[:2] == bytes([WRITE, 0x02]):
            data = data[:2] + data[1:]
        write(channel, data)

    bridge.write = bad_write
    with pytest.raises(flasher.WriteFailed):
        engine(bridge).apply(INSTALLED, START, tmp_path / "s")
    assert outside(bytes(bridge.memory)) == outside(START)


def test_a_landing_that_is_not_zero_is_refused_before_any_erase(tmp_path):
    base = bytearray(START)
    base[LANDING[0] : LANDING[1]] = b"\xa5" * 17
    base = sealed(base)
    bridge = FakeBridge(base)
    with pytest.raises(flasher.Refused, match="not zero"):
        engine(bridge).apply(module.install(base, PACKED, AREA), base, tmp_path / "s")
    assert not bridge.operations


@pytest.mark.skipif(not DUMP.is_file(), reason="no flash dump")
def test_the_dell_dump_does_not_have_zeros_at_the_landing_of_the_new_area():
    """So fwtool refuses this area on a chip holding that image (the test above). Looks at two 17-byte ranges."""
    dump = read_image(DUMP)
    assert dump[layout.MODULE_LANDING[0] :][:17] == bytes(17)
    assert dump[LANDING[0] :][:17] != bytes(17)


def test_without_a_simulated_transport_apply_resume_and_restore_refuse(tmp_path):
    bridge = FakeBridge(START)
    with pytest.raises(flasher.Refused, match="no data is written"):
        engine(NotSimulated(bridge)).apply(INSTALLED, START, tmp_path / "s")
    assert not bridge.operations and not (tmp_path / "s").exists()
    engine(bridge).apply(INSTALLED, START, tmp_path / "sim")  # a session made on the fake
    operations = bridge.operations
    for finish in ("resume", "restore"):
        with pytest.raises(flasher.Refused, match="simulated chip only"):
            getattr(engine(NotSimulated(bridge)), finish)(tmp_path / "sim")
    assert bridge.operations == operations


@pytest.mark.parametrize("area", [0x400000, 0x43F000, 0x441000, 0x500000, 0x93F000])
def test_every_other_new_address_is_still_refused(tmp_path, area):
    with pytest.raises(module.ModuleError, match="not a module area"):
        module.install(START, PACKED, area)
    target = bytearray(START)
    target[area : area + len(PACKED)] = PACKED
    bridge = FakeBridge(START)
    with pytest.raises(flasher.Refused, match="no data is written"):
        engine(bridge).apply(bytes(target), START, tmp_path / "s")
    assert not bridge.operations
    with pytest.raises(builder.BuildError):
        builder.check_module_area(area)
    with pytest.raises(builder.BuildError, match="not a module area"):
        builder.check_module_area(area, area)


def test_the_builder_takes_the_new_area_only_when_the_caller_names_it():
    with pytest.raises(builder.BuildError):
        builder.check_module_area(AREA)
    builder.check_module_area(AREA, AREA)
    with pytest.raises(builder.BuildError):
        builder.check_module_area(layout.MODULE_AREA, AREA)
    slot = PatchSet(name="slot", description="t", base_sha256="0" * 64, module_area=AREA,
                    patches=[{"target": "prefix", "offset": 100, "expected": b"\0", "replacement": b"\1", "note": "t"}])
    assert slot.module_area == AREA
    with pytest.raises(builder.BuildError):
        builder.build(bytes(layout.FLASH_SIZE), slot.model_copy(update={"base_sha256": "0"}))


def test_command_line(tmp_path):
    base, packed, out, gone = (tmp_path / n for n in ("base.bin", "m.bin", "out.bin", "gone.bin"))
    base.write_bytes(INSTALLED)
    assert cli.main(["disarm", "--base", str(base), "--out", str(gone), "--module-area", "0x440000"]) == 0
    assert builder.changed_sectors(INSTALLED, gone.read_bytes()) == (AREA,)
    assert cli.main(["disarm", "--base", str(base), "--out", str(out), "--module-area", "0x441000"]) == 1
    assert not out.exists() and not packed.exists()
