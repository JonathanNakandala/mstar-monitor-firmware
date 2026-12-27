"""Discovery instead of hand-written tables: the font of each language (`font map`, `fontmap`) and the Unicode of the
KTC / GP27U menu glyphs (`cjkmap`, `cjkdiscover`). Real-image checks are skipped when the images are absent."""

import json

import pytest
from typer.testing import CliRunner

from imagelib import DELL, GP27U, KTC
from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.codecs.resources import Font
from mstarfw.formats import cjkmap, fontmap, menutext
from mstarfw.image.model import FirmwareImage

runner = CliRunner()


def run(*args):
    r = runner.invoke(app, [str(a) for a in args])
    return r.exit_code, r.stdout


# ---- A: font per language ------------------------------------------------------------------------------------


def test_synthetic_image_has_no_credible_default_font(synth):
    img = FirmwareImage.parse(synth)
    langs = fontmap.fonts_for_languages(img)
    assert all(v.tag == "[U]" for v in langs.values())  # its fonts do not draw its text: no guess
    assert fontmap.font_specs(img) == {}
    explicit = {"lang0": Font.parse(synthetic.make_font(3))}
    assert fontmap.font_specs(img, explicit) == explicit  # an explicit --font always wins


def test_font_map_cli_json_on_synthetic(synth_file):
    code, out = run("font", "map", synth_file, "--json")
    assert code == 0 or code == 1
    doc = json.loads(out)
    assert doc["command"] == "font map"


@pytest.mark.needs_dump
def test_dell_font_per_language_matches_the_firmware_rule():
    img = FirmwareImage.read(DELL)
    assert fontmap.font_sets(img) == {0: {3: "0110", 4: "0111", 5: "0112"}, 1: {3: "0120", 4: "0121", 5: "0122"}}
    m = fontmap.fonts_for_languages(img)
    assert {k: v.partition for k, v in m.items()} == {"en": "0112", "es": "0112", "fr": "0112", "de": "0112", "pt": "0112", "ru": "0112",
                                                      "zh": "0122", "ja": "0112"}
    assert all(v.tag == "[C]" for v in m.values())
    assert m["zh"].missing == "会" and m["zh"].font_set == 1 and m["en"].font_set == 0
    assert m["ja"].coverage_pct == 100.0


@pytest.mark.needs_dump
def test_cache_agrees_with_recomputation():
    """The data file is a record of discoveries, so it must equal what the image gives today (and decides nothing)."""
    cache = {f["family"]: f for f in fontmap.load_cache()["families"]}
    assert fontmap.cache_entry("dell", cache["dell"]["firmware"], FirmwareImage.read(DELL)) == cache["dell"]


@pytest.mark.needs_dump
def test_strings_check_uses_the_discovered_font_by_default(tmp_path):
    code, out = run("strings", "check", DELL, "--json")
    issues = json.loads(out)["data"]["issues"] if code in (0, 1) else []
    assert any("会" in json.dumps(i, ensure_ascii=False) for i in issues)


@pytest.mark.needs_dump
def test_font_map_other_families_report_what_exists():
    for path, what in ((KTC, "glyph-store"), (GP27U, "glyph-store")):
        code, out = run("font", "map", path, "--json")
        assert code == 0 and what in out
    code, out = run("font", "map", DELL)
    assert code == 0 and "zh" in out and "0122" in out


@pytest.mark.needs_dump
def test_osd_render_defaults_to_the_discovered_font(tmp_path):
    from mstarfw.formats.osdsource import load_source

    src = load_source(DELL)
    assert src.lang_font["zh"][0] == "0122" and src.lang_font["en"][0] == "0112"
    rows = src.select("zh")[0].rows[:5]
    assert src.chain(rows, "zh").faces[0].name == "0122"
    forced = load_source(DELL, None, ["zh=0112"])
    assert forced.chain(rows, "zh").faces[0].name == "0112"


# ---- B: Unicode of the glyph store ---------------------------------------------------------------------------


def test_cjkmap_text_and_reverse_without_an_image():
    cm = cjkmap.CjkMap({0x103: cjkmap.Entry(0x663E, "[C]", "text+visual"), 0x500: cjkmap.Entry(0x663E, "[I]", "visual")}, "x", "fingerprint")
    assert cm.text([0x103, 0x2, 0x7FF]) == "显0{glyph:0x7ff}"
    assert cm.reverse()[0x663E] == 0x103  # [C] beats [I]
    assert cm.reverse()[ord("0")] == 2  # the by-eye Latin letters stay available
    assert cm.coverage({0x103, 0x7FF, 0})["unmapped"] == 1


def test_shipped_map_is_wellformed():
    d = cjkmap.load_data()
    assert d["schema"] == cjkmap.SCHEMA and len(d["stores"]) == 2
    for s in d["stores"]:
        assert len(s["fingerprint"]) == 64 and s["map"]
        for v in list(s["map"].values()) + list(s["latin"].values()):
            assert v["conf"] in ("[C]", "[I]") and v["method"] and len(v["h"]) == 12 and 0x20 <= v["cp"] <= 0x10FFFF
        for g, v in s["unmapped"].items():
            assert v["cp"] is None and v["alts"]  # unmapped glyphs say why and keep their best candidates
        assert not set(s["map"]) & set(s["unmapped"])


