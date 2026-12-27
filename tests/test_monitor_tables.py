"""The tables of docs/monitors/compared.md, edids.md and docs/chip/overdrive.md match scripts/monitor_tables.json, and the
kept values match what the tools read.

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
DATA = REPO / "scripts" / "monitor_tables.json"
PAGES = ("docs/monitors/compared.md", "docs/monitors/edids.md", "docs/chip/overdrive.md")


def run(*args: str | Path, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(REPO / "scripts" / "gen_monitor_tables.py"), *map(str, args)], capture_output=True,
                          text=True, timeout=timeout)


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    for name in PAGES:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / name, tmp_path / name)
    shutil.copy(DATA, tmp_path / "data.json")
    return tmp_path


def test_committed_tables_match() -> None:
    r = run("--check")
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize(("name", "old", "new"), [
    ("docs/monitors/compared.md", "| 32x18 (576 zones) |", "| 32x18 (577 zones) |"),
    ("docs/monitors/edids.md", "48 to 160 Hz", "48 to 165 Hz"),
    ("docs/chip/overdrive.md", "**its own**", "same as the Dell UP2718Q"),
    ("data.json", '"codes": 36', '"codes": 37'),
])
def test_a_change_makes_the_tables_stale(copy: Path, name: str, old: str, new: str) -> None:
    args = ("--root", copy, "--data", copy / "data.json", "--check")
    assert run(*args).returncode == 0
    path = copy / name
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    r = run(*args)
    assert r.returncode == 1 and "out of date" in r.stdout


def test_an_unknown_monitor_key_is_refused(tmp_path: Path) -> None:
    r = run("--file", f"no-such-monitor={tmp_path / 'x'}", "--check")
    assert r.returncode != 0 and "no-such-monitor" in r.stderr


def test_no_serial_number_or_date_is_kept() -> None:
    kept = json.dumps([m["measured"] for m in json.loads(DATA.read_text(encoding="utf-8"))["monitors"]]).lower()
    assert not [word for word in ("serial", "week", "year") if word in kept]


def test_kept_values_match_the_files_here(tmp_path: Path) -> None:
    folder = Path(os.environ.get("MSTAR_FIRMWARE_LIBRARY", REPO / "firmware-library"))
    data = json.loads(DATA.read_text(encoding="utf-8"))
    sizes = {m["size"] for m in data["monitors"] if m["sha256"]}
    if not any(p.is_file() and p.stat().st_size in sizes for p in folder.rglob("*")):
        pytest.skip("no firmware file of the table here")
    r = run("--firmware", folder, "--check", timeout=1700)
    assert r.returncode == 0, r.stdout + r.stderr
