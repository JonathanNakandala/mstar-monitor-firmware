"""`mstarfw where`: query parsing, ASCII/UTF-16/menu-glyph search, address location, index lookup, report and golden output."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from imagelib import DELL, GP27U, KTC, LG
from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.core.errors import MstarfwError
from mstarfw.formats import menutext
from mstarfw.image import edit, search
from mstarfw.image.model import FirmwareImage
from mstarfw.report import validate

runner = CliRunner()


def run(*args):
    r = runner.invoke(app, [str(a) for a in args])
    return r.exit_code, r.stdout


@pytest.fixture()
def planted(tmp_path):
    """Synthetic image with an ASCII and a UTF-16LE string planted in the application (at known offsets)."""
    img = FirmwareImage.parse(synthetic.build_image())
    n = len(img.app.content)
    old_a, old_b = img.app.content[n - 64 : n - 40], img.app.content[n - 32 : n - 8]
    img = edit.patch_application(img, n - 64, b"Zebra-Marker-One\0\0\0\0\0\0\0\0", expected_old=old_a).image
    img = edit.patch_application(img, n - 32, "Quokka".encode("utf-16-le") + b"\0" * 12, expected_old=old_b).image
    p = tmp_path / "planted.bin"
    p.write_bytes(img.to_bytes())
    return p, n


def test_parse_query_kinds():
    assert search.parse_query("0x1234").kind == "address"
    assert search.parse_query("0x1234", "string").kind == "string"
    assert search.parse_query("hex:de ad BE ef").value == b"\xde\xad\xbe\xef"
    assert search.parse_query("glyph:0x12,13").value == [0x12, 13]
    assert search.parse_query("hello").kind == "string"
    for bad in ("hex:zz", "glyph:q", ""):
        with pytest.raises(MstarfwError):
            search.parse_query(bad, "auto" if not bad.startswith(("hex", "glyph")) else "auto")


def test_scan_blob_tracks_pages_and_positions():
    blob = bytes([0x0C, 0x0D, 0, 0xFF, 1, 0x05, 0x06, 0])
    a, b = search.scan_blob(blob)
    assert a == [(0x0C, 0), (0x0D, 1)] and b == [(0x105, 5), (0x106, 6)]


def test_ascii_and_utf16_found_at_planted_offsets(planted):
    path, n = planted
    img = FirmwareImage.read(path)
    rs = search.regions(img)
    h = search.search_regions(rs, search.parse_query("Zebra-Marker"))
    assert [(x.region, x.offset, x.encoding, x.runtime) for x in h] == [("app", n - 64, "ascii", n - 64 + 0x203800)]
    assert h[0].context.startswith("Zebra-Marker-One")
    h = search.search_regions(rs, search.parse_query("Quokka"))
    assert [(x.offset, x.encoding) for x in h] == [(n - 32, "utf16le")]
    assert search.search_regions(rs, search.parse_query("zebra-marker"), ignore_case=True)[0].offset == n - 64
    assert search.search_regions(rs, search.parse_query("zebra-marker")) == []
    assert search.search_regions(rs, search.parse_query("hex:" + b"Quokka".hex()), encodings=())  == []  # UTF-16 bytes differ
    assert search.search_regions(rs, search.parse_query("hex:5a656272612d4d61726b6572"))[0].offset == n - 64


def test_locate_modes(planted):
    img = FirmwareImage.read(planted[0])
    loc = search.locate(img, 0x203800 + 0x10)
    assert (loc["region"], loc["offset"], loc["label"]) == ("app", 0x10, 0x200010)
    assert search.locate(img, 0x200010, "label")["offset"] == 0x10
    assert search.locate(img, 0x10, "app")["runtime"] == 0x203810
    assert search.locate(img, 0x7FFFFFFF)["region"] is None
    assert search.locate(img, 0x10, "file")["region"] is None  # boot/PM area is not searched


def test_enclosing_function_lookup(tmp_path):
    p = tmp_path / "ix.tsv"
    p.write_text("address\tsize\tname\n0x00204800\t73\tfoo\n0x00204849\t37\tbar\n")
    ix = search.load_index(p)
    assert search.enclosing(ix, 0x204800).name == "foo" and search.enclosing(ix, 0x20484A).name == "bar"
    assert search.enclosing(ix, 0x204900) is None and search.enclosing(ix, 0x100) is None
    (tmp_path / "bad.tsv").write_text("x\ty\n")
    with pytest.raises(MstarfwError):
        search.load_index(tmp_path / "bad.tsv")


def test_cli_text_json_and_exit_codes(planted, tmp_path):
    path, n = planted
    code, text = run("where", "Zebra-Marker", path)
    assert code == 0 and "Zebra-Marker-One" in text and f"{n - 64:#x}" in text
    code, text = run("where", "Zebra-Marker", path, path, "--json")
    doc = json.loads(text)
    assert code == 0 and validate(doc) == [] and len(doc["data"]["images"]) == 2
    assert doc["data"]["images"][0]["image"] == "planted" and doc["data"]["images"][1]["image"] == "planted#2"
    code, text = run("where", "no-such-text", path)
    assert code == 1 and "no match" in text
    code, _ = run("where", "x", tmp_path / "missing.bin")
    assert code == 3
    code, _ = run("where", "x", path, "--enc", "bogus")
    assert code == 2


def test_never_searches_or_prints_protected_parts(planted):
    img = FirmwareImage.read(planted[0])
    names = {r.name for r in search.regions(img)}
    assert not names & {"part 0109", "part 010f", "part 0817", "part 0827"}


def test_golden_where_synthetic(golden, planted):
    path, _ = planted
    for q in ("Zebra-Marker", "Quokka", "hex:5a656272", "0x203810"):
        code, text = run("where", q, path)
        golden.compare(f"where/synthetic-{q.replace(':', '_')}", f"exit={code}\n{text}")
    golden.assert_ok()


# ---- real images (skipped when absent) -----------------------------------------------------------------------


def _need(p):
    if p is None or not Path(p).exists():
        pytest.skip(f"{p}: image absent")
    return FirmwareImage.read(p)


@pytest.mark.needs_dump
def test_dell_known_strings():
    img = _need(DELL)
    h = search.search_regions(search.regions(img), search.parse_query("Dell UltraSharp UP2718Q"))
    assert (h[0].region, h[0].offset, h[0].encoding) == ("app", 0x17B527, "ascii")
    assert img.app.content[0x17B527 : 0x17B527 + 11] == b"Dell UltraS"
    h = search.search_regions(search.regions(img), search.parse_query("Brightness"), ("utf16le",))
    assert ("part 0820", 0x2C60) in {(x.region, x.offset) for x in h}


@pytest.mark.needs_dump
@pytest.mark.parametrize("path,offset", [(KTC, 0x14DA7D), (GP27U, 0x155EC1)])
def test_ktc_gp27u_panel_string(path, offset):
    img = _need(path)
    h = search.search_regions(search.regions(img), search.parse_query("MST9U4_PanelCMIM236HGJ_L21"))
    assert [(x.region, x.offset) for x in h] == [("app", offset)]
    assert img.app.content[offset : offset + 10] == b"MST9U4_Pan"


@pytest.mark.needs_dump
def test_lg_panel_string():
    img = _need(LG)
    h = search.search_regions(search.regions(img), search.parse_query("MST9U4_Panel"))
    assert h[0].offset == 0x1BB692


@pytest.mark.needs_dump
@pytest.mark.parametrize("path,offset", [(KTC, 0x1A1CC7), (GP27U, 0x1AE80A)])
def test_menu_text_found_as_glyph_index(path, offset):
    img = _need(path)
    h = search.search_regions(search.regions(img), search.parse_query("Gaming Setup"))
    assert [(x.encoding, x.offset) for x in h] == [("menu", offset)]
    assert "en string 3" in h[0].detail
    first = search.scan_blob(img.app.content[offset : offset + 13])[0][0][0]
    assert menutext.PAGE0[first] == "G"  # the stored bytes are glyph indices, not ASCII
    assert img.app.content[offset : offset + 12] != b"Gaming Setup"
