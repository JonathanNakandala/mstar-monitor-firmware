"""`mstarfw osd`: surface and face basics, missing-glyph marking, CLI on the synthetic image, language-pack preview and
golden pixel digests on the real Dell and KTC images (skipped when absent)."""

import json

import pytest
from typer.testing import CliRunner

from imagelib import DELL, GP27U, KTC
from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.formats import menutext
from mstarfw.formats.osdrender import (
    Chain,
    PropFace,
    Row,
    Surface,
    TnofFace,
    contact_sheet,
    render_row,
)
from mstarfw.formats.osdsource import load_source

runner = CliRunner()


def run(*args):
    r = runner.invoke(app, [str(a) for a in args])
    return r.exit_code, r.stdout


@pytest.fixture()
def synth_chain():
    from mstarfw.codecs.resources import Font

    return Chain([TnofFace(Font.parse(synthetic.make_font(6)))])  # glyphs for U+0041..U+0046 only


def test_surface_digest_and_png_are_deterministic():
    s = Surface(5, 4)
    s.box(0, 0, 5, 4)
    t = Surface(5, 4)
    t.box(0, 0, 5, 4)
    assert s.digest() == t.digest() != Surface(5, 4).digest()
    assert s.png(2) == t.png(2) and s.png()[:8] == b"\x89PNG\r\n\x1a\n"


def test_missing_glyph_is_reported_and_drawn(synth_chain):
    surf, miss = render_row(synth_chain, Row("1", "ABZ"))
    assert miss == ["U+005A"]
    assert 4 in surf.data  # the red box
    _, ok = render_row(synth_chain, Row("1", "ABC"))
    assert ok == []


def test_newline_makes_two_lines(synth_chain):
    one, _ = render_row(synth_chain, Row("", "AB"))
    two, _ = render_row(synth_chain, Row("", "AB\nCD"))
    assert two.height > one.height


def test_prop_face_text_roundtrip_and_unknown():
    f = PropFace(menutext.PropFont(0, 0, (0,), b""))
    assert f.encode("Ab 1") == [0x0C, 0x26 + 1, 1, 3]
    assert f.encode("{glyph:0x1a5}") == [0x1A5]
    assert f.encode("中") == [-0x4E2D] and f.describe(-0x4E2D) == "U+4E2D" and f.describe(0x1A5) == "glyph 0x1a5"


def test_contact_sheet_clips_to_max_width(synth_chain):
    sheet, miss = contact_sheet(synth_chain, [Row(str(i), "ABCDEF" * 10) for i in range(3)], max_width=100)
    assert sheet.width == 100 and len(miss) == 3


def test_cli_render_synthetic(synth_file, tmp_path):
    out = tmp_path / "pics"
    code, text = run("osd", "render", synth_file, "--out-dir", out, "--json")
    assert code == 0, text
    doc = json.loads(text)
    pics = doc["data"]["pictures"]
    assert pics and all((out / p["file"]).read_bytes()[:4] == b"\x89PNG" for p in pics)
    again = runner.invoke(app, ["osd", "render", str(synth_file), "--out-dir", str(out), "--json"])
    assert again.exit_code == 3  # never overwritten
    assert f"--out-dir {out}2" in json.loads(again.stdout)["error"]["message"] and f"(and {len(pics) - 1} more)" in again.stdout
    code2, text2 = run("osd", "render", synth_file, "--out-dir", tmp_path / "pics2", "--json")
    assert [p["pixel_sha256"] for p in json.loads(text2)["data"]["pictures"]] == [p["pixel_sha256"] for p in pics]  # deterministic
    code3, _ = run("osd", "render", synth_file, "--out-dir", tmp_path / "pics3", "--per-row", "--limit", "2", "--lang", "lang0")
    assert code3 == 0 and len(list((tmp_path / "pics3").glob("*_row_*.png"))) == 2


def test_cli_preview_langpack_flags_missing(synth_file, tmp_path):
    pack = tmp_path / "pack.csv"
    pack.write_text("id,xx\n1,ABC\n2,AB中\n3,\n", encoding="utf-8")
    code, text = run("osd", "preview-langpack", synth_file, pack, "--out-dir", tmp_path / "pv", "--json")
    doc = json.loads(text)
    assert code == 1  # a finding: a character the fonts lack
    assert any(f["code"] == "missing-glyphs" and "U+4E2D" in f["message"] for f in doc["findings"])
    assert doc["data"]["pictures"][0]["rows"] == 2 and (tmp_path / "pv" / "preview_xx_sheet01.png").exists()
    good = tmp_path / "good.csv"
    good.write_text("id,xx\n1,ABC\n", encoding="utf-8")
    assert run("osd", "preview-langpack", synth_file, good, "--out-dir", tmp_path / "pv2")[0] == 0


def test_cli_unknown_language_and_no_text(synth_file, tmp_path):
    assert run("osd", "render", synth_file, "--lang", "nope", "--out-dir", tmp_path / "x")[0] == 3
    dough = tmp_path / "dough.bin"
    dough.write_bytes(synthetic.build_dough_like())
    assert run("osd", "render", dough, "--out-dir", tmp_path / "y")[0] == 3


def _digest(path, lang, n=12):
    src = load_source(path)
    rows = src.select(lang)[0].rows[:n] if lang != "ja-cjk" else [r for r in src.select("ja")[0].rows if any(ord(c) > 0x2000 for c in r.text)][:8]
    sheet, miss = contact_sheet(src.chain(rows), rows)
    return sheet.digest(), sum(map(len, miss))


GOLDEN = [
    (DELL, "en", "f17aaa7de586bfe23c8c9531309eb57c665119190d3277435196e925aec05dbd"),
    (DELL, "ja-cjk", "c3d7a57fe2794c942494fb797baac1d7ca5612bc9d2ea130af49a4f295a085b7"),
    (KTC, "col03_ko", "4e3d5c55c11f36144427d216238a3e25085724c952c0508b56451e01d2a3eaa4"),
    (GP27U, "col00_en", "8d624ac7a31092b5d83ed30543df6e4b1591854b586e1e052bf299f1fb03777d"),
]


@pytest.mark.needs_dump
@pytest.mark.parametrize("path,lang,want", GOLDEN, ids=["dell-en", "dell-ja", "ktc-ko", "gp27u-en"])
def test_golden_pixel_digest(path, lang, want):
    if not path.exists() or path.read_bytes()[:8].startswith(b"version "):
        pytest.skip(f"{path.name} absent")
    got, missing = _digest(path, lang)
    assert missing == 0
    assert got == want


@pytest.mark.needs_dump
def test_real_cli_dell_and_ktc(tmp_path):
    for path, lang in ((DELL, "de"), (KTC, "ko")):
        if not path.exists():
            pytest.skip(f"{path.name} absent")
        code, text = run("osd", "render", path, "--lang", lang, "--limit", "5", "--out-dir", tmp_path / lang, "--json")
        assert code == 0, text
        assert (tmp_path / lang).glob("*.png")
