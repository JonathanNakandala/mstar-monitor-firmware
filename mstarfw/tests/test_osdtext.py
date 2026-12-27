"""Coded OSD text and the 12x18 run-length glyphs, on synthetic bytes plus the real KTC / GP27U images when present."""

import json
import random

import pytest
from typer.testing import CliRunner

from imagelib import GP27U, KTC
from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.formats import osdtext

runner = CliRunner()


def noise(n, seed=1):
    return bytes(random.Random(seed).randrange(0x54, 256) for _ in range(n))  # no byte is a valid code


def test_auto_color_matches_the_bytes_seen_in_the_images():
    assert osdtext.encode("Auto")[:3] == bytes([0x20, 0x4E, 0x4D])
    assert osdtext.decode(bytes.fromhex("204e4d48" "22484548" "4b")) == "AutoColor"


def test_roundtrip_and_unknown_codes():
    t = "Reset Timer 6500K: ok"
    assert osdtext.decode(osdtext.encode(t.replace(": ", ":"))) == t.replace(": ", ":")
    assert osdtext.decode(b"\x0b") == "\\x0b"
    assert osdtext.code_to_char(0x0F) == " "
    with pytest.raises(ValueError):
        osdtext.encode("é")


def test_find_coded_tables_splits_on_nul_and_rejects_noise():
    words = ["AutoColor", "Pass", "Fail", "Gain", "Offset", "ColorTemp", "Burnin", "Exit", "Scaler", "Value"]
    blob = b"".join(osdtext.encode(w) + b"\0" for w in words)
    buf = noise(300) + blob + noise(300, 2)
    tabs = osdtext.find_coded_tables(buf, 40, 8)
    assert len(tabs) == 1
    assert [s.text for s in tabs[0]["strings"]] == words
    assert tabs[0]["offset"] == 300
    assert osdtext.find_coded_tables(noise(2000), 40, 8) == []


def test_glyph_rle_roundtrip_and_table_scan():
    rows = [0] * 4 + [0x1F8, 0x30C, 0x31C, 0x32C, 0x36C, 0x34C, 0x38C, 0x30C, 0x1F8] + [0] * 5
    enc = osdtext.encode_glyph(rows)
    assert osdtext.decode_glyph(enc, 0) == (rows, len(enc))
    assert osdtext.render(rows)[4] == "...######..."
    rnd = random.Random(5)
    glyphs = []
    for _ in range(45):
        g = [0] * 4 + [rnd.choice([0x1F8, 0x30C, 0x7FE, 0xC03, 0x2D2]) for _ in range(9)] + [0] * 5
        glyphs.append(g)
    table = b"".join(osdtext.encode_glyph(g) for g in glyphs)
    found = osdtext.find_glyph_table(b"\x00" * 500 + table + b"\x00" * 500, 40)  # zero fill never decodes as a glyph (random bytes often do)
    assert found is not None and found[1][:5] == glyphs[:5] and len(found[1]) >= 45


def test_solid_blocks_are_not_text_glyphs():
    solid = osdtext.encode_glyph([0xFFF] * 18)
    assert osdtext.decode_glyph(solid, 0) is None


def test_cli_app_strings_on_a_synthetic_image(tmp_path):
    img = synthetic.build_image()
    f = tmp_path / "x.bin"
    f.write_bytes(img)
    r = runner.invoke(app, ["app-strings", "list", str(f), "--json"])
    assert r.exit_code == 0, r.output
    assert json.loads(r.output)["data"]["coded_tables"] == []


@pytest.mark.needs_dump
@pytest.mark.parametrize("path", [KTC, GP27U])
def test_real_factory_table(path):
    if not path.exists():
        pytest.skip("firmware absent")
    r = runner.invoke(app, ["app-strings", "list", str(path), "--json"])
    assert r.exit_code == 0, r.output
    d = json.loads(r.output)["data"]
    assert len(d["coded_tables"]) == 1
    texts = [s["text"] for s in d["coded_tables"][0]["strings"]]
    assert "AutoColor" in texts and "ColorTemp" in texts and "6500K" in texts
    assert d["glyph_table"]["glyphs"] == 66
    assert d["identity"]["fw"]


def test_factory_glyph_order_is_ascii_and_code_to_glyph():
    assert len(osdtext.GLYPH_CHARS) == 66
    assert [osdtext.glyph_char(i) for i in (0, 1, 2, 3, 4, 13, 14, 39, 40, 65, 66)] == [" ", "-", ".", "/", "0", "9", "A", "Z", "a", "z", None]
    for ch in "AZaz09":
        code = osdtext.char_to_code(ch)
        assert osdtext.glyph_char(osdtext.code_to_glyph(code)) == ch
    assert osdtext.code_to_glyph(0x0E) is None and osdtext.code_to_glyph(0) is None
