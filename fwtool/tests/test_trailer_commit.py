"""The classes locked-span and commit-last, enforced by fwtool when Config.locked_span is on.
Fake bridge only; nothing here touches a device."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fwtool import flasher, layout
from fwtool.checksums import crc32_boot
from fwtool.fake import FakeBridge, Faults, PowerLost
from fwtool.flash import FlashError
from fwtool.isp import IspFlash
from fwtool.journal import Journal
from test_fwtool import BASE, RESOURCE

TRAILER = 0x2C2000
CFG = flasher.Config(locked_span=True)


def machine(image=BASE, faults=None, config=CFG):
    bridge = FakeBridge(image, faults)
    return bridge, flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None), config)


def with_crc(image: bytes) -> bytes:
    out = bytearray(image)
    at = layout.TRAILER_CRC_AT
    out[at : at + 4] = crc32_boot(bytes(out[:at])).to_bytes(4, "big")
    return bytes(out)


def changed(image, at, value=0x5A):
    out = bytearray(image)
    out[at] ^= value
    return bytes(out)


# A build that does not force the stock CRC: a covered byte changes (open area before the trailer), so the
# trailer CRC word changes with it and the trailer sector has to be written, last.
TARGET = with_crc(changed(RESOURCE, 0x2C1800))


def test_classes():
    wc = layout.write_class
    assert wc(TRAILER).kind == "refuse"  # default: unchanged
    assert layout.protected_reason(TRAILER)
    assert wc(TRAILER, locked_span=True).kind == "commit-last"
    assert wc(0x2C3000, locked_span=True).kind == "locked-span"
    assert wc(0x2C1000, locked_span=True).kind == "open"
    assert wc(0x15E000, locked_span=True).kind == "refuse"
    assert wc(0x10000, locked_span=True).kind == "refuse"
    assert wc(0x2D0000, locked_span=True).kind == "open"


def test_trailer_sector_is_written_last(tmp_path):
    bridge, engine = machine()
    assert engine.apply(TARGET, BASE, tmp_path)
    assert bytes(bridge.memory) == TARGET
    assert bridge.erased[-1] == TRAILER and bridge.erased.count(TRAILER) == 1
    journal = Journal.load(tmp_path)
    assert journal.format_version == 3 and journal.plan[-1] == TRAILER
    assert journal.classes[hex(TRAILER)] == "commit-last"
    assert all(v == "open" for k, v in journal.classes.items() if k != hex(TRAILER))


def test_default_still_refuses_the_trailer(tmp_path):
    bridge, engine = machine(config=flasher.Config())
    with pytest.raises(flasher.Refused):
        engine.apply(TARGET, BASE, tmp_path)
    assert not bridge.erased


@pytest.mark.parametrize("at", [0x2C2258, 0x2C225F, 0x2C2264, 0x2C2300, 0x2C2FFF, 0x2C3000, 0x2C8123, 0x2CFFFF])
def test_changed_locked_byte_is_refused_before_the_chip_is_touched(tmp_path, at):
    bridge, engine = machine()
    with pytest.raises(flasher.Refused):
        engine.apply(with_crc(changed(RESOURCE, at)), BASE, tmp_path)
    assert not bridge.erased and not bridge.programmed


@pytest.mark.parametrize("at", [0x15E478, 0x15E500, 0x10000, 0x2FFFF])
def test_hard_refusals_hold_with_locked_spans_on(tmp_path, at):
    bridge, engine = machine()
    with pytest.raises(flasher.Refused):
        engine.apply(changed(RESOURCE, at), BASE, tmp_path)
    assert not bridge.erased


def test_isp_guard_uses_the_same_classification():
    bridge, off = machine(config=flasher.Config())
    _, on = machine()
    on.flash.prepare_write()
    with pytest.raises(FlashError):
        off.flash.erase_sector(TRAILER)
    on.flash.erase_sector(TRAILER)
    with pytest.raises(FlashError):
        on.flash.erase_sector(0x15E000)


@pytest.mark.parametrize("point", [1, 5, 17, 40])
def test_resume_replans_in_the_same_order(tmp_path, point):
    bridge, engine = machine(faults=Faults(power_loss_at=point))
    with pytest.raises(PowerLost):
        engine.apply(TARGET, BASE, tmp_path)
    first_plan = Journal.load(tmp_path).plan
    bridge.reconnect()
    engine = flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None), CFG)
    engine.resume(tmp_path)
    assert bytes(bridge.memory) == TARGET
    journal = Journal.load(tmp_path)
    assert journal.plan[-1] == TRAILER and first_plan[-1] == TRAILER
    assert journal.classes[hex(TRAILER)] == "commit-last"


def test_restore_keeps_the_order(tmp_path):
    clean, clean_engine = machine()
    clean_engine.apply(TARGET, BASE, tmp_path / "clean")
    # The trailer sector is last: the last operation of a clean run is inside it. (Pages whose lost-a2 landing
    # is refused go one byte per command since R38, so the operations per sector are not a fixed 17.)
    bridge, engine = machine(faults=Faults(power_loss_at=clean.operations))
    with pytest.raises(PowerLost):
        engine.apply(TARGET, BASE, tmp_path)
    assert Journal.load(tmp_path).in_progress == TRAILER
    bridge.reconnect()
    engine = flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None), CFG)
    engine.restore(tmp_path)
    assert bytes(bridge.memory) == BASE
    assert Journal.load(tmp_path).plan[-1] == TRAILER
