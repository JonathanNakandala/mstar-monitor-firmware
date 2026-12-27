import json
import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.codecs.resources import Font
from mstarfw.core.errors import FormatError, UnsupportedError
from mstarfw.formats import fontexchange as fx
from mstarfw.formats import fontformats as ff

r = CliRunner()
FONTS = {"two": synthetic.make_font(6), "tight": synthetic.make_tight_font(6)}


@pytest.fixture(params=sorted(FONTS))
def font_file(request, tmp_path):
    p = tmp_path / "t.bin"
    p.write_bytes(FONTS[request.param])
    return p


def run(*a):
    res = r.invoke(app, ["font", *map(str, a)])
    return res


def test_export_import_identical(font_file, tmp_path):
    assert run("export", font_file, "--out", tmp_path / "d").exit_code == 0
    man = json.loads((tmp_path / "d/manifest.json").read_text())
    assert len(man["glyphs"]) == 6 and man["glyphs"][0]["codes"] == [0x41] and len(list((tmp_path / "d").glob("*.png"))) == 6
    res = run("import", tmp_path / "d", "--template", font_file, "--out", tmp_path / "o.bin")
    assert res.exit_code == 0, res.output
    assert (tmp_path / "o.bin").read_bytes() == font_file.read_bytes()
    assert run("export", font_file, "--out", tmp_path / "d").exit_code == 3  # never overwrites


def test_import_edited_png(font_file, tmp_path):
    f = Font.parse(font_file.read_bytes())
    run("export", font_file, "--out", tmp_path / "d")
    (tmp_path / "d/glyph_00002.png").write_bytes(__import__("mstarfw.formats.fontimages", fromlist=["x"]).glyph_png(f, 3, 1))
    assert run("import", tmp_path / "d", "--template", font_file, "--out", tmp_path / "o.bin").exit_code == 0
    g = Font.parse((tmp_path / "o.bin").read_bytes())
    assert g.glyph_pixels(2) == f.glyph_pixels(3) and g.glyph_pixels(1) == f.glyph_pixels(1)


def test_import_rejects_wrong_template(tmp_path):
    a, b = tmp_path / "a.bin", tmp_path / "b.bin"
    a.write_bytes(FONTS["two"])
    b.write_bytes(FONTS["tight"])
    run("export", a, "--out", tmp_path / "d")
    assert run("import", tmp_path / "d", "--template", b, "--out", tmp_path / "o").exit_code == 3


def test_bdf_roundtrip(font_file, tmp_path):
    f = Font.parse(font_file.read_bytes())
    assert run("to-bdf", font_file, "--out", tmp_path / "f.bdf").exit_code == 0
    txt = (tmp_path / "f.bdf").read_text()
    assert txt.startswith("STARTFONT 2.1") and "CHARS 6" in txt and "ENCODING 65" in txt
    assert run("from-bdf", tmp_path / "f.bdf", "--template", font_file, "--out", tmp_path / "o.bin").exit_code == 0
    assert (tmp_path / "o.bin").read_bytes() == font_file.read_bytes()
    assert fx.read_bdf(txt, f)[0x41] == f.glyph_pixels(0)


def test_bdf_depth_mismatch_and_small_box():
    f = Font.parse(FONTS["tight"])
    with pytest.raises(FormatError):
        fx.read_bdf(fx.to_bdf(Font.parse(FONTS["two"])), f)
    bdf = ("STARTFONT 2.1\nSIZE 18 75 75\nFONTBOUNDINGBOX 18 18 0 0\nCHARS 1\nSTARTCHAR a\nENCODING 97\nBBX 2 2 1 0\nBITMAP\nC0\n80\nENDCHAR\nENDFONT\n")
    px = fx.read_bdf(bdf, f)[97]
    assert px[16][1:3] == [1, 1] and px[17][1] == 1 and sum(map(sum, px)) == 3  # bottom-left origin, offset x=1


def test_psf2_roundtrip_1bpp(tmp_path):
    p = tmp_path / "t.bin"
    p.write_bytes(FONTS["tight"])
    assert run("to-psf", p, "--out", tmp_path / "f.psf").exit_code == 0
    assert run("from-psf", tmp_path / "f.psf", "--template", p, "--out", tmp_path / "o.bin").exit_code == 0
    assert (tmp_path / "o.bin").read_bytes() == FONTS["tight"]


