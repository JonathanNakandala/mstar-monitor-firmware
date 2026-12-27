"""PO and XLIFF (1.2, 2.0) export/import -- the interchange-format-specific harness.

`formats/langpack.py`, `formats/stringxliff.py` and `commands/langpack.py` already carry the general language-pack
workflow built in earlier waves: `test_langpack.py` covers CSV/TSV/JSON and a mixed sweep of every
format on the real images. This file is the PO/XLIFF-specific check, in its own harness and
golden folder so it never collides with `test_langpack.py` (not owned by this task):

* a strict byte-checked round trip -- export, import, export again -- not just "the rebuilt image matches the
  original", including after an edit (and that re-importing the already-edited catalogue a second time is a no-op);
* glyph-coverage and fit-budget ("over budget") reporting driven through PO and XLIFF catalogues specifically, and
  the four report renderers (text/json/md/html) on an over-budget import;
* the one behaviour that is particular to `stringxliff.py`: a control character cannot be carried by XML 1.0, so the
  unit is dropped and warned about on export, while PO (which escapes it) carries it losslessly -- both still round
  trip to the identical image, because "absent from the file" means "leave unchanged";
* golden snapshots of the exported PO/XLIFF text and of an over-budget report in every render format.
"""

from __future__ import annotations

import json
import random
import re

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.codecs.resources import StringContainer
from mstarfw.image.model import FirmwareImage

runner = CliRunner()


def cli(*args):
    return runner.invoke(app, [str(a) for a in args])


def u(s: str) -> bytes:
    return (s + "\0").encode("utf-16le")


def strings_image(tmp_path, name="in.bin"):
    """Two languages, 5 ids; font 0111 covers A-F only (id 3/4 stay inside it; id 3 is the glyph-test target)."""
    langs = [[u(""), u("Menu %d"), u("Brightness"), u("Exit"), u("ABC")],
             [u(""), u("Men %d"), u("Luminosité"), u("Sortir"), u("DEF")]]
    c = StringContainer(b"MST\0" + bytes(60), b"\0" * 12, 0, langs).serialise()
    data = synthetic.build_image({0x110: synthetic.make_font(0), 0x111: synthetic.make_font(6),
                                  0x810: synthetic.make_bitmaps(), 0x820: c})
    p = tmp_path / name
    p.write_bytes(data)
    return p, data


def control_char_image(tmp_path):
    """One id whose text holds a raw control character: XML 1.0 cannot carry it, PO can (it escapes bytes < 0x20)."""
    langs = [[u(""), u("A\x01B"), u("Menu")], [u(""), u("A\x01B"), u("Menu")]]
    c = StringContainer(b"MST\0" + bytes(60), b"\0" * 12, 0, langs).serialise()
    data = synthetic.build_image({0x110: synthetic.make_font(0), 0x111: synthetic.make_font(6),
                                  0x810: synthetic.make_bitmaps(), 0x820: c})
    p = tmp_path / "ctl.bin"
    p.write_bytes(data)
    return p, data


def texts(path, lang):
    img = FirmwareImage.parse(path.read_bytes())
    c = StringContainer.parse(img.part(0x820).content)
    return [c.text(lang, i) for i in range(len(c.languages[lang]))]


def edit_cell(fmt: str, exp_dir, lang: str, old: str, new_val: str) -> None:
    """Change one target/msgstr cell of an exported PO or XLIFF file in place (source/msgid is left as the reference)."""
    ext = "po" if fmt == "po" else "xlf"
    p = exp_dir / f"{lang}.{ext}"
    text = p.read_text(encoding="utf-8")
    if fmt == "po":
        marker = f'msgstr "{old}"'
        assert text.count(marker) == 1, (fmt, lang, old, text)
        text = text.replace(marker, f'msgstr "{new_val}"', 1)
    else:
        pattern = re.compile(rf"(<target[^>]*>){re.escape(old)}(</target>)")
        assert len(pattern.findall(text)) == 1, (fmt, lang, old, text)
        text = pattern.sub(rf"\g<1>{new_val}\g<2>", text, count=1)
    p.write_text(text, encoding="utf-8")


