"""User-menu text decoding (menutext) and vendor sub-command tables (matrix.vendor): synthetic images, plus the real KTC and
GP27U applications when present."""

import struct

import pytest
from typer.testing import CliRunner

from imagelib import GP27U, KTC
from mstarfw.cli import app
from mstarfw.formats import menutext as M
from mstarfw.formats import tables as T
from mstarfw.matrix import vendor as V

runner = CliRunner()


def _glyph(rows: list[int], hdr: int = 0) -> bytes:
    """One glyph record: metrics word, then (count << 12 | row) words (runs of at most 15)."""
    out = struct.pack("<H", hdr)
    i = 0
    while i < len(rows):
        n = 1
        while i + n < len(rows) and rows[i + n] == rows[i] and n < 15:
            n += 1
        out += struct.pack("<H", n << 12 | rows[i])
        i += n
    return out


def _app(n_glyphs: int = 260, langs: list[bytes] | None = None, tables: int = 1, base: int = 0x203800) -> tuple[bytes, list[bytes]]:
    """Synthetic application: glyph words W, then T1, then blobs and `tables` record arrays. `base`: its run-time address."""
    glyphs = [_glyph([(g * 37 + y) % 4000 + 1 for y in range(18)], hdr=(g % 3) << 4) for g in range(n_glyphs)]
    w = b"".join(glyphs)
    t1, pos = [], 0
    for g in glyphs:
        t1.append(pos // 2)
        pos += len(g)
    blob = b"\0" * 8 + w + b"".join(struct.pack("<H", x) for x in t1)
    langs = langs or [bytes([0x0C, 0x0D, 0, 0x26, 0]), bytes([0xFF, 1, 3, 4, 0]), bytes([0x0F, 0x10, 0]), bytes([0x1C, 0, 0x01, 0x02, 0]),
                      bytes([0x2A, 0]), bytes([0x14, 0x33, 0])]
    for _ in range(tables):
        start = len(blob)
        blobs = b"".join(langs)
        blobs += b"\0" * (-len(blobs) % 4)  # records are 4-byte aligned
        recs, off = b"", start
        for lg in langs:
            recs += struct.pack("<II", base + off, len(lg))
            off += len(lg)
        blob += blobs + recs
    return blob + b"\0" * 64, langs


def test_parse_blob_pages_and_nuls():
    assert M.parse_blob(bytes([0x0C, 0x0D, 0, 0x26, 0])) == [[0x0C, 0x0D], [0x26]]
    # 0xFF NN selects page NN (glyph 256 * NN + c), the page persists across NULs
    assert M.parse_blob(bytes([0xFF, 1, 3, 4, 0, 5, 0, 0xFF, 0, 0x0C, 0])) == [[259, 260], [261], [0x0C]]
    assert M.parse_blob(bytes([0x0C])) == [[0x0C]]  # a missing final NUL still yields the string


def test_to_text_page0_and_unknown_glyphs():
    assert M.to_text(M.parse_blob(bytes([0x0F, 0x2E, 0x38, 0x35, 0x31, 0x26, 0x3E, 0]))[0]) == "Display"
    assert M.to_text([1, 2, 3]) == " 01"
    assert M.to_text([0x103, 0x0C]) == "{glyph:0x103}A"
    assert M.to_text([0x6A], fold=True) == "a" and M.to_text([0x6A]) == "а"  # Cyrillic look-alike folded for Latin text


def test_find_prop_font_proves_the_t1_steps():
    data, _ = _app()
    f = M.find_prop_font(data, min_glyphs=200)
    assert f is not None and f.count == 260
    hdr, rows = f.glyph(5)
    assert len(rows) == 18 and rows[0] == (5 * 37) % 4000 + 1 and hdr == (5 % 3) << 4
    assert f.advance(0) == 12 and f.advance(1) == 11
    art = M.render_string(f, [1, 2])
    assert len(art) == 18 and all(len(line) == len(art[0]) for line in art)
    assert M.find_prop_font(b"\0" * 4096) is None


def test_find_language_tables_and_decode():
    data, langs = _app(tables=2)
    tabs = M.find_language_tables(data, min_languages=6)
    assert len(tabs) == 2 and all(len(t.blobs) == len(langs) for t in tabs)
    assert tabs[0].strings(data, 1) == [[259, 260]]
    d = M.decode_tables(data)
    assert d["decoded"] and len(d["tables"]) == 2 and d["glyph_count"] == 260
    assert d["tables"][0]["languages"][0]["strings"][0] == "AB"
    # position 1 carries unread glyphs: labelled as the first CJK position (zh-Hans) [I]
    assert d["tables"][0]["languages"][1]["language"] == "zh-Hans"


def test_chain_needs_contiguous_blobs_and_text_like_endings():
    data, langs = _app()
    bad = bytearray(data)
    rec_at = M.find_language_tables(data, min_languages=6)[0].record_at
    # break the contiguity of record 3: the chain is shorter than min_languages
    struct.pack_into("<I", bad, rec_at + 8 * 3, 0x203800)
    assert M.find_language_tables(bytes(bad), min_languages=6) == []
    assert M.find_language_tables(data, min_languages=7) == []


def test_latin_language_guess():
    assert M.guess_latin_language(["Entrada", "Pantalla", "Color"]) == "es"
    assert M.guess_latin_language(["Eingabe", "Anzeigen", "Farbe"]) == "de"
    assert M.guess_latin_language(["Source", "Affichage", "Couleur"]) == "fr"
    assert M.guess_latin_language(["Input", "Display", "Color"]) == "en"
    assert M.guess_latin_language(["Tulosignaalin valinta", "Kuvan asetus", "Peliasetukset"]) == "fi"


# ---- vendor sub-command tables ---------------------------------------------------------------------------


def _table(slots: set[int], length: int, default: int = 0x203A00, base: int = 0x203800) -> bytes:
    """A jump table whose targets lie inside a small application (handlers distinct per slot, `default` for the rest)."""
    return b"".join(struct.pack("<I", default if i not in slots else base + 0x100 + 4 * i) for i in range(length))


def test_jump_table_found_and_matched_with_shift():
    pad = b"\x01\x02\x03\x04" * 8
    slots = {s + 29 for s in V.MSTAR_VENDOR_SLOTS}
    data = pad + _table({0, 1, 2, 3, 4, 5, 9, 12} | slots, 237) + pad + b"\0" * 2048
    tabs = V.find_jump_tables(data)
    assert len(tabs) == 1 and tabs[0].length == 237 and tabs[0].default == 0x203A00
    rep = V.vendor_report(data)
    assert rep["mstar"]["first_slot"] == 29 and rep["mstar"]["handlers"] == 39
    assert rep["mstar"]["subcodes"] == list(V.MSTAR_VENDOR_SUBCODES) and rep["dell"] is None


def test_merged_run_of_handlers_is_not_a_vendor_table():
    # every slot a distinct handler: the "window holds only the wanted slots" rule rejects it
    data = b"".join(struct.pack("<I", 0x203800 + 4 * i) for i in range(600)) + b"\0" * 8
    data = struct.pack("<I", 0x203A00) * 40 + data
    assert V.vendor_report(data)["mstar"] is None


def test_dell_table_signature():
    data = _table(set(V.DELL_VENDOR_SUBCODES), 236) + b"\0" * 2048
    rep = V.vendor_report(data)
    assert rep["dell"] is not None and rep["dell"]["length"] == 236


def test_subcode_sets_overlap():
    c = V.compare_subcodes()
    assert 0x30 in c["both"] and 0xF0 in c["only_mstar"] and 0x02 in c["only_dell"]
    assert len(V.MSTAR_VENDOR_SUBCODES) == 39


# ---- real images -------------------------------------------------------------------------------------------


def _real_app(path):
    if not path.exists():
        pytest.skip("firmware absent")
    return T.application_of(path.read_bytes())[0]


@pytest.mark.needs_dump
def test_real_ktc_menu_languages_and_glyph_store():
    d = M.decode_tables(_real_app(KTC))
    assert d["glyph_count"] == 1068 and len(d["tables"]) == 21
    first = d["tables"][0]["languages"]
    assert [e["language"] for e in first] == ["en", "zh-Hans", "zh-Hant", "ko", "ja", "es", "fr", "de", "it"]
    assert first[0]["strings"][:3] == ["Input   ", "Display ", "Color "]
    assert first[5]["strings"][:3] == ["Entrada", "Pantalla", "Color"]
    assert first[6]["strings"][1] == "Affichage" and first[7]["strings"][1] == "Anzeigen"
    f = d["font"]
    assert (f.t1_at, f.w_at) == (0x1A1456, 0x19ABF8)
    assert f.t1[-1] * 2 + f.w_at < f.t1_at  # the word stream ends before T1


@pytest.mark.needs_dump
def test_real_gp27u_has_twelve_language_positions():
    d = M.decode_tables(_real_app(GP27U))
    assert d["glyph_count"] == 1232 and len(d["tables"]) == 16
    langs = [e["language"] for e in d["tables"][0]["languages"]]
    assert langs[:9] == ["en", "zh-Hans", "zh-Hant", "ko", "ja", "es", "fr", "de", "it"] and len(langs) == 12
    assert d["tables"][0]["languages"][11]["language"] == "fi"
    assert d["tables"][0]["languages"][5]["strings"][0] == "Selección de entrada"


@pytest.mark.needs_dump
def test_real_vendor_tables_ktc_gp27u():
    ktc, gp = V.vendor_report(_real_app(KTC)), V.vendor_report(_real_app(GP27U))
    assert ktc["mstar"]["table_at"] == 0x33C198 and ktc["mstar"]["subcodes"] == list(V.MSTAR_VENDOR_SUBCODES)
    assert gp["mstar"]["table_at"] == 0x3442C0 and gp["mstar"]["first_slot"] == 29 and gp["mstar"]["handlers"] == 39


@pytest.mark.needs_dump
def test_cli_menu_and_export(tmp_path):
    if not KTC.exists():
        pytest.skip("firmware absent")
    r = runner.invoke(app, ["app-strings", "menu", str(KTC), "--limit", "2"])
    assert r.exit_code == 0 and "21 language tables" in r.output and "Anzeigen" in r.output
    out = tmp_path / "es.po"
    r = runner.invoke(app, ["app-strings", "menu-export", str(KTC), "--out", str(out), "--column", "5", "--format", "po"])
    assert r.exit_code == 0 and "Pantalla" in out.read_text()
    assert runner.invoke(app, ["app-strings", "menu-export", str(KTC), "--out", str(out)]).exit_code == 3
    r = runner.invoke(app, ["app-strings", "menu-glyphs", str(KTC), "--table", "0", "--entry", "5", "--string", "0"])
    rows = [line for line in r.output.splitlines() if line and not line.strip("#.")]
    assert r.exit_code == 0 and len(rows) == 18 and "left out" in r.output  # 18 rows of the text, then what was not read
