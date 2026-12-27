"""Language-pack workflow: export (XLIFF/PO/CSV), `strings import` validation, coverage, one-rebuild apply."""

import json
import random

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.codecs.resources import StringContainer
from mstarfw.formats import langpack as lp
from mstarfw.image.model import FirmwareImage
from mstarfw.report import validate

runner = CliRunner()


def cli(*args):
    return runner.invoke(app, [str(a) for a in args])


def u(s):
    return (s + "\0").encode("utf-16le")


def strings_image(tmp_path, langs=None):
    langs = langs or [[u(""), u("Menu %d"), u("Brightness"), u("Exit"), u("ABC")],
                      [u(""), u("Men %d"), b"\x08\x00\x00\x00", u("Salir"), u("DEF")]]
    c = StringContainer(b"MST\0" + bytes(60), b"\0" * 12, 0, langs).serialise()
    data = synthetic.build_image({0x110: synthetic.make_font(0), 0x111: synthetic.make_font(6), 0x810: synthetic.make_bitmaps(), 0x820: c})
    p = tmp_path / "in.bin"
    p.write_bytes(data)
    return p, data


def texts(path, lang):
    img = FirmwareImage.parse(path.read_bytes())
    c = StringContainer.parse(img.part(0x820).content)
    return [c.text(lang, i) for i in range(len(c.languages[lang]))]


@pytest.mark.parametrize("fmt", ["xliff", "xliff2", "po", "csv", "tsv", "json"])
def test_export_import_no_edits_is_byte_identical(tmp_path, fmt):
    src, data = strings_image(tmp_path)
    exp = tmp_path / "exp"
    out = exp if fmt in ("xliff", "xliff2", "po") else tmp_path / f"exp.{fmt}"
    assert cli("strings", "export", src, "--format", fmt, "--out", out).exit_code == 0
    new = tmp_path / "new.bin"
    r = cli("strings", "import", src, out, "--out-image", new, "--json")
    assert r.exit_code == 0, r.stdout + r.stderr
    assert validate(json.loads(r.stdout)) == []
    assert new.read_bytes() == data


def test_multi_language_edit_applies_in_one_new_image(tmp_path):
    src, data = strings_image(tmp_path)
    f = tmp_path / "pack.csv"
    f.write_text("id,lang0,lang1\n3,Quit,Sortir\n4,,GHI\n")
    new = tmp_path / "new.bin"
    r = cli("strings", "import", src, f, "--out-image", new, "--json")
    assert r.exit_code == 0, r.stdout
    assert texts(new, 0)[3] == "Quit" and texts(new, 1)[3] == "Sortir" and texts(new, 1)[4] == "GHI" and texts(new, 0)[4] == "ABC"
    out = FirmwareImage.parse(new.read_bytes())
    assert all(out.checks().values())
    assert out.part(0x109).blob() == FirmwareImage.parse(data).part(0x109).blob()  # opaque partition untouched
    assert src.read_bytes() == data
    assert cli("strings", "import", src, f, "--out-image", new).exit_code == 3  # never overwrites


def test_po_edit_for_one_language_reports_missing_language(tmp_path):
    src, _ = strings_image(tmp_path)
    exp = tmp_path / "exp"
    cli("strings", "export", src, "--format", "po", "--out", exp)
    (exp / "lang1.po").unlink()
    po = exp / "lang0.po"
    po.write_text(po.read_text().replace('msgstr "Exit"', 'msgstr "Quit"'))
    r = cli("strings", "import", src, exp, "--dry-run", "--json")
    d = json.loads(r.stdout)
    assert d["data"]["missing_languages"] == ["lang1"] and d["data"]["cells_to_change"] == 1
    assert any(f["code"] == "missing-language" for f in d["findings"]) and r.exit_code == 0  # informational: a partial pack is normal


def test_missing_glyph_reported_before_writing_and_blocks(tmp_path):
    src, _ = strings_image(tmp_path)
    f = tmp_path / "pack.csv"
    f.write_text("id,lang0,lang1\n3,ABZ,\n")  # font 0111 has A..F only
    new = tmp_path / "new.bin"
    r = cli("strings", "import", src, f, "--out-image", new, "--font", "lang0=0111", "--json")
    d = json.loads(r.stdout)
    assert r.exit_code == 1 and not new.exists()
    assert [x["code"] for x in d["findings"]].count("glyph") == 1 and "U+005A" in json.dumps(d["findings"])
    r = cli("strings", "import", src, f, "--out-image", new, "--font", "lang0=0111", "--allow-missing-glyphs", "--json")
    assert new.exists() and texts(new, 0)[3] == "ABZ"
    assert any(x["severity"] == "warn" and x["code"] == "glyph" for x in json.loads(r.stdout)["findings"])


