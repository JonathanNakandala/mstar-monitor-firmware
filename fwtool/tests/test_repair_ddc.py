"""The same guard and repair over the video-cable route. Fake bus and chip only.

The fake's reads come straight from its memory: at 16 bytes per I2C read a whole-chip pass would take
minutes here. Every erase and program goes over the bus frames as the route sends them."""

import pytest

from fwtool import flasher, layout
from fwtool.flash import FlashError, Grant
from fwtool.hdmi.ddc_isp import DdcFlash
from fwtool.hdmi.fake_ddc import DdcResponder
from repair_faults import BASE, Wrong, to, watched_differs
from fwtool.fake import ChipBridge

SCRATCH = 0xFF0000
TARGET = BASE[:SCRATCH] + bytes(range(256)) * 16 + BASE[SCRATCH + layout.SECTOR :]


class Chip(Wrong, ChipBridge):
    pass


class Ddc(DdcFlash):
    def read(self, address, length):
        return bytes(self.bus.memory[address : address + length])


def machine(wrong):
    bus = DdcResponder(BASE, chip_factory=Chip, wrong=wrong)
    flash = Ddc(bus, sleep=lambda _s: None, settle=0)
    flash.transport = bus.chip  # says "simulated", as the HID fake does: no ledger for a fake chip
    return bus, flasher.Flasher(flash, flasher.Config(link_frames=4))


@pytest.mark.parametrize("wrong", [to(0x0), to(0x12000), to(0x34000), to(0x2C2000)])
def test_a_stray_over_the_video_cable_is_written_back(tmp_path, wrong):
    bus, engine = machine({1: wrong})
    with pytest.raises(flasher.Repaired):
        engine.apply(TARGET, BASE, tmp_path / "s")
    assert not watched_differs(bytes(bus.memory), BASE) and bytes(bus.memory) == BASE
    assert engine.flash.grant is None and bus.chip.resets == 0


def test_the_permission_on_the_video_cable_route():
    bus, engine = machine({})
    flash = engine.flash
    with pytest.raises(FlashError, match="refusing"):
        flash.erase_sector(0x0)
    with pytest.raises(FlashError, match="refusing"):
        flash.program_page(0x33000, b"\x00")
    flash.grant = Grant(BASE, frozenset({0x33000}))
    with pytest.raises(FlashError, match="not the backup"):
        flash.program_page(0x33000, bytes([BASE[0x33000] ^ 1]))
    with pytest.raises(FlashError, match="not a sector under repair"):
        flash.erase_sector(0x34000)
    bus.memory[0x33000:0x34000] = b"\xff" * 4096
    flash.prepare_write()
    flash.program_page(0x33000, BASE[0x33000:0x33100])
    assert bytes(bus.memory[0x33000:0x33100]) == BASE[0x33000:0x33100]
