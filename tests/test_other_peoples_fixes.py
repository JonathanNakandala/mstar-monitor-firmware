"""examples/other-peoples-fixes: what it says about a missing or a wrong file. Nothing here can reach a monitor.

The test with a file needs the emulator, `EMU_BIN` if it is not in the usual place.
"""
import importlib.util
import os
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
EMU = Path(os.environ.get("EMU_BIN") or REPO / "emulator-rs/target/release/emu")
LG = REPO / "firmware-library/lg-27gl850-first-2mb.bin"

spec = importlib.util.spec_from_file_location("other_fixes_check", REPO / "examples/other-peoples-fixes/check.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


def test_missing_things_are_named(tmp_path, capsys, monkeypatch):
    for file, message in ((tmp_path / "none.bin", "(FILE, the firmware). Where to get one: docs/firmware-files.md"),
                          (__file__, "(the emulator, --emu or EMU_BIN). How to build it: docs/setup.md")):
        monkeypatch.setattr("sys.argv", ["check.py", "lg", str(file), "--emu", str(tmp_path / "emu")])
        with pytest.raises(SystemExit):
            check.main()
        assert message in capsys.readouterr().err


@pytest.mark.skipif(not EMU.is_file(), reason="needs the emulator")
@pytest.mark.parametrize("monitor", check.NEEDED)
def test_a_wrong_file_is_named_before_a_missing_compiler(tmp_path, monkeypatch, monitor):
    other = tmp_path / "other.bin"
    other.write_bytes(bytes(1 << 24))
    monkeypatch.setattr("sys.argv", ["check.py", monitor, str(other), "--emu", str(EMU), "--tools", str(tmp_path)])
    with pytest.raises(SystemExit) as stop:
        check.main()
    assert "other.bin is no firmware that the emulator knows" in str(stop.value) and check.NEEDED[monitor][1] in str(stop.value)


@pytest.mark.skipif(not (EMU.is_file() and LG.is_file()), reason="needs the emulator and the LG 27GL850's file")
def test_the_lg_file_that_stops_before_its_main_loop_is_accepted(tmp_path):
    check.Bench(LG, None, EMU, tmp_path).fits("lg")
    with pytest.raises(SystemExit, match="is for another monitor: lg-27gl850"):
        check.Bench(LG, None, EMU, tmp_path).fits("dough")


def test_the_boards_exist():
    for board, _ in check.NEEDED.values():
        assert (REPO / f"emulator-rs/data/boards/{board}.json").is_file()
