"""recover_ddc.py under injected faults: bus, link, chip and interruption. No hardware."""

import json
import sys
from pathlib import Path

import pytest

from fwtool.hdmi import recover as recover_ddc
from fwtool.hdmi import recover_core as core
from fwtool.fake import ChipBridge
from fwtool import layout
from fwtool.checksums import crc32_boot
from fwtool.fake import Faults
from fwtool.hdmi.fake_ddc import BusFault

sys.path.insert(0, str(Path(__file__).parent))
from test_fwtool import PREFIX  # noqa: E402
from test_recover_ddc import (  # noqa: E402
    AP, APP_A, APP_B, BASE, MENU, QUIET, SECTOR, FakeDevice,
                              damaged, erases, held, run)


@pytest.fixture
def target(tmp_path):
    path = tmp_path / "good.bin"
    path.write_bytes(BASE)
    return path


# -- faults -----------------------------------------------------------------------------------


def assert_never_reset_while_different(device, code: int) -> None:
    if device.resets:
        assert device.memory == BASE
    if code == 0:
        assert device.memory == BASE


@pytest.fixture(scope="module")
def clean_log():
    """Bus transactions of one clean run that repairs one application sector."""
    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "good.bin"
        path.write_bytes(BASE)
        device = held(damaged(APP_A))
        assert run(path, device, "--write", "--held") == 0
    return device.bus.log