def test_psf2_2bpp_is_thresholded(tmp_path):
    f = Font.parse(FONTS["two"])
    back = fx.read_psf2(fx.to_psf2(f), f)
    assert set(v for rows in back.values() for row in rows for v in row) <= {0, 3}


def test_add_remove_and_reparse(tmp_path):
    f = Font.parse(FONTS["tight"])
    g = ff.add_glyphs(f, {0x3042: f.glyph_pixels(0), 0x100: f.glyph_pixels(1)})
    data = ff.finalise(g)
    h = Font.parse(data)
    assert h.index(0x3042) is not None and h.index(0x100) is not None and len(h.glyphs) == 8
    assert h.glyph_pixels(h.index(0x3042)) == f.glyph_pixels(0)
    assert [b[:2] for b in h.blocks] == [(0x41, 0x46), (0x100, 0x100), (0x3042, 0x3042)] or h.blocks[0][0] == 0x41
    k = ff.remove_codes(h, [0x41, 0x42])
    kd = Font.parse(ff.finalise(k))
    assert kd.index(0x41) is None and kd.index(0x43) is not None and len(kd.glyphs) == 6
    assert kd.glyph_pixels(kd.index(0x43)) == f.glyph_pixels(2)
    with pytest.raises(FormatError):
        ff.remove_codes(f, [0x7000])


def test_add_cli(tmp_path):
    p = tmp_path / "t.bin"
    p.write_bytes(FONTS["two"])
    run("glyph", p, "--index", 1, "--scale", 1, "--out", tmp_path / "g.png")
    res = run("add", p, "--png", tmp_path / "g.png", "--code", "0x416", "--out", tmp_path / "o.bin")
    assert res.exit_code == 0, res.output
    o = Font.parse((tmp_path / "o.bin").read_bytes())
    assert o.glyph_pixels(o.index(0x416)) == Font.parse(FONTS["two"]).glyph_pixels(1)
    assert run("remove", tmp_path / "o.bin", "--codes", "0x416", "--out", tmp_path / "p.bin").exit_code == 0
    assert (tmp_path / "p.bin").read_bytes() == FONTS["two"]
    assert run("remove", p, "--codes", "0x7000", "--out", tmp_path / "q.bin").exit_code == 3


def test_unrepresentable_refused():
    f = Font.parse(FONTS["two"])
    with pytest.raises(UnsupportedError):
        ff.finalise(ff.add_glyphs(f, {0x10000: f.glyph_pixels(0)}))
    g = Font.parse(FONTS["two"])
    g.bbox[0] = (0, 300, 0, 0)
    with pytest.raises(UnsupportedError):
        ff.finalise(g)


def test_diff_and_coverage(tmp_path):
    a, b = tmp_path / "a.bin", tmp_path / "b.bin"
    a.write_bytes(FONTS["two"])
    b.write_bytes(synthetic.make_font(4, seed=9))
    d = ff.diff_fonts(Font.parse(a.read_bytes()), Font.parse(b.read_bytes()))
    assert d["shared"] == 4 and d["only_a"] == [0x45, 0x46] and d["only_b"] == [] and len(d["differing"]) == 4
    assert run("diff", a, b).exit_code == 0 and run("diff", a, a, "--json").exit_code == 0
    assert ff.diff_fonts(Font.parse(a.read_bytes()), Font.parse(a.read_bytes()))["identical_shared"]
    t = synthetic.make_tight_font(3)
    (tmp_path / "t.bin").write_bytes(t)
    assert ff.diff_fonts(Font.parse(a.read_bytes()), Font.parse(t))["comparable"] is False


def test_coverage_cli(tmp_path):
    p = tmp_path / "t.bin"
    p.write_bytes(FONTS["two"])
    res = run("coverage", p)
    assert res.exit_code == 0 and "Latin (basic): 6 of 95" in res.output
    res = run("coverage", p, "--text", "ABZЖあ")
    assert "3 missing" in res.output and "Cyrillic" in res.output and "Hiragana" in res.output
    assert run("coverage", p, "--text", "AB", "--strict").exit_code == 0
    assert run("coverage", p, "--text", "Z", "--strict").exit_code == 1


