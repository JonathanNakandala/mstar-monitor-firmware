"""Menu text import for KTC / GP27U (`app-strings menu-import`): Unicode text back into the language blobs.

Round trips: an unedited export imports to the same bytes (Unicode and token form), every blob re-encodes to the same glyph
strings, an edited string reads back as typed, impossible edits are refused. Real-image tests are skipped when the images are
absent; the synthetic ones always run."""

import functools

import pytest
from typer.testing import CliRunner

from imagelib import GP27U, KTC
from mstarfw.cli import app
from mstarfw.commands import app_strings as A
from mstarfw.formats import cjkmap
from mstarfw.formats import menutext as M
from mstarfw.formats import stringformats as sf
from mstarfw.formats import tables as T
from mstarfw.image.identify import read_firmware
from test_menutext import _app

runner = CliRunner()
REAL = [pytest.param(KTC, id="ktc", marks=pytest.mark.needs_dump), pytest.param(GP27U, id="gp27u", marks=pytest.mark.needs_dump)]


@functools.lru_cache(maxsize=None)
def _application(path):
    return T.application_of(read_firmware(path))[0]


@functools.lru_cache(maxsize=None)
def _decoded(app_bytes):
    return M.decode_tables(app_bytes)


def _catalog(app_bytes, column, tokens=False):
    d = _decoded(app_bytes)
    cat, lang = None, None
    for t in d["tables"]:
        for e in t["languages"]:
            if e["index"] == column:
                lang = lang or e["language"]
                cat = cat or sf.Catalog([lang])
                for i, txt in enumerate(e["strings"] if tokens else e["unicode"]):
                    cat.set(f"{t['record_at']:x}:{i}", lang, txt)
    return cat, lang


def _apply(app_bytes, plan):
    buf = bytearray(app_bytes)
    for off, (ln, data) in plan["blobs"].items():
        buf[off:off + ln] = data
    return bytes(buf)


# ---- synthetic (always) -------------------------------------------------------------------------------------------


def test_encode_blob_pages_and_parse_back():
    strings = [[0x0C, 0x0D], [0x101, 0x102], [0x26], []]
    blob = A.encode_blob(strings)
    assert blob == bytes([0x0C, 0x0D, 0, 0xFF, 1, 1, 2, 0, 0xFF, 0, 0x26, 0, 0])
    assert M.parse_blob(blob) == strings


def test_text_to_glyphs_tokens_and_refusals():
    rev = {"A": 0x0C, "显": 0x103}
    assert A.text_to_glyphs("A显{glyph:0x2f0}", rev, 1000) == [0x0C, 0x103, 0x2F0]
    with pytest.raises(ValueError, match="U\\+0042"):
        A.text_to_glyphs("B", rev, 1000)
    with pytest.raises(ValueError, match="cannot be written"):
        A.text_to_glyphs("{glyph:0x100}", rev, 1000)  # low byte 0 is the terminator


def test_synthetic_edit_round_trip_and_limits():
    app_bytes, _ = _app()
    cat, lang = _catalog(app_bytes, 0)
    assert A.plan_menu_import(app_bytes, cat, 0)["blobs"] == {}  # unedited: nothing to write
    key = cat.keys[0]
    assert cat.get(key, lang) == "AB"
    cat.set(key, lang, "BA")
    plan = A.plan_menu_import(app_bytes, cat, 0)
    assert plan["changed"] == 1 and not plan["problems"]
    new = _apply(app_bytes, plan)
    assert len(new) == len(app_bytes) and new != app_bytes
    assert _catalog(new, 0)[0].get(key, lang) == "BA"
    cat.set(key, lang, "BAAAAAAAAAAAAAAAAAAAA")  # the blob cannot grow
    assert "slot holds" in A.plan_menu_import(app_bytes, cat, 0)["problems"][0]
    cat.set(key, lang, "é€")  # the euro sign has no glyph
    assert "no glyph" in A.plan_menu_import(app_bytes, cat, 0)["problems"][0]
    cat.set(key, lang, None)
    cat.set("ffff:9", lang, "x")
    assert "no such string" in A.plan_menu_import(app_bytes, cat, 0)["problems"][0]


def test_cli_writes_new_file_never_overwrites(tmp_path):
    app_bytes, _ = _app()
    src = tmp_path / "app.bin"
    src.write_bytes(app_bytes + b"\0" * (0x100000 - len(app_bytes)))
    cat, lang = _catalog(app_bytes, 0)
    cat.set(cat.keys[0], lang, "BA")
    f = tmp_path / "c.json"
    f.write_text(sf.dumps(cat, "json"), encoding="utf-8")
    out = tmp_path / "new.bin"
    r = runner.invoke(app, ["app-strings", "menu-import", str(src), str(f), "--column", "0", "--out", str(out)])
    assert r.exit_code == 0, r.output
    assert out.exists() and out.read_bytes() != src.read_bytes()
    r = runner.invoke(app, ["app-strings", "menu-import", str(src), str(f), "--column", "0", "--out", str(out)])
    assert r.exit_code != 0 and out.exists()