def interesting(log) -> list[int]:
    """Transaction numbers that change the chip or are part of an erase or program, sampled."""
    erase = next(i for i, e in enumerate(log, 1) if e[0] == "W" and e[2][:2] == b"\x10\x20")
    programs = [i for i, e in enumerate(log, 1) if e[0] == "W" and e[2][:2] == b"\x10\x02"]
    around = [*range(erase - 8, erase + 10), *range(programs[0] - 8, programs[0] + 10),
              programs[len(programs) // 2], programs[-1], programs[-1] + 1, programs[-1] + 6]
    return sorted({1, 2, 3, 8, 12, 30, len(log) // 2, len(log) - 1, len(log), *around})


@pytest.mark.slow
@pytest.mark.parametrize("kind", ["nack_before", "timeout_after", "nack_at", "lost", "repeated",
                                  "retry", "short"])
def test_one_fault_anywhere_never_resets_a_differing_chip_and_a_second_run_finishes(target, clean_log, kind):
    runs = 0
    for number in interesting(clean_log):
        entry = clean_log[number - 1]
        if (entry[0] == "R") == (kind in ("nack_at",)) or (entry[0] == "W" and kind == "short"):
            continue
        byte = 0 if entry[0] == "R" else min(2, len(entry[2]) - 1)
        state = target.with_name("good.bin.recover.json")
        state.write_text(json.dumps({"target": core.sha256(BASE), "plan": [], "verified": []}))
        device = held(damaged(APP_A), [BusFault(number, kind, byte)])
        code = run(target, device, "--write", "--held")
        assert_never_reset_while_different(device, code)
        runs += 1
        if code:
            after = device.memory
            again = held(after)
            code = run(target, again, "--write", "--held")
            assert_never_reset_while_different(again, code)
            assert code == 0 or core.unrepairable(core.changed_sectors(BASE, after)), (number, kind, code)
    assert runs


@pytest.mark.parametrize("operation", [1, 2, 9])
def test_the_link_dies_mid_write_and_the_next_run_finishes_from_the_plan(target, capsys, operation):
    device = FakeDevice(damaged(APP_A, APP_B))
    device.bus.chip.faults = Faults(power_loss_at=operation)  # half an operation, then silence
    assert run(target, device, "--write") == 1
    assert "NOT reset" in capsys.readouterr().out and device.resets == 0
    saved = json.loads(target.with_name("good.bin.recover.json").read_text())
    assert saved["plan"] and not saved["verified"]
    again = FakeDevice(device.memory)  # power cycled: caught at startup again
    assert run(target, again, "--write") == 0
    assert again.memory == BASE and again.resets == 1
    assert "already known" in capsys.readouterr().out


def test_interrupt_leaves_no_reset_and_no_write_enable(target):
    class Stopping(FakeDevice):
        def transfer(self, chip, data, read=0):
            if data[:2] == b"\x10\x02":
                raise KeyboardInterrupt
            return super().transfer(chip, data, read)

    device = Stopping(damaged(APP_A), silent=0)
    assert run(target, device, "--write", "--held") == 130
    assert device.resets == 0 and not device.bus.chip.wel and not device.bus.chip.pending


def test_a_stuck_sector_ends_in_failure_without_reset(target, capsys):
    device = held(damaged(APP_A))
    device.bus.chip.faults = Faults(stuck_erase={APP_A})
    assert run(target, device, "--write", "--held") == 1
    assert "failed 3 times" in capsys.readouterr().out and device.resets == 0


def test_a_stray_write_elsewhere_is_found_and_repaired_before_the_reset(target):
    class Stray(ChipBridge):
        done = False

        def _erase(self, sector, half):
            super()._erase(sector, half)
            if not self.done:
                self.done = True
                self.memory[MENU + 7] ^= 0xFF

    device = FakeDevice(damaged(APP_A), silent=0, chip_factory=Stray)
    assert run(target, device, "--write", "--held") == 0
    assert device.memory == BASE and device.resets == 1 and MENU in erases(device)


def test_damage_found_while_checking_is_repaired_before_reading_on(target, tmp_path, capsys):
    """After an interrupted run: the saved plan is one sector, the boot region has more damage."""
    target.with_name("good.bin.recover.json").write_text(
        json.dumps({"target": core.sha256(BASE), "plan": [MENU], "verified": []}))
    device = held(damaged(MENU, APP_A))
    assert run(target, device, "--write", "--held") == 0
    out = capsys.readouterr().out
    second = out.index(f"Writing sector {APP_A:#08x}")
    assert "Reading the rest of the chip" not in out[:second]
    assert device.memory == BASE and device.resets == 1


def test_a_loader_that_is_damaged_by_every_erase_ends_without_reset(target, capsys):
    class Stray(ChipBridge):
        def _erase(self, sector, half):
            super()._erase(sector, half)
            self.memory[PREFIX - PREFIX % SECTOR - SECTOR] ^= 0xFF

    device = FakeDevice(damaged(APP_A), silent=0, chip_factory=Stray)
    assert run(target, device, "--write", "--held") == 1
    assert "NOT reset" in capsys.readouterr().out and device.resets == 0


def test_a_failed_read_does_not_leave_the_command_open():
    device = held(BASE)
    flash = recover_ddc.RecoveryFlash(recover_ddc.LinuxBus(device), **QUIET)
    flash.enter()
    start = device.bus.tx
    device.bus.faults = {start + 2: BusFault(start + 2, "nack_before")}
    with pytest.raises(recover_ddc.FlashError):
        flash.read(AP, 64)
    assert not device.bus.chip.pending and flash.read(AP, 64) == BASE[AP : AP + 64]


def test_a_doubled_02_on_an_application_page_hits_pm_code_and_is_put_back(tmp_path, capsys):
    """Frame `02 02 a2 a1 ...` programs at 02 a2 a1, below the write floor. The plain synthetic
    image is zero there, so it is given code-like bytes."""
    landing = 0x020000 | APP_A >> 8
    image = bytearray(BASE)
    image[landing - landing % 256 : landing - landing % 256 + 256] = b"\xa5" * 256
    at = layout.TRAILER_CRC_AT
    image[at : at + 4] = crc32_boot(bytes(image[:at])).to_bytes(4, "big")
    good = tmp_path / "good.bin"
    good.write_bytes(bytes(image))
    chip = damaged(APP_A, base=bytes(image))
    clean = held(chip)
    assert run(good, clean, "--write", "--held") == 0
    first = next(i for i, e in enumerate(clean.bus.log, 1) if e[0] == "W" and e[2][:2] == b"\x10\x02")
    device = held(chip, [BusFault(first, "repeated", 1)])
    assert run(good, device, "--write", "--held") == 0
    assert "STRAY WRITE" in capsys.readouterr().out
    assert device.memory == bytes(image) and device.resets == 1