FMTS = ["po", "xliff", "xliff2"]


# ---- byte-checked round trip --------------------------------------------------------------------------------


@pytest.mark.parametrize("fmt", FMTS)
def test_export_import_export_is_byte_identical(tmp_path, fmt):
    src, data = strings_image(tmp_path)
    exp1 = tmp_path / "exp1"
    assert cli("strings", "export", src, "--format", fmt, "--out", exp1).exit_code == 0
    new = tmp_path / "new.bin"
    r = cli("strings", "import", src, exp1, "--out-image", new)
    assert r.exit_code == 0, r.stdout + r.stderr
    assert new.read_bytes() == data  # unedited export changes nothing
    exp2 = tmp_path / "exp2"
    assert cli("strings", "export", new, "--format", fmt, "--out", exp2).exit_code == 0
    files1, files2 = sorted(exp1.iterdir()), sorted(exp2.iterdir())
    assert [f.name for f in files1] == [f.name for f in files2]
    for a, b in zip(files1, files2):
        assert a.read_bytes() == b.read_bytes(), (fmt, a.name)


@pytest.mark.parametrize("fmt", FMTS)
def test_edited_round_trip_is_byte_identical_and_idempotent(tmp_path, fmt):
    src, _ = strings_image(tmp_path)
    exp1 = tmp_path / "exp1"
    cli("strings", "export", src, "--format", fmt, "--out", exp1)
    edit_cell(fmt, exp1, "lang0", "Exit", "Stop")  # same length: stays well inside the slot budget
    edit_cell(fmt, exp1, "lang1", "Sortir", "Fermer")
    new1 = tmp_path / "new1.bin"
    r = cli("strings", "import", src, exp1, "--out-image", new1)
    assert r.exit_code == 0, r.stdout + r.stderr
    assert texts(new1, 0)[3] == "Stop" and texts(new1, 1)[3] == "Fermer"
    assert texts(new1, 0)[2] == "Brightness" and texts(new1, 1)[4] == "DEF"  # untouched cells
    exp2 = tmp_path / "exp2"
    assert cli("strings", "export", new1, "--format", fmt, "--out", exp2).exit_code == 0
    # re-importing the catalogue the new image already matches is a no-op: the third export equals the second
    new2 = tmp_path / "new2.bin"
    r = cli("strings", "import", new1, exp2, "--out-image", new2)
    assert r.exit_code == 0, r.stdout + r.stderr
    assert new2.read_bytes() == new1.read_bytes()
    exp3 = tmp_path / "exp3"
    assert cli("strings", "export", new2, "--format", fmt, "--out", exp3).exit_code == 0
    for a, b in zip(sorted(exp2.iterdir()), sorted(exp3.iterdir())):
        assert a.read_bytes() == b.read_bytes(), (fmt, a.name)


def test_control_character_skipped_from_xliff_but_kept_in_po_both_round_trip(tmp_path):
    src, data = control_char_image(tmp_path)
    exp_po, exp_xl = tmp_path / "po", tmp_path / "xlf"
    assert cli("strings", "export", src, "--format", "po", "--out", exp_po).exit_code == 0
    r_xl = cli("strings", "export", src, "--format", "xliff", "--out", exp_xl)
    assert r_xl.exit_code == 0 and "control characters" in r_xl.stdout + r_xl.stderr
    assert 'msgctxt "1"' in (exp_po / "lang0.po").read_text()  # PO escapes \x01 and keeps the unit
    assert 'id="1"' not in (exp_xl / "lang0.xlf").read_text()  # XLIFF cannot carry it: the unit is left out
    new_po = tmp_path / "new_po.bin"
    assert cli("strings", "import", src, exp_po, "--out-image", new_po).exit_code == 0
    assert new_po.read_bytes() == data
    new_xl = tmp_path / "new_xl.bin"
    assert cli("strings", "import", src, exp_xl, "--out-image", new_xl).exit_code == 0
    assert new_xl.read_bytes() == data  # missing unit = "leave unchanged", so the image is untouched either way