def test_refine_file_is_small_and_well_formed():
    doc = A._refine_data()
    assert doc["schema"] == "mstarfw.cjkrefine/1"
    for st in doc["stores"]:
        assert len(st["fingerprint"]) == 64 and len(st["map"]) < 50
        assert st["precision"]["agree"] == st["precision"]["tested"]  # replay on mapped glyphs: no disagreement
        for v in st["map"].values():
            assert v["conf"] == "[I]" and 0x2E80 <= v["cp"] < 0xA000


# ---- real images ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("path", REAL)
def test_every_blob_reencodes_to_the_same_glyph_strings(path):
    d = _decoded(_application(path))
    n = same = 0
    for t in d["tables"]:
        for e in t["languages"]:
            data = A.encode_blob(e["glyphs"])
            assert M.parse_blob(data) == e["glyphs"]
            assert len(data) <= e["length"] and len(data) > 0
            n += 1
            same += len(data) == e["length"]
    assert n > 20  # many blobs are byte-identical in length; the rest differ only in redundant escape bytes


@pytest.mark.parametrize("path", REAL)
@pytest.mark.parametrize("column", [0, 1, 2, 3, 4])
@pytest.mark.parametrize("tokens", [False, True])
def test_unedited_export_imports_to_identical_bytes(path, column, tokens):
    a = _application(path)
    cat, _ = _catalog(a, column, tokens)
    if cat is None:
        pytest.skip("no such column")
    plan = A.plan_menu_import(a, cat, column)
    assert plan["problems"] == [] and plan["blobs"] == {}
    assert _apply(a, plan) == a


@pytest.mark.parametrize("path", REAL)
def test_edited_menu_strings_read_back_as_typed(path):
    a = _application(path)
    cat, lang = _catalog(a, 1)  # zh-Hans
    d = _decoded(a)
    fwd, rev = A.glyph_maps(d["font"])
    # shorter strings built from characters the map can write; swap two fully mapped strings of one table
    full = [k for k in cat.keys if "{glyph" not in cat.get(k, lang) and len(cat.get(k, lang)) >= 2]
    assert len(full) > 10
    k1, k2 = full[0], next(k for k in full[1:] if k.split(":")[0] == full[0].split(":")[0] and cat.get(k, lang) != cat.get(full[0], lang))
    t1, t2 = cat.get(k1, lang), cat.get(k2, lang)
    cat.set(k1, lang, t2[:2])
    cat.set(k2, lang, t1[:2])
    plan = A.plan_menu_import(a, cat, 1)
    assert plan["problems"] == [] and plan["changed"] == 2
    new = _apply(a, plan)
    assert len(new) == len(a)
    diff = [i for i in range(len(a)) if a[i] != new[i]]
    blob = next(iter(plan["blobs"]))
    ln = plan["blobs"][blob][0]
    assert diff and blob <= diff[0] and diff[-1] < blob + ln  # only that blob changed
    again, _ = _catalog(new, 1)
    assert again.get(k1, lang) == t2[:2] and again.get(k2, lang) == t1[:2]
    rest = [k for k in cat.keys if k not in (k1, k2)]
    assert {k: again.get(k, lang) for k in rest} == {k: cat.get(k, lang) for k in rest}
    # other columns untouched: their glyph strings are the same
    other_before = [e["glyphs"] for t in d["tables"] for e in t["languages"] if e["index"] != 1]
    other_after = [e["glyphs"] for t in M.decode_tables(new)["tables"] for e in t["languages"] if e["index"] != 1]
    assert other_before == other_after


@pytest.mark.parametrize("path", REAL)
def test_unmapped_character_and_growth_are_refused(path):
    a = _application(path)
    cat, lang = _catalog(a, 1)
    k = cat.keys[0]
    cat.set(k, lang, "☃")
    assert "no glyph" in A.plan_menu_import(a, cat, 1)["problems"][0]
    cat.set(k, lang, "显示" * 400)
    assert "slot holds" in A.plan_menu_import(a, cat, 1)["problems"][0]


@pytest.mark.parametrize("path", REAL)
def test_character_map_agrees_with_the_decoder(path):
    a = _application(path)
    d = _decoded(a)
    fwd, rev = A.glyph_maps(d["font"])
    cm = cjkmap.for_font(d["font"])
    for g, c in list(fwd.items())[:400]:
        if g in cm.entries:
            assert cm.char(g) == c
    assert all(fwd[rev[c]] == c for c in rev)  # reverse is a right inverse
