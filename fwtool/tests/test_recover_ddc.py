"""`fwtool hdmi recover` against a fake I2C device and fake flash chip, synthetic images. No hardware."""

import builtins
import dis
import json
import subprocess
import sys
from pathlib import Path

import pytest

from fwtool.hdmi import recover as recover_ddc
from fwtool.hdmi import recover_bundle as recover_ddc_bundle
from fwtool.hdmi import recover_core as core
from fwtool import builder, flasher, holes, layout
from fwtool.checksums import crc32_boot
from fwtool.hdmi.fake_ddc import DdcResponder

sys.path.insert(0, str(Path(__file__).parent))
from test_fwtool import AP  # noqa: E402
from test_fwtool import BASE as PLAIN  # noqa: E402  (the synthetic bootable image)


def _whole_read() -> bytes:
    """The synthetic image with something (made up here) where a real chip has PM code."""
    image = bytearray(PLAIN)
    for start, end in holes.BLANKED[:2]:
        image[start:end] = (b"made-up pm code " * 64)[: end - start]
    at = layout.TRAILER_CRC_AT
    image[at : at + 4] = crc32_boot(bytes(image[:at])).to_bytes(4, "big")
    return bytes(image)


BASE = _whole_read()

SECTOR = layout.SECTOR
EDID = b"\0" * 8 + b"\x10\xac" + b"\0" * 80 + b"DELL UP2718Q" + b"\0" * 26
QUIET = {"sleep": lambda _: None}
# Damaged places: two application sectors, a menu partition sector, the end of the chip.
APP_A = AP - AP % SECTOR
APP_B = APP_A + 5 * SECTOR
MENU = 0x1A2000
FAR = 0xC00000


def damaged(*sectors: int, base: bytes = BASE) -> bytes:
    image = bytearray(base)
    for number, sector in enumerate(sectors):
        image[sector : sector + SECTOR] = bytes([0x5A + number]) * SECTOR
    return bytes(image)


class FakeDevice:
    """`linux_i2c.I2cDev`: EDID at 0x50, the flash behind 0x49. `silent` first ISP transfers
    are not acknowledged (mains out)."""

    def __init__(self, chip: bytes, faults=(), silent: int = 14, **kw) -> None:
        self.bus = DdcResponder(chip, faults, **kw)
        self.silent = silent

    @property
    def memory(self) -> bytes:
        return bytes(self.bus.memory)

    @property
    def resets(self) -> int:
        return self.bus.chip.resets

    def transfer(self, chip: int, data: bytes, read: int = 0) -> bytes:
        if chip == 0x50:
            return EDID[:read]
        if self.silent:
            self.silent -= 1
            raise OSError(6, "No such device or address")
        if read:
            assert len(data) == 1
            return self.bus.read(chip, data[0], read)
        self.bus.write(chip, data[0], data[1:])
        return b""


@pytest.fixture
def target(tmp_path):
    path = tmp_path / "good.bin"
    path.write_bytes(BASE)
    return path


def run(target, device, *extra: str) -> int:
    return recover_ddc.main([str(target), "--link-frames", "3", *extra], device=device, **QUIET)


def held(chip: bytes, faults=(), **kw) -> FakeDevice:
    return FakeDevice(chip, faults, silent=0, **kw)


def erases(device) -> list[int]:
    return [address for kind, address, _ in device.bus.chip.ops if kind == "erase"]


# -- reuse ------------------------------------------------------------------------------------


def test_lifted_functions_behave_as_the_originals():
    chip = bytearray(damaged(APP_A, FAR))
    chip[0x02A200] = 0x00
    assert core.changed_sectors(BASE, bytes(chip)) == builder.changed_sectors(BASE, bytes(chip))
    assert core.boot_critical(BASE, [APP_A, FAR]) == builder.boot_critical(BASE, [APP_A, FAR])
    assert core.forgive_padding(bytes(chip), BASE) == flasher.forgive_padding(bytes(chip), BASE)
    wanted = (bytes(chip), BASE, True, ())
    assert core.Recovery._plan(*wanted) == flasher.Flasher._plan(*wanted)


def test_every_name_the_lifted_functions_use_exists():
    """A new name in fwtool's source must show here, not in the middle of a recovery."""

    def names(code):
        yield from (i.argval for i in dis.get_instructions(code) if i.opname in ("LOAD_GLOBAL", "LOAD_NAME"))
        for constant in code.co_consts:
            if hasattr(constant, "co_code"):
                yield from names(constant)

    methods = [getattr(core.Recovery, n) for n in ("_read", "_write_sector", "check_link", "_plan",
                                                   "_check_module_landing")]
    free = [core.changed_sectors, core.boot_critical, core.forgive_padding, core.fast_page_ok]
    for function in methods + free:
        missing = {n for n in names(function.__code__)
                   if n not in function.__globals__ and not hasattr(builtins, n)}
        assert not missing, (function.__name__, missing)