@pytest.mark.needs_dump
@pytest.mark.parametrize("path,floor", [(KTC, 66.0), (GP27U, 66.0)])
def test_real_store_coverage_and_known_glyphs(path, floor):
    img = FirmwareImage.read(path)
    d = menutext.decode_tables(img.app.content)
    cm = cjkmap.for_font(d["font"])
    assert cm is not None and cm.how == "fingerprint"
    used = {g for t in d["tables"] for e in t["languages"] for s in e["glyphs"] for g in s}
    cov = cm.coverage(used)
    assert cov["percent"] >= floor and cov["confirmed"] > 150
    # 显示 (Display): glyphs 0x103 0x104 of the KTC zh column, confirmed by picture and by the Dell zh text
    if path == KTC:
        assert cm.text([0x103, 0x104]) == "显示"
    zh = next(e for t in d["tables"] for e in t["languages"] if e["index"] == 1)
    assert any("{glyph" not in s and any(ord(c) > 0x4E00 for c in s) for s in zh["unicode"])  # Unicode export works
    assert zh["strings"] != zh["unicode"] and any("{glyph" in s for s in zh["strings"])  # the token form is unchanged


@pytest.mark.needs_dump
def test_menu_export_is_unicode_and_tokens_stay_available(tmp_path):
    a, b = tmp_path / "u.csv", tmp_path / "t.csv"
    assert run("app-strings", "menu-export", KTC, "--out", a, "--column", 1, "--format", "csv")[0] == 0
    assert run("app-strings", "menu-export", KTC, "--out", b, "--column", 1, "--format", "csv", "--glyph-tokens")[0] == 0
    assert "显示" in a.read_text(encoding="utf-8") and "显示" not in b.read_text(encoding="utf-8")


@pytest.mark.needs_dump
def test_preview_langpack_draws_cjk_typed_as_unicode(tmp_path):
    cat = tmp_path / "pack.csv"
    cat.write_text("id,zh\n1,显示\n2,亮度\n", encoding="utf-8")
    out = tmp_path / "pics"
    code, text = run("osd", "preview-langpack", KTC, cat, "--out-dir", out, "--json")
    assert code == 0, text  # every character has a glyph: no red boxes
    assert not json.loads(text)["findings"] or all(f["code"] != "missing-glyphs" for f in json.loads(text)["findings"])


@pytest.mark.needs_dump
def test_cjk_map_command_reports_coverage():
    code, out = run("font", "cjk-map", KTC, "--json")
    doc = json.loads(out)
    assert code in (0, 1) and doc["data"]["total"]["percent"] >= 66.0 and doc["data"]["how"] == "fingerprint"
    code, out = run("font", "cjk-map", DELL)
    assert code == 0 and "no 12x18 glyph store" in out


def test_discovery_decision_rules():
    pytest.importorskip("numpy")
    import collections

    from mstarfw.formats import cjkdiscover as cd

    short = [(0x663E, 0.83), (0x6657, 0.75), (0x65F6, 0.7)]
    # text and picture agree: confirmed
    assert cd.decide(0, short, collections.Counter({0x663E: 2}), collections.Counter())["conf"] == "[C]"
    # the text votes for something that is not in the picture's shortlist: the vote is dropped, the clear picture stands alone
    r = cd.decide(0, short, collections.Counter({0x9999: 3}), collections.Counter())
    assert (r["cp"], r["method"]) == (0x663E, "visual")
    r = cd.decide(0, short, collections.Counter({0x6657: 1}), collections.Counter({0x65F6: 1}))
    assert r["cp"] is None  # two equally supported candidates stay unmapped
    # weak, tied picture and no text: unmapped with its candidates kept
    weak = [(0x4E00, 0.55), (0x4E8C, 0.54)]
    r = cd.decide(0, weak, collections.Counter(), collections.Counter())
    assert r["cp"] is None and r["alts"][0][0] == 0x4E00
    # clear picture and no text: inferred
    r = cd.decide(0, [(0x4E00, 0.9), (0x4E8C, 0.6)], collections.Counter(), collections.Counter())
    assert (r["cp"], r["conf"], r["method"]) == (0x4E00, "[I]", "visual")


@pytest.mark.slow
@pytest.mark.needs_dump
def test_rediscovery_reproduces_the_shipped_map(tmp_path):
    """Run the whole discovery (needs numpy, Pillow and the macOS system fonts) and compare with the shipped file."""
    pytest.importorskip("numpy")
    pytest.importorskip("PIL")
    import os

    if not os.path.exists("/System/Library/Fonts/Hiragino Sans GB.ttc"):
        pytest.skip("reference fonts absent")
    from imagelib import LG

    out = tmp_path / "m.json"
    code, text = run("font", "cjk-map", KTC, GP27U, "--discover", "--dell", DELL, "--ref-fonts", LG, "--write", out, "--json")
    assert code == 0, text
    new = {s["fingerprint"]: s for s in json.loads(out.read_text())["stores"]}
    old = {s["fingerprint"]: s for s in cjkmap.load_data()["stores"]}
    for k in new:
        agree = sum(1 for g, v in new[k]["map"].items() if old[k]["map"].get(g, {}).get("cp") == v["cp"])
        assert agree >= 0.95 * len(old[k]["map"])