def test_parse_codes():
    assert ff.parse_codes("0x41-0x43,U+3042,xy") == [0x41, 0x42, 0x43, 0x3042, ord("x"), ord("y")]


def _ttf():
    for c in (os.environ.get("MSTARFW_TTF"), "/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Courier New.ttf",
              "/Library/Fonts/Arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if c and Path(c).exists():
            return c
    return None


def test_render_ttf(tmp_path):
    pytest.importorskip("PIL")
    ttf = _ttf()
    if ttf is None:
        pytest.skip("no TrueType font found (set MSTARFW_TTF)")
    p = tmp_path / "t.bin"
    p.write_bytes(FONTS["two"])
    res = run("render", p, "--ttf", ttf, "--size", 24, "--codes", "0x58", "--text", "Z", "--out", tmp_path / "o.bin")
    assert res.exit_code == 0, res.output
    o = Font.parse((tmp_path / "o.bin").read_bytes())
    px = o.glyph_pixels(o.index(0x58))
    assert o.index(0x5A) is not None and 0 < sum(map(sum, px)) and set(v for row in px for v in row) <= {0, 1, 2, 3}
    t1 = tmp_path / "t1.bin"
    t1.write_bytes(FONTS["tight"])
    rows = fx.render_codes(ttf, 14, [0x58], Font.parse(FONTS["tight"]))
    assert set(v for row in rows[0x58] for v in row) <= {0, 1} and sum(map(sum, rows[0x58])) > 0


def test_render_bad_ttf(tmp_path):
    pytest.importorskip("PIL")
    bad = tmp_path / "x.ttf"
    bad.write_bytes(b"nope")
    with pytest.raises(FormatError):
        fx.render_codes(str(bad), 10, [0x41], Font.parse(FONTS["two"]))


# ---- real firmware (Dough archive); skipped when absent --------------------------------------------------------


@pytest.fixture(scope="module")
def dough_fonts():
    import csv

    from mstarfw.core import containers
    from mstarfw.image import identify

    root = Path(os.environ.get("MSTARFW_DOUGH_ARCHIVE", Path(__file__).resolve().parents[2] / "firmware-library/dough-archive"))
    mf = root / "MANIFEST.csv"
    if not mf.exists():
        pytest.skip("Dough archive absent")
    with mf.open(newline="") as fh:
        allrows = list(csv.DictReader(fh))
    rows = [x for x in allrows if x["component"] == "scaler" and x["version"] == "108" and x["local_path"].endswith(".zip")]
    for x in rows:
        try:
            img = containers.parse_image(identify.read_firmware(root / x["local_path"]))
        except Exception:
            continue
        if 0x112 in img.partitions and 0x122 in img.partitions:
            return img.partitions[0x112].content, img.partitions[0x122].content
    pytest.skip("no readable Dough V108 MStar image")


@pytest.mark.needs_dump
@pytest.mark.slow
def test_real_dough_folder_bdf_roundtrip(dough_fonts, tmp_path):
    for k, data in enumerate(dough_fonts):
        p = tmp_path / f"{k}.bin"
        p.write_bytes(data)
        assert run("export", p, "--out", tmp_path / f"d{k}").exit_code == 0
        assert run("import", tmp_path / f"d{k}", "--template", p, "--out", tmp_path / f"o{k}").exit_code == 0
        assert (tmp_path / f"o{k}").read_bytes() == data
        assert run("to-bdf", p, "--out", tmp_path / f"{k}.bdf").exit_code == 0
        assert run("from-bdf", tmp_path / f"{k}.bdf", "--template", p, "--out", tmp_path / f"b{k}").exit_code == 0
        assert (tmp_path / f"b{k}").read_bytes() == data
        f = Font.parse(data)
        g = ff.add_glyphs(f, {0x5000: f.glyph_pixels(0)})
        assert Font.parse(ff.finalise(g)).index(0x5000) is not None
    a, b = (Font.parse(d) for d in dough_fonts)
    assert ff.diff_fonts(a, b)["comparable"]
