"""api.toml: the image refusal, the rules for typed entries, and that the generated files carry what the data file says."""
import copy
import csv
import importlib.util
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"patchkit_{name}", HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


api = load("api")
data = api.load()
# unpacked by the first patch build, from the reader's dump or from the update file
APP = next((p for p in (ROOT / ".mstarfw/patchkit" / n for n in ("app.bin", "from-update/app.bin")) if p.is_file()), ROOT / ".mstarfw/patchkit/app.bin")
needs_app = pytest.mark.skipif(not APP.is_file(), reason="no program unpacked by patch.py (.mstarfw/patchkit/app.bin)")


def rows() -> dict[str, dict]:
    with (HERE / "stock/stock_up2718q.tsv").open(newline="") as f:
        return {r["name"]: r for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)}


def test_every_row_carries_image_confidence_and_evidence():
    for r in rows().values():
        assert r["image_sha256"] == api.image_sha256(data)
        assert r["confidence"] and r["evidence"]


def test_api_entries_are_what_the_generated_table_says():
    table = rows()
    for e in api.entries(data, lambda word: False):
        r = table[f"stock_{e['name']}"]
        assert int(r["address"], 16) == e["addr"] and r["confidence"] == e["conf"]


def test_names_without_an_established_signature_have_no_prototype():
    header = (HERE / "stock/stock_up2718q.h").read_text()
    bare = [n for n, r in rows().items() if r["confidence"].startswith("name-")]
    assert bare
    assert all(f"extern char {n}[];" in header for n in bare)


def test_another_image_is_refused():
    with pytest.raises(api.WrongImageError, match="refusing to link"):
        api.check_image(bytes(data["image"]["size"]), data)


@needs_app
def test_one_changed_byte_is_refused():
    image = bytearray(APP.read_bytes())
    api.check_image(bytes(image), data)
    image[-1] ^= 1
    with pytest.raises(api.WrongImageError):
        api.check_image(bytes(image), data)


def test_link_refuses_before_compiling(tmp_path):
    link = load("link")
    other = tmp_path / "other.bin"
    other.write_bytes(b"not the application")
    with pytest.raises(link.api.WrongImageError):
        link.link([tmp_path / "never_read.c"], 0x534000, tmp_path / "out", other)
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(("key", "value"), [("evidence", " "), ("confidence", "guess"), ("params", ["long x"]), ("name", "MApp_Thing")])
def test_a_typed_entry_needs_evidence_and_our_wording(key, value):
    broken = copy.deepcopy(data)
    broken["function"][1][key] = value
    with pytest.raises(SystemExit):
        api.entries(broken, lambda word: False)