# ---- glyph coverage, through PO and XLIFF specifically -------------------------------------------------------


@pytest.mark.parametrize("fmt", FMTS)
def test_glyph_missing_flagged_through_po_and_xliff(tmp_path, fmt):
    src, _ = strings_image(tmp_path)
    exp = tmp_path / "exp"
    cli("strings", "export", src, "--format", fmt, "--out", exp)
    edit_cell(fmt, exp, "lang0", "Exit", "ABZ")  # font 0111 has A..F only; Z is missing
    new = tmp_path / "new.bin"
    r = cli("strings", "import", src, exp, "--out-image", new, "--font", "lang0=0111", "--format", "json")
    assert r.exit_code == 1 and not new.exists()
    d = json.loads(r.stdout)
    glyphs = [f for f in d["findings"] if f["code"] == "glyph"]
    assert len(glyphs) == 1 and glyphs[0]["severity"] == "fail" and "U+005A" in glyphs[0]["message"]
    r = cli("strings", "import", src, exp, "--out-image", new, "--font", "lang0=0111", "--allow-missing-glyphs", "--format", "json")
    assert r.exit_code == 1  # still a finding (downgraded to warn), but it writes
    d = json.loads(r.stdout)
    assert any(f["code"] == "glyph" and f["severity"] == "warn" for f in d["findings"])
    assert new.exists() and texts(new, 0)[3] == "ABZ"


# ---- fit budget, through PO and XLIFF, and all four report renderers -----------------------------------------


def _oversized_catalogue(tmp_path, fmt):
    src, _ = strings_image(tmp_path)
    exp = tmp_path / "exp"
    cli("strings", "export", src, "--format", fmt, "--out", exp)
    big = "".join(random.Random(7).choice("ABCDEF") for _ in range(4000))
    edit_cell(fmt, exp, "lang0", "ABC", big)
    return src, exp


@pytest.mark.parametrize("fmt", FMTS)
def test_fit_budget_over_budget_reported_through_po_and_xliff(tmp_path, fmt):
    src, exp = _oversized_catalogue(tmp_path, fmt)
    for out_fmt in ("text", "json", "md", "html"):
        new = tmp_path / f"new-{fmt}-{out_fmt}.bin"
        r = cli("strings", "import", src, exp, "--out-image", new, "--cost", "--format", out_fmt, "--no-color")
        assert r.exit_code == 1 and not new.exists(), (fmt, out_fmt, r.stdout)
        if out_fmt == "json":
            d = json.loads(r.stdout)
            assert any(f["code"] == "over-budget" for f in d["findings"])
            assert d["data"]["cost"]["groups"]
        elif out_fmt == "md":
            assert "over-budget" in r.stdout and "## Slot budget" in r.stdout
        elif out_fmt == "html":
            assert "over-budget" in r.stdout and "<h2>Slot budget</h2>" in r.stdout
        else:
            assert "over-budget" in r.stdout and "Slot budget" in r.stdout


# ---- golden snapshots (own folder: tests/golden/po-xliff/) -----------------------------------------------------


def test_golden_export_formats(golden, tmp_path):
    src, _ = strings_image(tmp_path)
    for fmt in FMTS:
        exp = tmp_path / f"golden-exp-{fmt}"
        assert cli("strings", "export", src, "--format", fmt, "--out", exp).exit_code == 0
        blob = "".join(f"--- {p.name} ---\n{p.read_text()}" for p in sorted(exp.iterdir()))
        golden.compare(f"po-xliff/export-{fmt}", blob)
    golden.assert_ok()


def test_golden_over_budget_report_every_render_format(golden, tmp_path):
    src, exp = _oversized_catalogue(tmp_path, "po")
    for out_fmt in ("text", "json", "md", "html"):
        new = tmp_path / f"budget-{out_fmt}.bin"
        r = cli("strings", "import", src, exp, "--out-image", new, "--cost", "--format", out_fmt, "--no-color")
        golden.compare(f"po-xliff/budget-report-{out_fmt}", r.stdout)
    golden.assert_ok()