def test_placeholder_length_unknown_language_and_id_block(tmp_path):
    src, _ = strings_image(tmp_path)
    new = tmp_path / "new.bin"
    cases = {"placeholder": "id,lang0\n1,Menu\n", "length": "id,lang0\n3,ABCDEFGH\n", "unknown-language": "id,xx\n3,A\n", "unknown-id": "id,lang0\n99,A\n"}
    for kind, text in cases.items():
        f = tmp_path / f"{kind}.csv"
        f.write_text(text)
        args = ["strings", "import", src, f, "--out-image", new, "--json"] + (["--max-chars", "5"] if kind == "length" else [])
        r = cli(*args)
        assert r.exit_code == 1 and not new.exists(), kind
        assert kind in [x["code"] for x in json.loads(r.stdout)["findings"]], kind
    f = tmp_path / "ok.csv"
    f.write_text("id,lang0\n1,Menü %d\n")  # placeholder kept
    assert cli("strings", "import", src, f, "--out-image", new).exit_code == 0


def test_partition_budget_overflow_is_reported_before_writing(tmp_path):
    src, _ = strings_image(tmp_path)
    rnd = random.Random(1)
    big = "".join(chr(rnd.randrange(0x41, 0x5B)) for _ in range(4000))
    f = tmp_path / "big.csv"
    f.write_text(f"id,lang0\n3,{big}\n")
    new = tmp_path / "new.bin"
    r = cli("strings", "import", src, f, "--out-image", new, "--json")
    assert r.exit_code == 1 and not new.exists()
    assert any(x["code"] == "rebuild" and "slot" in x["message"] for x in json.loads(r.stdout)["findings"])


def test_signature_trailer_needs_acknowledgement(tmp_path):
    data = synthetic.build_image(signature=True)
    src = tmp_path / "s.bin"
    src.write_bytes(data)
    f = tmp_path / "p.csv"
    f.write_text("id,lang0\n3,Qq\n")
    new = tmp_path / "n.bin"
    assert cli("strings", "import", src, f, "--out-image", new).exit_code == 1 and not new.exists()
    assert cli("strings", "import", src, f, "--out-image", new, "--acknowledge-possible-signature").exit_code == 0


def test_coverage_report(tmp_path):
    src, _ = strings_image(tmp_path)
    d = json.loads(cli("strings", "coverage", src, "--font", "lang0=0111", "--json").stdout)
    rows = {r["language"]: r for r in d["data"]["coverage"]}
    assert rows["lang1"]["alias"] == 1 and rows["lang1"]["own"] == 3 and rows["lang0"]["glyph_missing_texts"] is not None
    assert rows["lang1"]["glyph_missing_texts"] is None  # no font given for it
    assert validate(d) == []


def test_placeholder_helper():
    assert lp.placeholders("a %d %1$s {0} 100%%") == lp.placeholders("%% {0} %1$s %d")
    assert lp.placeholders("a") != lp.placeholders("%s")


@pytest.mark.needs_dump
def test_export_import_every_real_image_with_string_tables_is_identical(real_image, tmp_path):
    label, data = real_image
    src = tmp_path / "in.bin"
    src.write_bytes(data)
    if not any(p.kind == "mst-strings" for p in FirmwareImage.parse(data).parts if not p.opaque):
        pytest.skip(f"{label}: no string partitions")
    for fmt in ("xliff", "po", "csv"):
        out = tmp_path / f"exp-{fmt}" if fmt != "csv" else tmp_path / "exp.csv"
        assert cli("strings", "export", src, "--format", fmt, "--out", out).exit_code == 0
        new = tmp_path / f"new-{fmt}.bin"
        r = cli("strings", "import", src, out, "--out-image", new)
        assert r.exit_code == 0, (label, fmt, r.stdout[-500:])
        assert new.read_bytes() == data, (label, fmt)


@pytest.mark.needs_dump
def test_real_dell_edit_across_languages(tmp_path):
    from imagelib import DELL

    if not DELL.exists():
        pytest.skip("Dell dump absent")
    data = DELL.read_bytes()
    old = FirmwareImage.parse(data)
    c0 = StringContainer.parse(old.part(0x820).content)
    sid = next(i for i in range(1, 300) if "%" not in c0.text(0, i) and len(c0.text(0, i)) > 3 and len(c0.text(2, i)) > 3)
    en, fr = c0.text(0, sid), c0.text(2, sid)
    new = tmp_path / "new.bin"
    # the stock string partition is almost full: growth is refused BEFORE writing, with the slot size in the message
    f = tmp_path / "grow.csv"
    f.write_text(f"id,en\n{sid},{en}{''.join(random.Random(2).choice('abcdefghijklmnop') for _ in range(900))}\n")
    r = cli("strings", "import", DELL, f, "--out-image", new, "--acknowledge-possible-signature", "--json")
    assert r.exit_code == 1 and not new.exists() and "slot" in r.stdout
    f = tmp_path / "pack.csv"
    f.write_text(f"id,en,fr\n{sid},{en[:-1]},{fr[:-1]}\n")
    assert cli("strings", "import", DELL, f, "--out-image", new).exit_code == 1 and not new.exists()  # signature-looking trailer
    r = cli("strings", "import", DELL, f, "--out-image", new, "--acknowledge-possible-signature")
    assert r.exit_code == 0, r.stdout[-600:]
    img = FirmwareImage.parse(new.read_bytes())
    c1 = StringContainer.parse(img.part(0x820).content)
    assert c1.text(0, sid) == en[:-1] and c1.text(2, sid) == fr[:-1] and c1.text(1, sid) == c0.text(1, sid)
    assert img.part(0x109).blob() == old.part(0x109).blob() and all(img.checks().values())
