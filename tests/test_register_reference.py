"""The register reference matches its data; wrong data is refused; it agrees with the emulator's register tables."""

import json
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import gen_register_reference as gen  # noqa: E402

PAGES = [gen.INDEX, *(f"{gen.FOLDER}/{p}.md" for p in gen.PAGES)]
READS = (gen.DATA, gen.BANKS, gen.REFUSED, *PAGES)
BOARDS = "emulator-rs/data/boards"


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    for name in READS:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / name, tmp_path / name)
    return tmp_path


def add(root: Path, row: str) -> None:
    with (root / gen.DATA).open("a", encoding="utf-8") as f:
        f.write("\n" + row + "\n")


def row(where: str, bits: str = "-", access: str = "RW", evidence: str = "code", risk: str = "none") -> str:
    return "\t".join((where, bits, access, evidence, risk, "A made-up meaning."))


def test_committed_pages_match() -> None:
    assert gen.main(["--check"]) == 0


def test_a_new_row_makes_the_pages_stale(copy: Path) -> None:
    assert gen.main(["--root", str(copy), "--check"]) == 0
    add(copy, row("0x1018f0"))
    assert gen.main(["--root", str(copy), "--check"]) == 1


@pytest.mark.parametrize(("text", "says"), [
    (row("0x101000"), "a register that"),
    (row("0x10181"), "a register that|no page has bank"),
    (row("101000"), "not a register"),
    (row("0x1018F0"), "not a register"),
    (row("0x1018f2-0x1018f0"), "ends before it starts"),
    (row("0x1018f0", bits="8"), "outside the register"),
    (row("0x1018f0", bits="low"), "not a list of numbers"),
    (row("0x1018f0", evidence="guess"), "unknown evidence"),
    (row("0x1018f0", access="X"), "unknown access"),
    (row("0x1018f0", risk="boom"), "unknown risk"),
    (row("0x103380"), "protected"),
    (row("0x1033f0-0x103410"), "protected"),
    (row("0x100544"), "protected"),
    (row("0x10054c"), "protected"),
    (row("0x100e80"), "protected"),
    (row("0x170200"), "protected"),
    (row("0x173000"), "protected"),
    (row("0x171200"), "protected"),
    (row("0x990000"), "no page has bank"),
])
def test_wrong_data_is_refused(copy: Path, text: str, says: str) -> None:
    add(copy, text)
    with pytest.raises(SystemExit, match=says):
        gen.main(["--root", str(copy), "--check"])


def test_every_refused_span_is_closed() -> None:
    spans = json.loads((REPO / gen.REFUSED).read_text(encoding="utf-8"))["spans"]
    closed = gen.refused(REPO)
    for s in spans:
        assert (int(s["start"], 16), int(s["end"], 16) - 1) in closed


def test_every_row_is_on_a_page() -> None:
    rows = gen.load(REPO)
    text = "".join((REPO / p).read_text(encoding="utf-8") for p in PAGES)
    missing = [r.where for r in rows if r.text not in text]
    assert not missing


def emulator_access() -> dict[int, set[str]]:
    """Every address of the Dell's tables with the directions they accept."""
    named = json.loads((REPO / BOARDS / "dell-up2718q.json").read_text(encoding="utf-8"))["registers"]
    found: dict[int, set[str]] = {}
    for name in [named["table"].split("data/boards/")[1], *named["extra"]]:
        for key, entry in json.loads((REPO / BOARDS / name).read_text(encoding="utf-8")).items():
            found.setdefault(int(key, 16), set()).update(entry["access"].upper())
    return found


def test_access_agrees_with_the_emulator() -> None:
    """Scaler rows are left out: every sub-bank has the same addresses, so the tables cannot tell them apart."""
    have = emulator_access()
    compared, wrong = 0, []
    for r in gen.load(REPO):
        if any(s.sub is not None for s in r.spans):
            continue
        got: set[str] = set()
        for s in r.spans:
            for n in range(s.first, s.last + 1):
                got |= have.get(gen.address(n), set())
        if not got:
            continue
        compared += 1
        if not got <= set(r.access):
            wrong.append((r.where, r.access, "".join(sorted(got))))
    assert not wrong
    assert compared > 100


def test_addresses_are_the_emulators() -> None:
    """The address on the page is the one the emulator's table uses for the same register."""
    have = emulator_access()
    for register, expected in ((0x420, 0xA0000840), (0x101000, 0xA0202000), (0x101001, 0xA0202001)):
        assert gen.address(register) == expected
        assert expected in have
