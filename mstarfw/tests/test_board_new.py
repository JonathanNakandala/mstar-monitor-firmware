"""`mstarfw board new` on synthetic images: what is read, what is not, and that the drafts are read only."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from imagelib import REPO
from mstarfw import protected, protected_layout, synthetic
from mstarfw.cli import app
from mstarfw.core import containers
from mstarfw.core.errors import FormatError
from mstarfw.image import boarddraft, boardfacts, boardsafe, flashplan
from mstarfw.picture.schema import validate

MARK = b"\xa5KEYLIKE\xa5"


needs_boards = pytest.mark.skipif(not (REPO / "emulator-rs/data/boards").is_dir(), reason="emulator-rs/data/boards absent")


@pytest.fixture
def image(tmp_path, monkeypatch) -> Path:
    """A synthetic image with a marker in a protected partition and one in the standby-code area."""
    data = bytearray(synthetic.build_image())
    parsed = containers.parse_image(bytes(data))
    secure = next(e for e in parsed.entries if e.ident in boardsafe.protected_ids())
    data[secure.address : secure.address + len(MARK)] = MARK
    data[parsed.prefix - 0x100 : parsed.prefix - 0x100 + len(MARK)] = MARK
    monkeypatch.setattr(protected_layout, "layout_docs", tuple)  # conftest lists the synthetic layout: not here
    path = tmp_path / "Unknown Board.bin"
    path.write_bytes(data)
    return path


def test_protected_partitions_and_the_standby_area_are_never_read(image):
    img = boardsafe.read(image)
    assert MARK not in img.data
    why = " ".join(r["why"] for r in img.not_read)
    assert "protected id" in why and "standby code" in why
    assert img.open_parts == [] and img.known_layout == ()


def test_a_closed_partition_is_reported_once_and_by_what_it_is(image, monkeypatch):
    from mstarfw.classification import Classification

    parsed = containers.parse_image(image.read_bytes())
    e = next(x for x in parsed.entries if x.ident in boardsafe.protected_ids())
    released = Classification.__new__(Classification)
    object.__setattr__(released, "klass", "G6")
    object.__setattr__(released, "state", "general")
    record = protected.Range("t", "t", "hdcp", "partition", "flash", f"{e.ident:04x}", e.address, e.address + e.length, "test",
                             role="peripheral-firmware", classification=released)
    key = protected.Range("t", "t", "hdcp", "pm", "flash", "key-range", 0x11000, 0x11100, "test")
    layout = protected.ImageEntry("known", None, parsed.table_at, 0, ())
    monkeypatch.setattr(protected_layout, "match", lambda data: (None, [record, key], [layout]))
    img = boardsafe.read(image)
    about = [r["why"] for r in img.not_read if r["from"] == e.address]
    assert about == [f"partition {e.ident:04x}: protected id (firmware of an input chip, not opened by this command)"]
    assert "key-range: listed hdcp range of this layout" in [r["why"] for r in img.not_read] and MARK not in img.data


def test_facts_come_from_the_image(image):
    img = boardsafe.read(image)
    facts = boardfacts.collect(img)
    parsed = containers.parse_image(image.read_bytes())
    assert facts["partition_table_offset"]["value"] == parsed.table_at
    assert facts["descriptor_offset"]["value"] == parsed.descriptor_at
    assert [p["id"] for p in facts["partitions"]["value"]] == [f"{e.ident:04x}" for e in parsed.entries]
    assert facts["app_inflated_bytes"]["value"] == len(parsed.app_content)
    assert facts["fonts"]["value"] is None and "not opened" in facts["fonts"]["source"]


def edid_block(name: str, product: int) -> bytes:
    d = bytearray(128)
    d[:8], d[8:12], d[18:20] = b"\0\xff\xff\xff\xff\xff\xff\0", bytes((0x10, 0xAC, product, 0)), b"\1\3"
    d[54:72] = b"\0\0\0\xfc\0" + name.encode().ljust(13, b"\n")
    d[127] = -sum(d) % 256
    return bytes(d)


def test_the_monitor_name_is_the_program_s_own_word_before_an_edid():
    template, own = edid_block("TEMPLATE 1", 1), edid_block("OWN 27", 2)
    app = template + own + bytes(4) + own
    assert boardfacts._display(app)[1] == "OWN 27"  # the most frequent, not the first
    facts, name = boardfacts._display(app + b"(prot(monitor)type(lcd)model(M27X)cmds(01 02 03)vcp(10 12)mccs_ver(2.1))")
    assert name == "M27X" and "capability" in facts["monitor_name"]["source"]
    assert boardfacts._display(b"nothing here")[1] is None


def test_a_listed_layout_opens_the_other_partitions_but_no_protected_one(image, monkeypatch):
    monkeypatch.undo()  # back to the session's listing of the synthetic layout
    img = boardsafe.read(image)
    assert img.known_layout and img.open_parts and MARK not in img.data
    assert not {e.ident for e in img.open_parts} & boardsafe.protected_ids()
    assert boardfacts.collect(img)["fonts"]["value"]


@needs_boards
def test_drafts_are_read_only_with_everything_protected(image, tmp_path):
    out = tmp_path / "draft"
    r = CliRunner().invoke(app, ["board", "new", str(image), "--into", str(out), "--repo", str(REPO)])
    assert r.exit_code == 0, r.output
    family = json.loads((out / "unknown-board.mstarfw-profile.json").read_text())
    assert family["levels_allowed"] == ["L0"] and family["signature"]["policy"] == "read-only"
    assert not flashplan.write_capable(family)
    schema = json.loads((REPO / "mstarfw/src/mstarfw/schemas/family.schema.json").read_text())
    assert validate(family, schema) == []
    data = protected.parse(json.loads((out / "unknown-board.protected.json").read_text()))
    assert [(r.domain, r.space, r.start, r.end) for r in data.family_ranges] == [("hdcp", "flash", 0, None)]
    prof = json.loads((out / "unknown-board.json").read_text())
    assert prof["identify"]["status"] == "measured" and prof["hooks"]["status"] == "guess"
    assert all(v is None for k, v in prof["hooks"].items() if k != "status")
    assert "unknown-board" not in flashplan.profiles()
    again = CliRunner().invoke(app, ["board", "new", str(image), "--into", str(out), "--repo", str(REPO)])
    assert again.exit_code == 3 and "never overwritten" in again.output


def test_a_file_without_a_partition_table_is_refused(tmp_path):
    path = tmp_path / "zeros.bin"
    path.write_bytes(bytes(0x200000))
    with pytest.raises(FormatError, match="no MStar partition table"):
        boardsafe.read(path)
    path.write_bytes(b"PK\x03\x04" + bytes(100))
    with pytest.raises(FormatError, match="ZIP"):
        boardsafe.read(path)


@needs_boards
def test_compare_reports_each_field(image):
    img = boardsafe.read(image)
    facts = boardfacts.collect(img)
    draft = json.loads(boarddraft.drafts("x", img, facts, REPO)["x.json"])
    rows = {r[0]: r[1] for r in boarddraft.compare(draft, boarddraft.hand_written(REPO, "dell-up2718q"), img.data, img.not_read)}
    assert rows["identify.partition_table_offset"] == "same"
    assert rows["hooks.main_loop"] == "draft lacks it"
