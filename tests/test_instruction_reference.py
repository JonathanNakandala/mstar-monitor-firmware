"""docs/chip/instruction-reference.md matches the data, and wrong or missing data is refused."""

import json
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import gen_instruction_reference as gen  # noqa: E402

READS = ("compiler/isa/isa_facts.json", "compiler/isa/stock_census.tsv", "emulator-rs/data/isa/aeon_r2_confidence.json",
         "scripts/support_tables.json", gen.MEANINGS, gen.PAGE)

@pytest.fixture
def copy(tmp_path: Path) -> Path:
    for name in READS:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / name, tmp_path / name)
    return tmp_path


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def test_committed_page_matches() -> None:
    assert gen.main(["--check"]) == 0


@pytest.mark.parametrize(("name", "old", "new"), [
    (gen.MEANINGS, "Copy a register.", "Move a register."),
    (gen.MEANINGS, '"bn.entri" = "enter', '"bn.entri" = "leave'),
    ("compiler/isa/stock_census.tsv", "bt.nop\t2", "bt.nop\t3"),
    (gen.PAGE, 'bt.mov rD,rA</code> | 2 |', 'bt.mov rD,rA</code> | 3 |'),
])
def test_a_change_makes_the_page_stale(copy: Path, name: str, old: str, new: str) -> None:
    assert gen.main(["--root", str(copy), "--check"]) == 0
    edit(copy / name, old, new)
    assert gen.main(["--root", str(copy), "--check"]) == 1


@pytest.mark.parametrize(("name", "old", "new", "says"), [
    (gen.MEANINGS, '"bn.entri" = ', '"bn.entry" = ', "no instruction is called bn.entry"),
    (gen.MEANINGS, 'forms = ["bt.mov"]', "forms = []", "no entry for bt.mov"),
    (gen.MEANINGS, 'forms = ["bt.mov"]', 'forms = ["bt.mov", "bt.movi"]', "bt.movi has two entries"),
    (gen.MEANINGS, '"bn.entri" = "enter a function: make room on the stack"\n', "", "no entry for bn.entri"),
    ("scripts/support_tables.json", '"bt.mov",', "", "bt.mov is listed as `understood`, but the data makes it `core`"),
])
def test_wrong_data_is_refused(copy: Path, name: str, old: str, new: str, says: str) -> None:
    edit(copy / name, old, new)
    with pytest.raises(SystemExit, match=says.replace(".", r"\.")):
        gen.main(["--root", str(copy), "--check"])


def test_a_new_instruction_without_an_entry_is_refused(copy: Path) -> None:
    for name in ("compiler/isa/isa_facts.json", "emulator-rs/data/isa/aeon_r2_confidence.json"):
        data = json.loads((copy / name).read_text(encoding="utf-8"))
        new = dict(next(f for f in data["forms"] if f["mnemonic"] == "bt.mov"), mnemonic="bt.new")
        data["forms"].append(new)
        (copy / name).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(SystemExit, match="no entry for bt.new"):
        gen.main(["--root", str(copy), "--check"])
