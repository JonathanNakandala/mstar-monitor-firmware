"""The function reference matches its data, lists every api.toml entry, and lists nothing protected."""

import re
import shutil
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import gen_function_reference as gen  # noqa: E402

PAGES = [gen.INDEX, f"{gen.FOLDER}/checked.md", *(f"{gen.FOLDER}/{p}.md" for p in gen.PAGES)]
READS = (gen.FUNCTIONS, gen.TABLE, gen.API, gen.NOTES, gen.FLAGS, gen.DOMAINS, gen.PROSE, *PAGES)


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    for name in READS:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / name, tmp_path / name)
    for folder in ("examples", "compiler/patchkit/examples", "compiler/patchkit/menu"):
        shutil.copytree(REPO / folder, tmp_path / folder, dirs_exist_ok=True)
    return tmp_path


def text(*names: str) -> str:
    return "".join((REPO / p).read_text(encoding="utf-8") for p in (names or PAGES))


def test_committed_pages_match() -> None:
    assert gen.main(["--check"]) == 0


def test_a_new_name_makes_the_pages_stale(copy: Path) -> None:
    assert gen.main(["--root", str(copy), "--check"]) == 0
    table = copy / gen.TABLE
    table.write_text(table.read_text(encoding="utf-8").replace("stock_popcount8\t", "stock_count_ones\t"), encoding="utf-8")
    assert gen.main(["--root", str(copy), "--check"]) == 1


def test_every_api_entry_is_on_the_checked_page() -> None:
    api = tomllib.loads((REPO / gen.API).read_text(encoding="utf-8"))
    page = text(f"{gen.FOLDER}/checked.md")
    for e in api["function"]:
        assert f"### stock_{e['name']}\n" in page
    for e in api["data"]:
        assert f"`stock_{e['name']}`" in page


def test_addresses_are_unique_and_inside_the_program() -> None:
    api = tomllib.loads((REPO / gen.API).read_text(encoding="utf-8"))
    low, high = api["image"]["base"], api["image"]["base"] + api["image"]["size"]
    rows = [int(a, 16) for p in gen.PAGES for a in re.findall(r"^\| `(0x[0-9a-f]+)` ", text(f"{gen.FOLDER}/{p}.md"), re.M)]
    rows += [e["address"] for e in api["function"]]
    assert len(rows) > 2000
    assert len(rows) == len(set(rows))
    assert all(low <= a < high for a in rows)


def test_nothing_protected_is_listed() -> None:
    protected, _ = gen.protected_ranges(REPO)
    assert protected
    closed = {int(r["address"], 16) for r in gen.tsv(REPO / gen.FLAGS) if r["flag"] != "input-precaution"}
    listed = {int(a, 16) for p in PAGES[1:] for a in re.findall(r"(?:^\| |^)`(0x2[0-9a-f]+|0x3[0-7][0-9a-f]+)`", text(p), re.M)}
    assert closed and listed
    assert not closed & listed
    assert not [a for a in listed if gen.overlaps(a, 1, protected)]
    names = re.findall(r"`(stock_\w+)`", text(*PAGES[1:]))
    assert not [n for n in names if gen.gen_stock.BARRED.search(n)]


@pytest.mark.parametrize("flag", ["copy-protection-call", "closed-bank"])
def test_a_flagged_function_leaves_the_pages(copy: Path, flag: str) -> None:
    with (copy / gen.FLAGS).open("a", encoding="utf-8") as f:
        f.write(f"0x244421\t{flag}\n")  # popcount8, listed otherwise
    assert not [r for r in gen.load(copy)["rest"] if r["at"] == 0x244421]


def test_a_protected_api_entry_is_refused(copy: Path) -> None:
    with (copy / gen.FLAGS).open("a", encoding="utf-8") as f:
        f.write("0x298a93\tcopy-protection-use\n")  # window_show
    with pytest.raises(SystemExit, match="protected"):
        gen.load(copy)


def test_a_vendor_style_name_is_refused(copy: Path) -> None:
    table = copy / gen.TABLE
    table.write_text(table.read_text(encoding="utf-8").replace("stock_popcount8\t", "stock_MDrv_Thing\t"), encoding="utf-8")
    with pytest.raises(SystemExit, match="chip maker"):
        gen.load(copy)
