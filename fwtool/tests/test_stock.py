"""`fwtool stock`: switching the menu off and the way back to the whole first backup, on a fake chip, cut at the first,
the middle and the last sector, over USB and over HDMI. The parts on the real image are skipped without a dump."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import privatedir
from fwtool import builder, flasher, installed, ladder, layout, module, noprog, stock
from fwtool.fake import Faults, PowerLost
from fwtool.firmware import app_stream, sha256
from fwtool.isp import IspFlash
from madeup import WHOLE
from test_fwtool import BASE
from test_fwtool_ladder import images, without_fixes  # noqa: F401  (fixtures)
from test_fwtool_ladder import pytestmark as needs_real
from test_fwtool_ledger_gate import UNIT, Real
from test_fwtool_no_programmer import write_ledger
from test_recover_ddc import held, run

AT = layout.MODULE_AREA


@pytest.fixture(autouse=True)
def book(tmp_path, monkeypatch):
    yield privatedir.records(tmp_path, monkeypatch, UNIT)
    for path in tmp_path.rglob("*.bin"):  # copies of a whole chip
        path.unlink()


@pytest.fixture
def with_menu(monkeypatch):
    """The made-up image with a module in the manager's sector, and the pins set so that it counts as loader and manager."""
    app = app_stream(WHOLE).data
    packed = module.pack(b"\x12\x34" * 400, module.build_id(app))
    current = module.install(WHOLE, packed)
    monkeypatch.setattr(ladder, "CLAMP_APP", ladder.sha256(app))
    monkeypatch.setattr(ladder, "LOADER_PREFIX", ladder._prefix(WHOLE))
    monkeypatch.setattr(ladder, "MANAGER_SECTOR", sha256(current[AT : AT + layout.SECTOR]))
    return current


def usb(bridge, route=None):
    return flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None), flasher.Config(unit=UNIT, link_frames=3),
                           no_programmer=route)



# -- menu off ----------------------------------------------------------------------------------------


def test_menu_off_changes_the_managers_sector_only(with_menu):
    image = stock.menu_off(with_menu)
    assert builder.changed_sectors(with_menu, image) == (AT,) and image[AT : AT + layout.SECTOR] == bytes(layout.SECTOR)
    assert not builder.boot_critical(with_menu, (AT,))


def test_menu_off_refuses_what_it_does_not_know(with_menu, monkeypatch):
    other = bytearray(with_menu)
    other[AT + 40] ^= 1
    broken = bytearray(with_menu)
    broken[0x40000] ^= 1  # in the application: the start-up check fails
    for image, why in ((stock.menu_off(with_menu), "off already"), (bytes(other), "not one this tool knows"),
                       (bytes(broken), "would not start"), (b"\xff" * layout.FLASH_SIZE, "not a UP2718Q")):
        with pytest.raises(stock.NoWay, match=why):
            stock.menu_off(image)
    monkeypatch.setattr(ladder, "LOADER_PREFIX", "0" * 64)
    with pytest.raises(stock.NoWay, match="nothing starts the menu"):
        stock.menu_off(with_menu)


@pytest.mark.parametrize("operation", [1, 2, 9, 17])
@pytest.mark.parametrize("finish", ["resume", "restore"])
def test_menu_off_cut_over_usb_always_starts_and_is_finished_or_undone(tmp_path, book, with_menu, operation, finish):
    """No --boot-critical, no --no-programmer: it goes through as any write outside the start-up check."""
    off = stock.menu_off(with_menu)
    write_ledger(book, "E0", "E1", "E2")
    bridge = Real(with_menu, Faults(power_loss_at=operation))
    with pytest.raises(PowerLost):
        usb(bridge).apply(off, with_menu, tmp_path / "s")
    assert installed.describe(bytes(bridge.memory)).starts, "a cut write must leave a monitor that starts"
    bridge.reconnect()
    getattr(usb(bridge), finish)(tmp_path / "s")
    assert bytes(bridge.memory) == (off if finish == "resume" else with_menu)


@pytest.mark.parametrize("cut", [0, 1, 2048, 4095])
def test_menu_off_cut_over_hdmi(tmp_path, with_menu, cut):
    """Half a write from the USB route, or none, finished over HDMI."""
    off = stock.menu_off(with_menu)
    good = tmp_path / "off.bin"
    good.write_bytes(off)
    chip = bytearray(with_menu)
    chip[AT : AT + cut] = b"\xff" * cut
    device = held(bytes(chip))
    assert run(good, device, "--write", "--held") == 0 and device.memory == off


def test_menu_off_needs_the_first_records(tmp_path, book, with_menu):
    write_ledger(book, "E0")
    bridge = Real(with_menu)
    with pytest.raises(flasher.Refused, match="rehearsal"):
        usb(bridge).apply(stock.menu_off(with_menu), with_menu, tmp_path / "s")
    assert not bridge.erased and not bridge.programmed


