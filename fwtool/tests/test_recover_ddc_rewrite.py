"""recover_ddc.py writes again what was being written when a run stopped (its state file, or a fwtool
session's journal with --journal), even if it reads right. Fake device only."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from fwtool.hdmi import recover_core as core  # noqa: E402
from fwtool.firmware import sha256  # noqa: E402
from test_recover_ddc import APP_A, APP_B, BASE, MENU, SECTOR, damaged, erases, held, run  # noqa: E402

LOADER = 0x0


@pytest.fixture
def target(tmp_path):
    path = tmp_path / "good.bin"
    path.write_bytes(BASE)
    return path


def state_path(target) -> Path:
    return target.with_name("good.bin.recover.json")


def cut_recovery(target, sector: int, chip: bytes):
    """A recovery that stops when `sector` is programmed and about to be read back."""
    device = held(chip)
    original = device.transfer
    state = {"programmed": False}

    def transfer(chip_address, data, read=0):
        if data[:3] == b"\x10\x02" + bytes([sector >> 16]) and data[3] == (sector >> 8 & 0xFF) + 15:
            state["programmed"] = True
        elif state["programmed"] and data[:2] == b"\x10\x03" and data[2:5] == sector.to_bytes(3, "big"):
            raise KeyboardInterrupt
        return original(chip_address, data, read)

    device.transfer = transfer
    return device


def test_recovery_writes_the_interrupted_sector_again(target):
    state_path(target).write_text(json.dumps(
        {"target": core.sha256(BASE), "plan": [APP_A], "verified": [], "writing": [APP_A]}))
    device = held(BASE)  # it reads right
    assert run(target, device, "--held") == 2 and erases(device) == []  # the dry run only shows it
    again = held(BASE)
    assert run(target, again, "--write", "--held") == 0
    assert erases(again) == [APP_A] and again.memory == BASE and again.resets == 1
    assert json.loads(state_path(target).read_text())["writing"] == []
    third = held(BASE)
    assert run(target, third, "--write", "--held") == 0 and erases(third) == []


def test_recovery_records_the_sector_before_its_erase_and_survives_a_second_cut(target):
    first = cut_recovery(target, APP_A, damaged(APP_A, APP_B))
    assert run(target, first, "--write", "--held") == 130
    assert json.loads(state_path(target).read_text())["writing"] == [APP_A]
    assert first.memory[APP_A : APP_A + SECTOR] == BASE[APP_A : APP_A + SECTOR]
    second = cut_recovery(target, APP_A, first.memory)  # cut again, during the extra rewrite
    assert run(target, second, "--write", "--held") == 130
    assert erases(second) == [APP_A]
    third = held(second.memory)
    assert run(target, third, "--write", "--held") == 0
    assert erases(third) == [APP_A, APP_B] and third.memory == BASE


def journal_file(tmp_path, **fields) -> Path:
    path = tmp_path / "journal.json"
    entry = {"backup_sha256": sha256(BASE), "target_sha256": "0" * 64, "complete": False,
             "in_progress": APP_A, **fields}
    path.write_text(json.dumps(entry))
    return path


def test_recovery_takes_the_sectors_from_a_fwtool_journal(target, tmp_path):
    journal = journal_file(tmp_path, unsettled=[MENU])
    device = held(BASE)
    assert run(target, device, "--write", "--held", "--journal", str(journal)) == 0
    assert sorted(erases(device)) == sorted([APP_A, MENU])
    assert device.memory == BASE and device.resets == 1


def test_a_finished_journal_owes_nothing(target, tmp_path):
    device = held(BASE)
    journal = journal_file(tmp_path, complete=True)
    assert run(target, device, "--write", "--held", "--journal", str(journal)) == 0
    assert erases(device) == []


def test_a_journal_of_other_images_is_not_used(target, tmp_path, capsys):
    device = held(BASE)
    journal = journal_file(tmp_path, backup_sha256="1" * 64)
    assert run(target, device, "--write", "--held", "--journal", str(journal)) == 1
    assert erases(device) == [] and "neither of its images" in capsys.readouterr().out


def test_a_refused_sector_named_by_a_journal_is_not_written_merely_for_that(target, tmp_path, capsys):
    device = held(BASE)
    journal = journal_file(tmp_path, in_progress=LOADER)
    assert run(target, device, "--write", "--held", "--journal", str(journal)) == 0
    assert erases(device) == [] and "normally refused" in capsys.readouterr().out


def test_an_interrupted_write_back_of_a_loader_sector_is_done_again(target):
    state_path(target).write_text(json.dumps(
        {"target": core.sha256(BASE), "plan": [LOADER], "verified": [], "writing": [LOADER], "baseline": True}))
    device = held(BASE)
    assert run(target, device, "--write", "--held") == 0
    assert erases(device) == [LOADER] and device.memory == BASE and device.resets == 1
