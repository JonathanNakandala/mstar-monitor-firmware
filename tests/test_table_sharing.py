"""The grid of shared picture tables: its letters, and that the committed picture is the one drawn."""

import importlib.util
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gen_table_sharing", REPO / "scripts" / "gen_table_sharing.py")
sharing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sharing)


def test_letters_name_versions_the_most_common_first():
    assert sharing.letters(["x", "y", None, "y", "z"]) == ["B", "A", "", "A", "C"]


def test_a_missing_or_flat_table_is_not_found(tmp_path):
    (tmp_path / "tables").mkdir()
    for name, values in (("one", [1, 2]), ("grid", [[1, 2], [3, 4]]), ("flat", [1, 1, 1])):
        (tmp_path / "tables" / f"{name}.json").write_text(json.dumps({"values": values}))
    assert sharing.version(tmp_path, ["one", "grid"])
    assert sharing.version(tmp_path, ["one", "absent"]) is None
    assert sharing.version(tmp_path, ["flat"]) is None


def test_the_data_fits_and_the_picture_is_the_committed_one(monkeypatch, tmp_path):
    data = json.loads(sharing.DATA.read_text())
    assert list(data["rows"]) == [row for row, _ in sharing.ROWS]
    assert all(len(cells) == len(data["monitors"]) for cells in data["rows"].values())
    assert sharing.main(["--check"]) == 0
    data["rows"]["Overdrive"][0] = "B"
    changed = tmp_path / "changed.json"
    changed.write_text(json.dumps(data))
    monkeypatch.setattr(sharing, "DATA", changed)
    assert sharing.main(["--check"]) == 1


def test_a_picture_of_other_files_leaves_the_kept_data_alone(monkeypatch, tmp_path):
    kept, committed, out = sharing.DATA.read_bytes(), sharing.PICTURE.read_bytes(), tmp_path / "new" / "mine.svg"
    asked = []
    monkeypatch.setattr(sharing, "collect", lambda sources: asked.extend(sources) or {"monitors": ["Mine"], "rows": {"Overdrive": ["A"]}})
    assert sharing.main(["--collect", "Mine=FILE", "--out", str(out)]) == 0
    assert asked == ["Mine=FILE"] and "Mine" in out.read_text()
    assert (sharing.DATA.read_bytes(), sharing.PICTURE.read_bytes()) == (kept, committed)
    with pytest.raises(SystemExit):
        sharing.main(["--out", str(out)])