def test_the_command_makes_a_private_file_once_and_never_in_a_repository(tmp_path, with_menu, capsys):
    base, out = tmp_path / "now.bin", tmp_path / "off.bin"
    base.write_bytes(with_menu)
    assert stock.run(["menu-off", "--base", str(base), "--out", str(out)]) == 0
    assert out.read_bytes() == stock.menu_off(with_menu) and out.stat().st_mode & 0o777 == 0o600
    assert "--write" in capsys.readouterr().out
    assert stock.run(["menu-off", "--base", str(base), "--out", str(out)]) == 1
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    inside = tmp_path / "repo" / "off.bin"
    assert stock.run(["menu-off", "--base", str(base), "--out", str(inside)]) == 1 and not inside.exists()


# -- the whole chip ----------------------------------------------------------------------------------


def test_whole_chip_refuses_a_first_backup_that_is_not_stock(with_menu):
    with pytest.raises(stock.NoWay, match="not stock"):
        stock.whole_chip(with_menu, WHOLE)
    with pytest.raises(stock.NoWay, match="not an image"):
        stock.whole_chip(with_menu, b"\xff" * layout.FLASH_SIZE)


def test_whole_chip_refuses_sectors_nothing_of_ours_goes_to(monkeypatch):
    monkeypatch.setattr(installed, "STOCK_APP", ladder.sha256(app_stream(BASE).data))
    monkeypatch.setattr(installed, "STOCK_PREFIX", ladder._prefix(BASE))
    current = bytearray(BASE)
    current[0x300000] ^= 1
    if not installed.describe(BASE).stock:
        pytest.skip("the made-up image has data where the copies go")
    with pytest.raises(stock.NoWay, match="two monitors"):
        stock.whole_chip(bytes(current), BASE)
    with pytest.raises(stock.NoWay, match="already"):
        stock.whole_chip(BASE, BASE)


@needs_real
def test_on_the_real_image_every_stage_can_be_switched_off_and_taken_back(images, without_fixes):
    first = images[0]["stock"]
    for chips in (images[0], without_fixes):
        for name in ("manager", "copy-a", "copy-b"):
            off = stock.menu_off(chips[name])
            assert installed.describe(off).runs is None and installed.describe(off).starts
        assert stock.whole_chip(off, first)
        assert stock.whole_chip(chips["copy-b"], first)


@needs_real
@pytest.mark.parametrize("which", [0, 1, 2])
def test_whole_chip_cut_over_usb_is_finished_and_not_undone(tmp_path, book, images, without_fixes, which):
    """Undoing it would write the start-up clamp again without its checks, which the no-programmer route never allows."""
    first, now = images[0]["stock"], without_fixes["copy-b"]
    sectors = stock.whole_chip(now, first)
    write_ledger(book, "E0", "E1", "E2", "E20", e0=first)
    bridge = Real(now)
    usb(bridge, noprog.Route()).apply(first, now, tmp_path / "count", allow_boot_critical=True)
    whole = bridge.operations
    assert bytes(bridge.memory) == first and set(bridge.erased) == set(sectors)
    bridge = Real(now, Faults(power_loss_at=[2, whole // 2, whole][which]))
    with pytest.raises(PowerLost):
        usb(bridge, noprog.Route()).apply(first, now, tmp_path / "s", allow_boot_critical=True)
    bridge.reconnect()
    held_now = bytes(bridge.memory)
    with pytest.raises(flasher.Refused, match="programmer-proven"):
        usb(bridge, noprog.Route()).restore(tmp_path / "s")
    assert bytes(bridge.memory) == held_now
    usb(bridge, noprog.Route()).resume(tmp_path / "s")
    assert bytes(bridge.memory) == first


@needs_real
def test_whole_chip_is_refused_without_the_read_in_the_records(tmp_path, book, images, without_fixes):
    first, now = images[0]["stock"], without_fixes["copy-b"]
    write_ledger(book, "E0", "E1", "E2", "E20", e0=now)
    bridge = Real(now)
    with pytest.raises(flasher.Refused):
        usb(bridge, noprog.Route()).apply(first, now, tmp_path / "s", allow_boot_critical=True)
    assert not bridge.erased and not bridge.programmed


@needs_real
@pytest.mark.parametrize("which", [0, 1, 2])
def test_whole_chip_cut_and_finished_over_hdmi(tmp_path, images, without_fixes, which, capsys):
    first, now = images[0]["stock"], without_fixes["copy-b"]
    sectors = stock.whole_chip(now, first)
    good = tmp_path / "first.bin"
    good.write_bytes(first)
    at = [sectors[0], sectors[len(sectors) // 2], sectors[-1]][which]
    device = held(now)
    device.bus.chip.faults.power_loss_at = 1 + 17 * sectors.index(at) + 3
    assert run(good, device, "--write", "--held") == 1, capsys.readouterr().out[-1500:]
    assert device.memory != first and device.resets == 0
    device.bus.chip.faults.power_loss_at = 0
    device.bus.chip.reconnect()
    assert run(good, device, "--write", "--held") == 0, capsys.readouterr().out[-1500:]
    assert device.memory == first and device.resets == 1
