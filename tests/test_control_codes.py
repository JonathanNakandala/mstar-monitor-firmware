"""docs/control-codes/: the data files follow the schema and the pages match them."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
FOLDER = REPO / "docs" / "control-codes"


def run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(REPO / "scripts" / "gen_control_codes.py"), "--root", str(root), *args],
                          capture_output=True, text=True, timeout=60)


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    return Path(shutil.copytree(FOLDER, tmp_path / "control-codes"))


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def test_committed_pages_match() -> None:
    r = run(FOLDER, "--check")
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("name", ["monitors/dell-up2718q.md", "index.md"])
def test_an_edited_page_is_noticed(copy: Path, name: str) -> None:
    edit(copy / name, "| `10` | Brightness", "| `10` | Loudness")
    r = run(copy, "--check")
    assert r.returncode == 1 and name in r.stdout


def test_changed_data_is_noticed_and_written(copy: Path) -> None:
    edit(copy / "data" / "dell-up2718q.toml", 'values = "25 to 100"', 'values = "20 to 100"')
    assert run(copy, "--check").returncode == 1
    assert run(copy).returncode == 0
    assert "20 to 100" in (copy / "monitors" / "dell-up2718q.md").read_text(encoding="utf-8")
    assert run(copy, "--check").returncode == 0


def test_a_page_without_data_is_noticed(copy: Path) -> None:
    (copy / "monitors" / "ghost.md").write_text("# Ghost\n", encoding="utf-8")
    r = run(copy, "--check")
    assert r.returncode == 1 and "ghost.md" in r.stderr


BAD = {
    "a key it does not know": ('danger = "care"', 'dangr = "care"', "unknown key"),
    "a word it does not know": ('read = "monitor"', 'read = "probably"', "read must be one of"),
    "a code in small letters": ('code = "0C"', 'code = "0c"', "two hexadecimal digits"),
    "codes out of order": ('code = "06"', 'code = "05"', "in order"),
    "an advertised code without a row": ("FD\"\nread_sweep", "FD D0\"\nread_sweep", "without a row: D0"),
    "a maker code without a name": ('name = "Smart HDR"\n', "", "no usual name"),
    "a sweep with a hole": ('code = "02"\nread = "emulator"', 'code = "02"\nread = "unknown"', "read_sweep"),
    "a harmful code without a reason": ("Code `0C` with a value above 2", "A colour code", "explain it"),
    "a message to paste": ("Colour settings are lost", "Send 51 84 03 08", "ready-made"),
    "a message to paste, 0x": ("Colour settings are lost", "Send 0x51, 0x84, 0x03", "ready-made"),
    "a harmful message to paste": ("All other `CC` messages", "Messages like `51 84 CC 00`", "ready-made"),
    "a missing word": ('set = "monitor"', "", "missing set"),
    "a value that is not a code": ('"FE00" =', '"off" =', "not one or two bytes"),
    "a list it cannot read": ('vcp = "02', 'vcp = "zz 02', "cannot read"),
    "evidence it does not know": ('evidence = "code"', 'evidence = "rumour"', "evidence must be one of"),
    "a wrong type": ("read_sweep = true", 'read_sweep = "yes"', "must be bool"),
}


@pytest.mark.parametrize("case", BAD)
def test_wrong_data_is_refused(copy: Path, case: str) -> None:
    old, new, message = BAD[case]
    edit(copy / "data" / "dell-up2718q.toml", old, new)
    r = run(copy)
    assert r.returncode == 2 and message in r.stderr, r.stdout + r.stderr


def test_data_without_sources_is_refused(copy: Path) -> None:
    path = copy / "data" / "_template.toml"
    edit(path, 'sources = ["Where the rows come from, and what was not checked."]', "sources = []")
    shutil.copy(path, copy / "data" / "acme-x27.toml")
    r = run(copy)
    assert r.returncode == 2 and "sources is empty" in r.stderr


def test_the_template_works(copy: Path) -> None:
    shutil.copy(copy / "data" / "_template.toml", copy / "data" / "acme-x27.toml")
    r = run(copy)
    assert r.returncode == 0, r.stderr
    assert "Maker and model" in (copy / "monitors" / "acme-x27.md").read_text(encoding="utf-8")
