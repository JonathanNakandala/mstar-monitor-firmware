"""examples/script-the-emulator. Nothing here can reach a monitor.

The tests with firmware need the emulator and update files or a dump, and are skipped without them. `EMU_BIN` and
`MSTAR_FIRMWARE_LIBRARY` say where these are, if not in the usual place.
"""
import importlib.util
import os
import struct
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "examples/script-the-emulator/script.py"
EMU = Path(os.environ.get("EMU_BIN") or REPO / "emulator-rs/target/release/emu")
LIBRARY = Path(os.environ.get("MSTAR_FIRMWARE_LIBRARY", REPO / "firmware-library"))
SORTED = "mstar/mst9u4/"

spec = importlib.util.spec_from_file_location("script_the_emulator", SCRIPT)
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)

built = pytest.mark.skipif(not EMU.is_file(), reason="needs the emulator")
# file, a button that opens something, brightness read back after setting 40
WORKING = {
    "Dell update file": (SORTED + "dell-up2718q/dell-up2718q_M2T102_update-image_*", "menu", 40),
    "Dell dump": ("UP2718Q-full-1.bin", "menu", 40),
    "UP3218K": (SORTED + "dell-up3218k/*_M2T204_update-image_*", "menu", 40),
    "Dough": (SORTED + "dough-spectrum-one/*_es07d03-107_update-image_*", "code_f7", 40),
    "KTC": (SORTED + "ktc-m27p20p/*_update-image_*", "exit", 39),
}


def firmware(pattern: str) -> Path:
    found = sorted((LIBRARY / pattern).parent.glob(Path(pattern).name))
    if not found:
        pytest.skip(f"no file {Path(pattern).name} here")
    return found[0]


def run(*args: object, **more: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(SCRIPT), *map(str, args)], capture_output=True, text=True, timeout=300, **more)


def program(folder: Path, text: str) -> Path:
    """A stand-in for the emulator."""
    if sys.platform == "win32":
        pytest.skip("the stand-in is a shell script")
    path = folder / "emu"
    path.write_text("#!/bin/sh\n" + text, encoding="utf-8")
    path.chmod(0o755)
    return path


def size(png: Path) -> tuple[int, int]:
    data = png.read_bytes()
    assert data.startswith(b"\x89PNG")
    return struct.unpack(">II", data[16:24])


@built
@pytest.mark.parametrize("name", WORKING)
def test_button_picture_and_brightness(name: str, tmp_path: Path) -> None:
    pattern, button, read_back = WORKING[name]
    file = firmware(pattern)
    with script.Emulator(EMU, tmp_path) as monitor:
        monitor.load(file)
        monitor.connect()
        monitor.wait(30_000)
        before = monitor.picture("before.png")
        assert size(tmp_path / "before.png") == ((monitor.box["width"], monitor.box["height"]) if monitor.box else (1, 1))
        assert monitor.picture() == before
        assert script.menu_button(monitor) == button
        assert monitor.picture() == before, "looking for the button must leave the monitor as it was"
        monitor.press(button)
        assert monitor.picture("menu.png") != before
        assert min(size(tmp_path / "menu.png")) > 20
        box = monitor.box
        assert size(tmp_path / "menu.png") == (box["width"], box["height"])
        assert 0 <= box["x"] <= 3840 - box["width"] and 0 <= box["y"] <= 2160 - box["height"]
        first, highest = monitor.setting(script.BRIGHTNESS)
        monitor.change_setting(script.BRIGHTNESS, 40)
        assert first != read_back and monitor.setting(script.BRIGHTNESS) == (read_back, highest)
        with pytest.raises(script.EmulatorError, match="no key"):
            monitor.press("no such button")
        assert monitor.stop() == 0


@built
def test_the_program_itself(tmp_path: Path) -> None:
    file = firmware(WORKING["Dell update file"][0])
    result = run(file, "--emu", EMU, "--folder", tmp_path, "--brightness", 55)
    assert result.returncode == 0, result.stdout + result.stderr
    lines = result.stdout.splitlines()
    assert lines[1:3] == ["Button menu: the picture changed", "On the screen: 507 x 64 pixels at 3223, 2024"]
    assert lines[-3:] == ["Brightness: 75 of 100", "Set to 55, read back: 55 of 100", "Emulator ended with status 0"]
    assert (tmp_path / "before.png").is_file() and (tmp_path / "menu.png").is_file()


@built
def test_a_part_that_a_monitor_cannot_do_is_said(tmp_path: Path) -> None:
    result = run(firmware(SORTED + "samsung-odyssey-g5-lc34g55t/*_1012.1_update-image_*"), "--emu", EMU, "--folder", tmp_path)
    assert result.returncode == 1 and result.stdout.count("Not done. ") == 2
    assert "Emulator ended with status 0" in result.stdout and not result.stderr


@built
def test_a_wrong_file(tmp_path: Path) -> None:
    result = run(REPO / "README.md", "--emu", EMU, "--folder", tmp_path)
    assert result.returncode == 1 and "docs/start-with-your-monitor.md" in result.stderr
    assert "Traceback" not in result.stderr and len(result.stderr.splitlines()) == 1


def test_missing_files_name_the_page_that_helps(tmp_path: Path) -> None:
    emu = program(tmp_path, "cat > /dev/null\n")
    for args, page in (((REPO / "README.md", "--emu", tmp_path / "none"), "docs/setup.md"),
                       ((tmp_path / "none", "--emu", emu), "docs/firmware-files.md")):
        result = run(*args, "--folder", tmp_path / "out")
        assert result.returncode == 1 and page in result.stderr and "Traceback" not in result.stderr
        assert (REPO / page).is_file()


def test_an_emulator_that_hangs_is_stopped(tmp_path: Path) -> None:
    start = time.monotonic()
    with script.Emulator(program(tmp_path, "exec sleep 60\n"), tmp_path / "out", limit=1) as monitor:
        with pytest.raises(script.EmulatorError, match="no answer within 1 seconds"):
            monitor.wait(1)
        assert monitor.process.wait(timeout=10) != 0
    assert time.monotonic() - start < 30


def test_an_emulator_that_ends_early_is_quoted(tmp_path: Path) -> None:
    with script.Emulator(program(tmp_path, "echo out of paper >&2\n"), tmp_path / "out") as monitor:
        with pytest.raises(script.EmulatorError, match="ended without an answer. It said: out of paper"):
            monitor.wait(1)