def test_the_bundle_runs_with_the_standard_library_alone(tmp_path):
    bundle = tmp_path / "bundle"
    assert recover_ddc_bundle.main([str(bundle)]) == 0
    good, bad = tmp_path / "good.bin", tmp_path / "bad.bin"
    good.write_bytes(BASE)
    bad.write_bytes(damaged(APP_A))
    done = subprocess.run(
        [sys.executable, "-E", "-s", "-S", str(bundle / "fwtool"), "hdmi", "recover", str(good),
         "--chip-read", str(bad)], capture_output=True, text=True, cwd=tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"{APP_A:#08x}  boot-checked" in done.stdout


# -- refusals ---------------------------------------------------------------------------------


@pytest.mark.parametrize("image, why", [
    (BASE[:-1], "whole flash image"),
    (BASE[:0x15E478] + b"\xff" * 0x20008 + BASE[0x17E480:], "holed"),
    (BASE[:0x15E478] + bytes(0x20008) + BASE[0x17E480:], "blanked"),
    (bytes(layout.FLASH_SIZE), "blanked"),
    (damaged(APP_A), "not a good image"),
])
def test_bad_images_are_refused_before_the_device_is_touched(tmp_path, capsys, image, why):
    path = tmp_path / "t.bin"
    path.write_bytes(image)
    device = held(BASE)
    assert run(path, device, "--write", "--held") == 1
    assert why in capsys.readouterr().out and device.bus.tx == 0


@pytest.mark.parametrize("attribute, value, why", [
    ("jedec", b"\xc2\x20\x19", "unexpected flash id"),
    ("status_register", 0x3C, "status register"),
    ("security_register", 0x80, "WPSEL"),
    ("security_register", 0x08, "suspended"),
])
def test_a_chip_in_the_wrong_state_is_not_written(target, capsys, attribute, value, why):
    device = held(damaged(APP_A))
    setattr(device.bus.chip, attribute, value)
    if attribute == "jedec":  # the wait itself asks for the expected id
        flash = recover_ddc.RecoveryFlash(recover_ddc.LinuxBus(device), **QUIET)
        flash.enter()
        with pytest.raises(core.Refused, match=why):
            core.check_chip(flash)
    else:
        assert run(target, device, "--write", "--held") == 1
        assert why in capsys.readouterr().out
    assert erases(device) == [] and device.resets == 0


@pytest.mark.parametrize("sector", [0x0, 0x10000, 0x15F000, 0x2C2000])
def test_damage_where_nothing_may_be_written_stops_before_any_erase(target, capsys, sector):
    device = held(damaged(sector, APP_A))
    assert run(target, device, "--write", "--held") == 1
    assert "nothing may be written" in capsys.readouterr().out
    assert erases(device) == [] and device.resets == 0


def test_a_running_monitor_is_not_written(target, capsys):
    device = held(damaged(APP_A))
    assert run(target, device, "--write") == 1
    assert "add --held" in capsys.readouterr().out
    assert erases(device) == [] and device.resets == 0


# -- the normal run ---------------------------------------------------------------------------


def test_dry_run_shows_the_plan_and_writes_nothing(target, capsys):
    device = FakeDevice(damaged(APP_A, MENU))
    assert run(target, device) == 2
    out = capsys.readouterr().out
    assert "Sector plan: 2 sectors" in out and f"{MENU:#08x}" in out
    assert erases(device) == [] and device.memory == damaged(APP_A, MENU) and device.resets == 0
    assert out.index("boot-checked (application)") < out.index("menus and data")


def test_caught_at_startup_writes_only_the_differing_sectors_then_resets(target, capsys):
    device = FakeDevice(damaged(APP_A, APP_B, MENU, FAR - FAR % SECTOR))
    assert run(target, device, "--write") == 0
    assert device.memory == BASE and device.resets == 1
    assert sorted(erases(device)) == [APP_A, APP_B, MENU, FAR]
    assert erases(device)[0] == MENU  # boot-checked sectors last, back to back
    assert device.bus.log[-1] == ("W", 0x49, b"\x24")
    assert not device.bus.chip.hazards and not device.bus.chip.unwanted
    assert target.with_name("good.bin.recover.json.log").exists()


def test_a_matching_chip_is_not_written(target):
    device = held(BASE)
    assert run(target, device, "--write", "--held") == 0
    assert erases(device) == [] and device.resets == 1


def test_no_reset_option(target):
    device = held(damaged(APP_A))
    assert run(target, device, "--write", "--held", "--no-reset") == 0
    assert device.memory == BASE and device.resets == 0


def test_a_chip_read_is_used_to_go_to_the_damage_first(target, tmp_path, capsys):
    read = tmp_path / "read.bin"
    read.write_bytes(damaged(APP_A))
    device = held(damaged(APP_A))
    assert run(target, device, "--write", "--held", "--chip-read", str(read)) == 0
    out = capsys.readouterr().out
    # all that the guard watches is read before the first erase
    assert out.index("already known") < out.index("Reading menus") < out.index("Writing sector")
    assert device.memory == BASE


def test_damaged_padding_is_forgiven(target):
    chip = bytearray(damaged(APP_A))
    chip[0x02A200] = 0x00
    device = held(bytes(chip))
    assert run(target, device, "--write", "--held") == 0 and device.resets == 1


def test_a_state_file_of_another_image_is_refused(target, capsys):
    target.with_name("good.bin.recover.json").write_text(
        json.dumps({"target": "0" * 64, "plan": [], "verified": []}))
    device = held(damaged(APP_A))
    assert run(target, device, "--write", "--held") == 1
    assert "another image" in capsys.readouterr().out and erases(device) == []
