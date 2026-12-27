"""`mstarfw board check` and `board status` over the repository's own board files (no firmware is opened).

`tests/data/board_check_findings.txt` lists every finding accepted for now. A new finding fails here and so does one that
has gone away: look at it, then update the list (`mstarfw board check --json`, the `data.findings` lines).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from imagelib import REPO
from mstarfw.image import boardcheck, boardfields, boardfiles

pytestmark = pytest.mark.skipif(not (REPO / boardfiles.BOARDS_DIR).is_dir(), reason="emulator-rs/data/boards absent")
KNOWN = Path(__file__).parent / "data" / "board_check_findings.txt"


@pytest.fixture(scope="module")
def boards():
    return boardfiles.load(REPO)


def test_no_board_file_is_broken(boards):
    assert boardcheck.errors(boards) == []


def test_every_finding_is_listed(boards):
    got, known = set(boardcheck.findings(boards)), set(KNOWN.read_text(encoding="utf-8").splitlines())
    assert not got - known, "new findings:\n" + "\n".join(sorted(got - known))
    assert not known - got, "gone, remove from the list:\n" + "\n".join(sorted(known - got))


def test_levels_are_computed_and_only_the_dell_is_patchable(boards):
    levels = {row[0]: row[1] for row in boardcheck.status_rows(boards)}
    assert [n for n, level in levels.items() if level == "patchable"] == ["dell-up2718q"]
    assert levels["dough-spectrum-black"] == "-"
    # The Dough's addresses stand in its builds, one set for each firmware version.
    assert levels["dough-spectrum-one"] == levels["ktc-m27p20p"] == "interactive"
    assert levels["dell-up2718q-update"] == "interactive"
    assert not {"generic-mstar", "bare-aeon", "aeon-r2-generic"} & set(levels)


def _copy(tmp_path: Path) -> Path:
    shutil.copytree(REPO / boardfiles.BOARDS_DIR, tmp_path / boardfiles.BOARDS_DIR)
    registry = tmp_path / boardfiles.REGISTRY
    registry.parent.mkdir(parents=True)
    shutil.copy(REPO / boardfiles.REGISTRY, registry)
    return tmp_path


def test_broken_files_are_errors_and_disagreements_are_findings(tmp_path):
    repo = _copy(tmp_path)
    folder = repo / boardfiles.BOARDS_DIR
    doc = json.loads((folder / "ktc-m27p20p.json").read_text())
    doc["soc"] = "MST9U5"
    doc["registers"]["table"] = "registers/no-such.json"
    (folder / "ktc-m27p20p.json").write_text(json.dumps(doc))
    (folder / "hp-u28.json").write_text("{")
    loaded = boardfiles.load(repo)
    errors = "\n".join(boardcheck.errors(loaded))
    assert "no-such.json is missing" in errors and "hp-u28: emulator profile does not parse" in errors
    assert "ktc-m27p20p: chip differs: emulator MST9U5, mstarfw MST9U4" in boardcheck.findings(loaded)


def test_what_an_extending_board_does_not_inherit():
    """As in the emulator (`board/extends.rs`): what was found in the base's program holds only for the same program."""
    groups = {"events": [1], "stack": {"regions": []}, "pm_peer": {}, "quirks": {}}
    base = {**groups, "boot": {"reset": "0x100"}, "builds": [{"name": "b", "stack": {}, "pm_peer": {}, "quirks": {}}]}
    other = boardfiles.merge_extends({"extends": "base"}, {"base": base})
    assert other == {"boot": {"reset": "0x100"}, "builds": [{"name": "b"}]}
    same = boardfiles.merge_extends({"extends": "base", "same_program": True}, {"base": base})
    assert same == {**other, "events": [1], "stack": {"regions": []}, "builds": [{"name": "b", "stack": {}}]}
    assert boardfiles.merge_extends({"extends": "base", "stack": {"own": 1}}, {"base": base})["stack"] == {"own": 1}
    assert "stack" in {m["field"] for m in boardfields.missing()}
