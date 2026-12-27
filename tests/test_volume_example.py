"""examples/volume in the emulator. Nothing here can reach a monitor.

The emulator tests need the compiler, the emulator and a dump of a Dell UP2718Q or Dell's update file, and are skipped without
them. `AEON_LLVM_BIN`, `EMU_BIN` and `MSTAR_FIRMWARE_LIBRARY` say where these are, if not in the usual place.
"""
import contextlib
import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TOOLS = Path(os.environ.get("AEON_LLVM_BIN") or REPO / "toolchain-work/llvm-build/bin")
EMU = Path(os.environ.get("EMU_BIN") or REPO / "emulator-rs/target/release/emu")
LIBRARY = Path(os.environ.get("MSTAR_FIRMWARE_LIBRARY") or REPO / "firmware-library")
DUMP = LIBRARY / "UP2718Q-full-1.bin"
UPDATE = next((p for p in (LIBRARY / "up2718q.dat", *LIBRARY.glob("mstar/mst9u4/dell-up2718q/dell-up2718q_M2T102_update-image_*"))
               if p.is_file()), LIBRARY / "up2718q.dat")
FIRMWARE = DUMP if DUMP.is_file() else UPDATE

spec = importlib.util.spec_from_file_location("volume_check", REPO / "examples/volume/check.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

compiler = pytest.mark.skipif(not all((TOOLS / name).is_file() for name in ("clang", "ld.lld", "llvm-nm")),
                              reason="needs the AEON compiler")
emulator = pytest.mark.skipif(not (EMU.is_file() and FIRMWARE.is_file()), reason="needs the emulator and a file of the Dell")
both_files = pytest.mark.skipif(not (DUMP.is_file() and UPDATE.is_file()), reason="needs a Dell dump and Dell's update file")

STORED = bytes.fromhex("4c5614eb")  # mark, 20 dB, check byte
SILENT = 1023 / 8
SOUNDING = {"Computer connected, 4K", "Signal back", "Change to 1080p", "Input change to HDMI",
            "Compressed while playing", "Normal sound again", "Switched on again"}
QUIET = {"Signal lost", "Cable unplugged", "Compressed from start", "Power button: standby"}


def built(tmp_path, down=None, stored=None):
    """The change, with the stored choice replaced by `stored`."""
    code, entry = check.build(TOOLS, tmp_path, down)
    if stored is not None:
        assert code.count(STORED) == 1
        code = code.replace(STORED, stored)
    return check.changes(code, entry)


def first_sound(tmp_path, edits, file=FIRMWARE):
    """Connect a computer. Gives the levels, the loudest one, and every write to the block of sound registers."""
    with check.Monitor(EMU, file, tmp_path / "run", edits) as monitor:
        _, loudest = next(check.events(monitor))
        written = {at: (seen["writes"], seen["seq"]) for at, seen in monitor.ask("effects")["mmio"].items()
                   if at.startswith("0xa0225a")}
        return set(monitor.levels.values()), loudest, monitor.switch, written


def test_the_jump_is_written_as_the_firmware_writes_it():
    assert check.jump(check.ROUTINE + 3, check.LEVEL) == check.ROUTINE_BYTES[3:]


def test_the_warning_is_everywhere():
    for name in ("README.md", "volume.c", "check.py"):
        assert "emulator only" in (REPO / "examples/volume" / name).read_text()[:400].lower(), name


@compiler
def test_only_0_to_60_db_can_be_built(tmp_path):
    for down in (0, 60):
        assert bytes((down, 255 - down)) in check.build(TOOLS, tmp_path, down)[0]
    for down in (-1, 61, 276):
        with pytest.raises(subprocess.CalledProcessError):
            check.build(TOOLS, tmp_path, down)


@compiler
@emulator
@pytest.mark.parametrize("down", [20, 0])
def test_every_event(tmp_path, down):
    stock = check.measure(EMU, FIRMWARE, tmp_path / "stock", [])
    ours = check.measure(EMU, FIRMWARE, tmp_path / "ours", built(tmp_path, down))
    assert {row[0] for row in stock} == SOUNDING | QUIET
    for rows, expected in ((stock, 0), (ours, down)):
        for name, main, pairs, switch, loudest in rows:
            level = expected if name in SOUNDING else SILENT
            assert (main, pairs, switch) == (level, [level] * 8, name in SOUNDING), name
            assert loudest in (None, level), f"{name}: another level was set on the way"
    if down == 0:
        assert ours == stock


@compiler
@emulator
def test_the_deepest_level(tmp_path):
    assert first_sound(tmp_path, built(tmp_path, 60))[:3] == ({60}, 60, 1)


@compiler
@emulator
@pytest.mark.parametrize("stored", ["00000000", "ffffffff", "4c5714eb", "4c5614ea", "4c563dc2", "4c56c837"],
                         ids=["missing", "erased", "wrong-mark", "wrong-check", "61-db", "200-db"])
def test_a_bad_stored_choice_is_exactly_stock(tmp_path, stored):
    ours = first_sound(tmp_path, built(tmp_path, stored=bytes.fromhex(stored)))
    assert ours[3] and ours == first_sound(tmp_path, [])
    assert ours[:3] == ({0}, 0, 1)


@compiler
@emulator
@both_files
def test_dells_update_file_gives_the_same_as_a_dump(tmp_path):
    edits = built(tmp_path)
    assert first_sound(tmp_path / "update", edits, UPDATE) == first_sound(tmp_path / "dump", edits, DUMP)


@emulator
def test_another_program_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(check, "CODE_SHA256", "0" * 64)
    with pytest.raises(SystemExit, match="another version of the UP2718Q's program(.|\n)*Nothing was changed"):
        with check.Monitor(EMU, FIRMWARE, tmp_path / "run", []):
            pass


@emulator
def test_a_wrong_file_is_named_before_a_missing_compiler(tmp_path, monkeypatch):
    other = tmp_path / "other.bin"
    other.write_bytes(bytes(1 << 24))
    monkeypatch.setattr("sys.argv", ["check.py", str(other), "--emu", str(EMU), "--tools", str(tmp_path)])
    with pytest.raises(SystemExit, match="other.bin does not start(.|\n)*Dell's update file for the UP2718Q, version M2T102"):
        check.main()


@emulator
def test_other_bytes_are_refused_before_any_change(tmp_path, monkeypatch):
    asked = []
    ask = check.Monitor.ask
    monkeypatch.setattr(check.Monitor, "ask", lambda self, op, **fields: (asked.append(op), ask(self, op, **fields))[1])
    good = (check.OURS, bytes(4), b"\1\2\3\4")
    for edits in ([good, (check.OURS + 16, b"\1", b"\2")], [good, (check.ROUTINE, bytes(4), bytes(4))]):
        with pytest.raises(SystemExit, match="Nothing was changed"):
            with check.Monitor(EMU, FIRMWARE, tmp_path / "run", edits):
                pass
    monkeypatch.setattr(check, "LEVEL_BYTES", bytes(6))
    with pytest.raises(SystemExit, match="Nothing was changed"):
        with check.Monitor(EMU, FIRMWARE, tmp_path / "run", [good]):
            pass
    assert "write_mem" not in asked


def test_a_missing_tool_is_named(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr("sys.argv", ["check.py", __file__, "--emu", __file__, "--tools", str(tmp_path)])
    monkeypatch.setattr(check, "Monitor", lambda *_: contextlib.nullcontext())
    with pytest.raises(SystemExit) as stop:
        check.main()
    assert stop.value.code == 2
    assert "clang is missing (the compiler, --tools or AEON_LLVM_BIN)" in capsys.readouterr().err
