"""The tables of docs/support.md and docs/chip/instructions.md match the data, and the data matches what the tools do.

The second half needs firmware files in firmware-library/ (or the folder in MSTAR_FIRMWARE_LIBRARY) and is skipped without them.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "scripts" / "support_tables.json"
READS = ("compiler/isa/isa_facts.json", "compiler/isa/stock_census.tsv", "emulator-rs/data/isa/aeon_r2_confidence.json",
         "docs/chip/instructions.md", "docs/support.md")


def run(*args: str | Path, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(REPO / "scripts" / "gen_support_tables.py"), *map(str, args)], capture_output=True, text=True,
                          timeout=timeout)


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    for name in READS:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / name, tmp_path / name)
    shutil.copy(DATA, tmp_path / "data.json")
    return tmp_path


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def test_committed_tables_match() -> None:
    r = run("--check")
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize(("name", "old", "new"), [
    ("docs/support.md", "| Dell UP2718Q M2T102 | ok |", "| Dell UP2718Q M2T102 | fails |"),
    ("docs/chip/instructions.md", "| Core | 213 |", "| Core | 212 |"),
    ("compiler/isa/stock_census.tsv", "bt.nop\t2", "bt.nop\t3"),
    ("data.json", '"check": "ok"', '"check": "warnings"'),
    ("data.json", '   "bt.jalr",\n', ""),
])
def test_a_change_makes_the_tables_stale(copy: Path, name: str, old: str, new: str) -> None:
    args = ("--root", copy, "--data", copy / "data.json", "--check")
    assert run(*args).returncode == 0
    edit(copy / name, old, new)
    r = run(*args)
    assert r.returncode == 1 and "out of date" in r.stdout


def test_an_unknown_instruction_in_the_data_is_refused(copy: Path) -> None:
    edit(copy / "data.json", '"bt.jalr"', '"bt.jump_far"')
    r = run("--root", copy, "--data", copy / "data.json", "--check")
    assert r.returncode != 0 and "bt.jump_far" in r.stderr


def test_counts_in_the_text() -> None:
    """The sentence at the top of the instruction page gives the same numbers as the table."""
    text = (REPO / "docs/chip/instructions.md").read_text(encoding="utf-8")
    total = next(ln for ln in text.splitlines() if ln.startswith("| **All** |"))
    known, used, dell, seen_run = (c.strip(" *") for c in total.split("|")[2:6])
    head = " ".join(text.split("## By group")[0].split())
    assert f"{known} forms are known. Of these, {used} occur in" in head
    assert f"uses {dell} of them, and {seen_run} were executed" in head


def test_kept_numbers_match_the_files_here() -> None:
    folder = Path(os.environ.get("MSTAR_FIRMWARE_LIBRARY", REPO / "firmware-library"))
    sizes = {x["size"] for x in json.loads(DATA.read_text(encoding="utf-8"))["firmware"]}
    if not any(p.is_file() and p.stat().st_size in sizes for p in folder.rglob("*")):
        pytest.skip("no firmware file of the table here")
    r = run("--firmware", folder, "--quick", "--check", timeout=1200)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.slow
def test_the_emulator_runs_the_listed_instructions(tmp_path: Path) -> None:
    emu = Path(os.environ.get("EMU_BIN") or REPO / "emulator-rs/target/release/emu")
    if not emu.is_file():
        pytest.skip("the emulator is not built")
    r = run("--emulator", emu, "--work", tmp_path / "work", "--check", timeout=1200)
    assert r.returncode == 0, r.stdout + r.stderr
