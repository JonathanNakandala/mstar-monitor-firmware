"""docs/examples/find-and-fix.md and examples/brightness-limit, in the emulator. Nothing here can reach a monitor.

Most of it needs the emulator and Dell's update file (or a dump of a Dell UP2718Q), and the build also the compiler. The patch kit reads
them from firmware-library/ in this folder only. Skipped without them. `AEON_LLVM_BIN` and `EMU_BIN` say where the programs are, if not
in the usual place. About five minutes.
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
FOLDER = REPO / "examples/brightness-limit"
TOOLS = Path(os.environ.get("AEON_LLVM_BIN") or REPO / "toolchain-work/llvm-build/bin")
EMU = Path(os.environ.get("EMU_BIN") or REPO / "emulator-rs/target/release/emu")
FIRMWARE = next((p for p in (REPO / "firmware-library/UP2718Q-full-1.bin", REPO / "firmware-library/up2718q.dat") if p.is_file()), None)
PAGE = (REPO / "docs/examples/find-and-fix.md").read_text(encoding="utf-8")
SOURCE = (FOLDER / "brightness.c").read_text(encoding="utf-8")
BASE = 0x203800  # where the program lies in memory


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


compare = module("brightness_compare", FOLDER / "compare.py")
check = module("brightness_check", FOLDER / "check.py")

emulator = pytest.mark.skipif(not (EMU.is_file() and FIRMWARE), reason="needs the emulator and a file of the Dell in firmware-library/")
patchkit = pytest.mark.skipif(
    not (FIRMWARE and all((TOOLS / name).exists() for name in ("clang", "lld", "llvm-mc", "llvm-nm", "llvm-objdump"))
         and all((EMU.parent / "examples" / name).is_file() for name in ("menu_walk", "function_trace", "deflate_opt"))),
    reason="needs the AEON compiler, the emulator with its example programs and a file of the Dell in firmware-library/")


def blocks(kind):
    return re.findall(rf"```{kind}\n(.*?)```", PAGE, re.S)


def block_with(text):
    found, = (block for block in blocks("text") if text in block)
    return found


def said(*options):
    result = subprocess.run([sys.executable, FOLDER / "compare.py", FIRMWARE, "--emu", EMU, *options], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_the_page_shows_the_files():
    code = SOURCE[SOURCE.index("#include"):]
    assert code in blocks("c")
    shown, = blocks("toml")
    assert shown in (FOLDER / "patch.toml").read_text()


def test_the_numbers_in_the_text():
    ignored = [name for name, case in check.CASES.items() if case[2]]
    assert (len(check.CASES), len(ignored)) == (116, 10)
    assert "lists 116 of them" in PAGE and "The 10 that differ" in PAGE
    assert "116 messages" in (FOLDER / "README.md").read_text()
    assert 0x278E60 - BASE == 0x75660 and 0x470000 - 0x5B7C == compare.COPY
    assert (compare.MESSAGE, compare.COPY) == (0x4878E2, 0x46A484)
    assert f"{compare.COPY:#x}" in (REPO / "docs/dell-up2718q/functions/checked.md").read_text()


@emulator
def test_the_fault_and_the_watch():
    assert said() == block_with("read back")
    assert said("--watch", "300") == block_with("code from")


@emulator
def test_the_listing_is_the_firmware():
    from mstarfw.image.model import FirmwareImage

    program = FirmwareImage.parse(FIRMWARE.read_bytes()).app.content
    listing = block_with("0x00278e60")
    count = len(listing.splitlines())
    start = 0x278E60 - BASE
    decoded = subprocess.run([EMU, "decode", program[start:start + 64].hex(), "--pc", "0x278e60", "--count", str(count)],
                             capture_output=True, text=True, check=True).stdout
    assert decoded == listing


@emulator
def test_the_search_by_text():
    pytest.importorskip("mstar_native")
    refs = subprocess.run([sys.executable, "-m", "mstarfw", "code", "refs", FIRMWARE, "prot(monitor)"], capture_output=True, text=True).stdout
    function = subprocess.run([sys.executable, "-m", "mstarfw", "code", "function", FIRMWARE, "0x2781d2"], capture_output=True, text=True).stdout
    for shown, output in ((block_with("in function"), refs), (block_with("Other addresses"), function)):
        for line in shown.splitlines():
            assert line == "..." or line in output.splitlines()


def build(name, source):
    """Run the patch kit on a copy of the example with this source. Gives the report and the folder of the result."""
    work = REPO / ".mstarfw/test-brightness-limit" / name
    shutil.rmtree(work, ignore_errors=True)
    example = work / "example"
    shutil.copytree(FOLDER, example, ignore=shutil.ignore_patterns("__pycache__"))
    (example / "brightness.c").write_text(source)
    result = subprocess.run([sys.executable, "-I", REPO / "compiler/patchkit/patch.py", "--setup", "--skip-walk", "--skip-flash",
                             "--out", work / "out", example / "patch.toml"], capture_output=True, text=True,
                            env={**os.environ, "AEON_LLVM_BIN": str(TOOLS), "EMU_BIN": str(EMU)})
    assert result.returncode in (1, 3), result.stderr  # 3: the walk was left out, so the result is "incomplete"
    return json.loads((work / "out/report.json").read_text()), work / "out"


@pytest.fixture(scope="module")
def fixed():
    return build("fixed", SOURCE)


@patchkit
def test_the_report(fixed):
    report, _ = fixed
    shown = block_with('"cave_bytes"')
    vectors = report["vectors"]
    assert vectors["status"] == "pass" and not vectors["problems"]
    for key in ("vectors", "faulted_in_both", "vectors_differing"):
        assert f'  "{key}": {vectors[key]},\n' in shown
    assert f'"cave_bytes": {report["size"]["cave_bytes"]},' in shown


@patchkit
def test_dells_mistake_is_found():
    whole, half = "(m[3] << 8 | m[4]) > 100", "m[4] > 100"
    assert SOURCE.count(whole) == 1 and f"`{half}` instead of `{whole}`" in PAGE
    report, _ = build("mistake", SOURCE.replace(whole, half))
    assert report["vectors"]["status"] == "FAIL"
    assert re.findall(r'"(brightness \d+: not ignored)"', block_with('"problems"')) == report["vectors"]["problems"]


@patchkit
def test_stock_and_fixed_side_by_side(fixed, monkeypatch, capsys):
    monkeypatch.setattr(compare, "PATCH", fixed[1] / "pokes.json")
    assert compare.compare(EMU, FIRMWARE)
    assert capsys.readouterr().out == block_with("stock   fixed")


@emulator
def test_a_change_elsewhere_is_reported(monkeypatch, tmp_path, capsys):
    """The comparison must be able to fail: this patch also limits brightness 100 to 99 in the firmware's own check."""
    patch = tmp_path / "pokes.json"
    patch.write_text(json.dumps([{"addr": 0x278E70, "old": "5cec93", "new": "5cec73"}, {"addr": 0x278E76, "old": "50e064", "new": "50e063"}]))
    decoded = subprocess.run([EMU, "decode", "5cec7350e063"], capture_output=True, text=True).stdout
    assert "r7,0x63" in decoded and "r7,r0,0x63" in decoded
    monkeypatch.setattr(compare, "PATCH", patch)
    assert not compare.compare(EMU, FIRMWARE)
    assert "DIFFERENT" in capsys.readouterr().out


@emulator
def test_other_bytes_are_refused(tmp_path):
    with compare.Emulator(EMU, tmp_path) as monitor, pytest.raises(compare.EmulatorError):
        compare.start(monitor, FIRMWARE, [{"addr": 0x278E70, "old": "000000", "new": "010101"}])


def test_what_is_missing_is_named(tmp_path, monkeypatch, capsys):
    emu = tmp_path / "emu"
    for args, message in ((["none.dat", "--emu", str(emu)], "docs/setup.md"), (["none.dat", "--emu", str(emu), "--fixed"], "The fix is not built yet")):
        monkeypatch.setattr("sys.argv", ["compare.py", *args])
        monkeypatch.setattr(compare, "PATCH", tmp_path / "none.json")
        monkeypatch.setattr(compare, "FOLDER", tmp_path)
        with pytest.raises(SystemExit, match=message):
            compare.main()


def test_the_warning_is_everywhere():
    for name in ("README.md", "brightness.c", "compare.py"):
        assert "emulator only" in (FOLDER / name).read_text()[:400].lower(), name
    assert "Nothing here was written to a monitor" in PAGE
