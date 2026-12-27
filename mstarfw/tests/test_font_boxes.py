"""Glyph boxes: fonts that store only the rows inside each box, and the box a changed or new glyph gets. Made-up fonts only."""

import json

import pytest
from typer.testing import CliRunner

from mstarfw.cli import app
from mstarfw.codecs.resources import Font
from mstarfw.core.errors import FormatError
from mstarfw.formats import fontexchange as fx
from mstarfw.formats import fontformats as ff
from mstarfw.formats.fontimages import glyph_png

W, H, RB = 16, 12, 4  # 2 bpp: 4 bytes a row


def drawing(left, width, top, height, level=3):
    return [[level if left <= x < left + width and top <= y < top + height else 0 for x in range(W)] for y in range(H)]


def row_bytes(row):
    return sum(v << (2 * (W - 1 - x)) for x, v in enumerate(row)).to_bytes(RB, "big")


def font(inks, boxes, comp):
    """A font whose glyph i is a filled block `inks[i]` (None: empty) with box `boxes[i]`, codes from 0x20."""
    cells = [drawing(*i) if i else drawing(0, 0, 0, 0) for i in inks]
    stored = [b"".join(row_bytes(r) for r in (c[b[2] : b[2] + b[3]] if comp else c)) for c, b in zip(cells, boxes)]
    n = len(inks)
    header = (0x466F4E74, 2, n, W, H, 1, comp, 0, 0, 1, RB * H, 0, 0)
    return Font(header, bytes(0x80 - 0x34), list(boxes), [(0x20, 0x20 + n - 1, 0)], stored).serialise(), cells


INKS = [None, (3, 2, 4, 5), (1, 9, 2, 8), (5, 4, 6, 1)]
# the ways of the makers: Dell the exact ink; KTC full rows, exact width; LG and Samsung white space on every side
EXACT = [(0, 5, 3, 1)] + INKS[1:]
KTC = [(0, 7, 0, H), (3, 2, 0, H), (1, 9, 0, H), (5, 4, 0, H)]
WHITE = [(0, 7, 1, 10), (2, 4, 1, 10), (0, 11, 1, 10), (4, 6, 1, 10)]
UNEVEN = [(0, 7, 3, 1), (3, 2, 4, 5), (1, 9, 2, 8), (5, 4, 6, 3)]
r = CliRunner()


@pytest.mark.parametrize("boxes", [KTC, WHITE, UNEVEN], ids=["full rows", "white space", "uneven"])
def test_only_the_rows_of_the_box_are_stored(boxes):
    data, cells = font(INKS, boxes, 1)
    f = Font.parse(data)
    assert f.boxed and f.serialise() == data
    assert [len(g) for g in f.glyphs] == [RB * b[3] for b in boxes]
    assert [f.glyph_pixels(i) for i in range(4)] == cells


def test_a_store_that_does_not_follow_from_the_boxes_keeps_one_size_for_all():
    data, _ = font(INKS, [(0, 7, 0, H)] * 4, 1)
    f = Font.parse(data)
    f.bbox = [(0, 7, 0, H - 1)] * 4
    g = Font.parse(f.serialise())
    assert not g.boxed and g.stride == RB * H


NEW = (6, 7, 3, 6)


@pytest.mark.parametrize("comp, boxes, old, want", [
    (0, EXACT, 1, NEW), (0, EXACT, None, NEW),
    (1, KTC, 1, (6, 7, 0, H)), (1, KTC, None, (6, 7, 0, H)),
    (1, WHITE, 1, (5, 9, 1, 10)), (1, WHITE, None, (5, 9, 1, 10)),
    (1, UNEVEN, 1, (6, 7, 3, 6)),
])
def test_a_new_drawing_gets_the_box_of_its_ink_in_the_font_s_manner(comp, boxes, old, want):
    f = Font.parse(font(INKS, boxes, comp)[0])
    code = 0x3042 if old is None else 0x20 + old
    g = Font.parse(ff.finalise(ff.add_glyphs(f, {code: drawing(*NEW)})))
    i = g.index(code)
    assert g.bbox[i] == want and g.glyph_pixels(i) == drawing(*NEW)
    for c in range(0x20, 0x24):  # the others are as they were
        if c != code:
            assert g.glyph_pixels(g.index(c)) == f.glyph_pixels(c - 0x20) and g.bbox[g.index(c)] == boxes[c - 0x20]


