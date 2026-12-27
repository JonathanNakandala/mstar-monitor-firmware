"""recover_ddc.py's per-command stray guard, against a fake chip that receives wrong addresses and
opcodes. Synthetic images only, no hardware."""

import json
import sys
from pathlib import Path

import pytest

from fwtool.hdmi import recover as recover_ddc
from fwtool.hdmi import recover_core as core
from fwtool.fake import ChipBridge
from fwtool import layout
from fwtool.flash import FlashError, Grant

sys.path.insert(0, str(Path(__file__).parent))
from repair_faults import Wrong, lost_a2, to  # noqa: E402
from test_recover_ddc import (  # noqa: E402
    APP_A, BASE, MENU, QUIET, SECTOR, FakeDevice, damaged, held, run)

# Normally refused: loader, PM code (not carried by dumps), trailer.
LOADER, PM, TRAILER = 0x0, 0x12000, 0x2C2000


class Chip(Wrong, ChipBridge):
    pass


def erases(dev) -> list[int]:
    """Sectors erased (Wrong and ChipBridge share the `ops` list)."""
    return [op[1] for op in dev.bus.chip.ops if isinstance(op, tuple) and op[0] == "erase"]


def device(chip=None, wrong=None):
    return held(damaged(APP_A) if chip is None else chip, chip_factory=Chip, wrong=wrong or {})


@pytest.fixture
def target(tmp_path):
    path = tmp_path / "good.bin"
    path.write_bytes(BASE)
    return path


def state_of(target) -> dict:
    return json.loads(target.with_name("good.bin.recover.json").read_text())


def block_erase(at):
    """The 4 KB erase arrives as a 64 KB erase of the block at `at`."""
    return lambda c: b"\xd8" + at.to_bytes(3, "big") if c[0] == 0x20 else c


@pytest.mark.parametrize("victim", [LOADER, PM, TRAILER, MENU])
def test_a_stray_erase_is_seen_and_written_back_first(target, capsys, victim):
    dev = device(wrong={1: to(victim)})
    assert run(target, dev, "--write", "--held") == 0
    assert dev.memory == BASE and dev.resets == 1
    assert erases(dev)[:3] == [victim, victim, APP_A]  # stray, its write-back, then the plan again
    out = capsys.readouterr().out
    assert f"STRAY WRITE: sector {victim:#08x}" in out
    assert out.index("STRAY WRITE") < out.index("Checking the whole chip")
    assert ("normally refused" in out) is (victim != MENU)
    assert state_of(target) == {**state_of(target), "plan": [], "baseline": False}


def test_a_64k_erase_of_a_boot_block_is_all_written_back(target):
    dev = device(wrong={1: block_erase(LOADER)})
    assert run(target, dev, "--write", "--held") == 0
    assert dev.memory == BASE and dev.resets == 1


@pytest.mark.parametrize("command", [2, 9])
def test_a_program_that_lost_a2_is_seen(target, capsys, command):
    dev = device(wrong={command: lost_a2})
    assert run(target, dev, "--write", "--held") == 0
    assert dev.memory == BASE and dev.resets == 1


def test_damage_the_guard_does_not_look_for_is_put_back_by_the_final_check(target, capsys):
    """A refused sector that changes where no single wrong byte of the command points: the final
    compare finds it, and it was equal before the first erase."""

    class Elsewhere(ChipBridge):
        done = False

        def _erase(self, sector, half):
            super()._erase(sector, half)
            if not self.done:
                self.done = True
                self.memory[TRAILER + 0x800] ^= 0xFF

    dev = held(damaged(APP_A), chip_factory=Elsewhere)
    assert run(target, dev, "--write", "--held") == 0
    out = capsys.readouterr().out
    assert "STRAY WRITE" not in out and "normally refused" in out
    assert dev.memory == BASE and dev.resets == 1


@pytest.mark.parametrize("held_again", [True, False])
def test_a_run_cut_during_the_write_back_is_finished_by_the_next(target, capsys, held_again):
    """Power or link lost while the loader sector is being written back: the next run, which finds
    a refused sector differing, may still write it because the state file has the baseline."""

    class Dies(Chip):
        def _erase(self, sector, half):
            super()._erase(sector, half)
            if sector == LOADER and self.sent > 1:
                raise KeyboardInterrupt

    dev = held(damaged(APP_A), chip_factory=Dies, wrong={1: to(LOADER)})
    assert run(target, dev, "--write", "--held") == 130
    assert dev.resets == 0 and state_of(target)["baseline"]
    assert state_of(target)["plan"][:2] == [LOADER, APP_A]
    assert dev.memory[:SECTOR] != BASE[:SECTOR]

    look = held(dev.memory)
    assert run(target, look, "--held") == 2 and erases(look) == []  # still a dry run by default
    assert look.memory == dev.memory and state_of(target)["baseline"]

    # Caught at startup when not held: the verified list is dropped, the baseline is not.
    again = FakeDevice(dev.memory, silent=0 if held_again else 14)
    assert run(target, again, "--write", *(["--held"] if held_again else [])) == 0
    assert again.memory == BASE and again.resets == 1


def test_a_refused_difference_without_a_baseline_is_still_refused(target, capsys):
    target.with_name("good.bin.recover.json").write_text(
        json.dumps({"target": core.sha256(BASE), "plan": [], "verified": []}))
    dev = device(damaged(LOADER, APP_A))
    assert run(target, dev, "--write", "--held") == 1
    assert "nothing may be written" in capsys.readouterr().out and erases(dev) == []


def test_strays_without_end_stop_the_run(target, capsys):
    dev = device()
    dev.bus.chip.always = lambda c: to(LOADER)(c) if c[0] == 0x20 else c
    assert run(target, dev, "--write", "--held") == 1
    assert "NOT reset" in capsys.readouterr().out and dev.resets == 0
    assert state_of(target)["baseline"]


def test_the_permission_reaches_erase_and_program_and_only_its_sector():
    flash = recover_ddc.RecoveryFlash(recover_ddc.LinuxBus(held(BASE)), **QUIET)
    flash.prepare_write()
    for refused in (lambda: flash.erase_sector(LOADER), lambda: flash.program_page(LOADER, b"\0")):
        with pytest.raises(FlashError, match="refusing"):
            refused()
    flash.grant = Grant(BASE, frozenset({LOADER}))
    with pytest.raises(FlashError, match="not the backup"):
        flash.program_page(LOADER, bytes([BASE[LOADER] ^ 1]))
    with pytest.raises(FlashError, match="not a sector under repair"):
        flash.erase_sector(PM)
    flash.erase_sector(LOADER)
    flash.program_page(LOADER, BASE[: layout.PAGE])
    assert flash.read(LOADER, layout.PAGE) == BASE[: layout.PAGE]


@pytest.mark.slow
@pytest.mark.parametrize("wrong", [to(LOADER), to(PM), to(TRAILER), lost_a2, block_erase(PM - 0x2000)],
                         ids=["loader", "pm", "trailer", "lost_a2", "64k"])
def test_a_wrong_command_anywhere_never_resets_a_differing_chip(target, wrong):
    clean = device()
    assert run(target, clean, "--write", "--held") == 0
    for number in range(1, clean.bus.chip.sent + 1):
        target.with_name("good.bin.recover.json").write_text(
            json.dumps({"target": core.sha256(BASE), "plan": [], "verified": []}))
        dev = device(wrong={number: wrong})
        code = run(target, dev, "--write", "--held")
        if code == 0 or dev.resets:
            assert dev.memory == BASE, number
        assert code == 0, number