@pytest.mark.parametrize("comp, boxes", [(0, EXACT), (1, KTC), (1, WHITE)])
def test_an_empty_drawing_keeps_a_width(comp, boxes):
    f = Font.parse(font(INKS, boxes, comp)[0])
    g = Font.parse(ff.finalise(ff.add_glyphs(f, {0xA0: drawing(0, 0, 0, 0), 0x22: drawing(0, 0, 0, 0)})))
    assert g.bbox[g.index(0xA0)] == boxes[0] and g.bbox[g.index(0x22)] == boxes[2]


@pytest.fixture(params=[(0, EXACT), (1, WHITE)], ids=["whole cells", "rows of the box"])
def files(request, tmp_path):
    comp, boxes = request.param
    p, other, png = tmp_path / "f.bin", tmp_path / "new.bin", tmp_path / "g.png"
    p.write_bytes(font(INKS, boxes, comp)[0])
    other.write_bytes(font([NEW], [NEW], 0)[0])
    png.write_bytes(glyph_png(Font.parse(other.read_bytes()), 0))
    return p, png, tmp_path / "o.bin", NEW if comp == 0 else (5, 9, 1, 10)


def run(*a):
    res = r.invoke(app, ["font", *map(str, a)])
    assert res.exit_code == 0, res.output
    return res


def test_set_glyph_add_and_import_write_the_box(files, tmp_path):
    p, png, out, want = files
    run("set-glyph", p, "--png", png, "--index", 1, "--out", out)
    assert Font.parse(out.read_bytes()).bbox[1] == want
    run("add", p, "--png", png, "--code", "0x416", "--out", tmp_path / "a.bin")
    a = Font.parse((tmp_path / "a.bin").read_bytes())
    assert a.bbox[a.index(0x416)] == want
    run("export", p, "--out", tmp_path / "d")
    (tmp_path / "d/glyph_00001.png").write_bytes(png.read_bytes())
    run("import", tmp_path / "d", "--template", p, "--out", tmp_path / "i.bin")
    assert (tmp_path / "i.bin").read_bytes() == out.read_bytes()


def test_a_box_set_by_hand_counts_and_may_not_cut_ink(files, tmp_path):
    p, png, _, _ = files
    boxed = Font.parse(p.read_bytes()).boxed
    run("export", p, "--out", tmp_path / "d")
    (tmp_path / "d/glyph_00001.png").write_bytes(png.read_bytes())
    m = tmp_path / "d/manifest.json"
    man = json.loads(m.read_text())
    man["glyphs"][1]["bbox"] = [6, 8, 2, 9]
    m.write_text(json.dumps(man))
    run("import", tmp_path / "d", "--template", p, "--out", tmp_path / "i.bin")
    f = Font.parse((tmp_path / "i.bin").read_bytes())
    assert f.bbox[1] == (6, 8, 2, 9) and f.glyph_pixels(1) == drawing(*NEW)
    for bad, refused in (([6, 7, 4, 3], boxed), ([6, 11, 3, 6], True)):
        man["glyphs"][1]["bbox"] = bad
        m.write_text(json.dumps(man))
        if refused:
            with pytest.raises(FormatError):
                ff.import_dir(tmp_path / "d", Font.parse(p.read_bytes()))


@pytest.mark.parametrize("comp, boxes", [(0, EXACT), (1, WHITE), (1, UNEVEN)])
def test_bdf_there_and_back_is_the_same_file(comp, boxes):
    data, _ = font(INKS, boxes, comp)
    f = Font.parse(data)
    assert ff.finalise(ff.apply_codes(f, fx.read_bdf(fx.to_bdf(f), f))) == data


def test_info_says_that_glyphs_differ_in_size(files):
    p = files[0]
    boxed = Font.parse(p.read_bytes()).boxed
    assert ("only the rows inside its box" in run("info", p).output) == boxed
    assert json.loads(run("info", p, "--json").output)["data"]["rows_of_box_only"] is boxed
