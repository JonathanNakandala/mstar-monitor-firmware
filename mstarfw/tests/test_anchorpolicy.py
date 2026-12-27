"""Anchor-byte policy: at most 32 literal vendor bytes in a committed recipe; longer anchors by hash, verified against the image."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest

from mstarfw.core.errors import FormatError, GuardError
from mstarfw.image import anchorpolicy, patchfile, patchrun
from mstarfw.image.model import FirmwareImage
from patchlib import APP_OFF, image, toml

ROOT = Path(__file__).resolve().parents[2]


def _with_anchor(data: bytes, *, before=4, length=24, wrong=False) -> str:
    """The standard synthetic patch with a context window around its first (application) edit."""
    img = FirmwareImage.parse(data)
    win = img.app.content[APP_OFF - before:APP_OFF - before + length]
    h = hashlib.sha256(win).hexdigest()[:16]
    if wrong:
        h = ("0" if h[0] != "0" else "1") + h[1:]
    text = toml(data)
    marker = 'evidence = "[I]"\n'
    return text.replace(marker, marker + f'anchor_sha256_16 = "{h}"\nanchor_len = {length}\nanchor_before = {before}\n', 1)


# ---- the committed recipes comply ------------------------------------------------------------------
def test_committed_recipes_hold_no_literal_anchor_over_the_cap():
    assert anchorpolicy.recipe_files(ROOT), "no recipe files found"
    assert anchorpolicy.lint_repo(ROOT) == {}


def test_lint_flags_a_long_literal_in_each_recipe_form(tmp_path):
    long33, ok32 = "ab" * 33, "ab" * 32
    t = tmp_path / "p.toml"
    t.write_text(f'[[edit]]\nold = "{long33}"\nnew = "{long33}"\n[[edit]]\nold = "{ok32}"\nnew = "{ok32}"\nanchor = "4:{long33}"\n')
    assert [n for _, n in anchorpolicy.lint_file(t)] == [33, 33]
    j = tmp_path / "p.json"
    j.write_text(json.dumps({"patches": [{"expected": long33}, {"expected": ok32}, {"expected_sha256_16": "0" * 16}],
                             "tables": [{"signature_hex": long33}]}))
    assert [n for _, n in anchorpolicy.lint_file(j)] == [33, 33]
    j.write_text(json.dumps({"patches": [{"expected": ok32}], "tables": [{"signature_hex": ok32}]}))
    assert anchorpolicy.lint_file(j) == []


def test_lint_repo_reports_a_violating_file(tmp_path):
    d = tmp_path / "mstarfw" / "patches"
    d.mkdir(parents=True)
    (d / "x.toml").write_text('[[edit]]\nold = "' + "00" * 40 + '"\nnew = "' + "01" * 40 + '"\n')
    bad = anchorpolicy.lint_repo(tmp_path)
    assert list(bad.values()) == [[("x.toml.edit[0].old", 40)]]


# ---- TOML recipes: the hash form --------------------------------------------------------------------
def test_toml_anchor_window_is_parsed_and_round_trips():
    data = image(signature=True)
    pf = patchfile.parse(_with_anchor(data))
    e = pf.edits[0]
    assert (e.anchor_len, e.anchor_before) == (24, 4) and len(e.anchor_sha256_16) == 16
    assert patchfile.parse(patchfile.to_toml(pf)).edits[0].anchor_sha256_16 == e.anchor_sha256_16
    assert pf.edits[1].anchor_sha256_16 == ""  # recipes without the keys keep working


def test_toml_anchor_window_applies_and_a_changed_window_is_refused():
    data = image(signature=True)
    pf = patchfile.parse(_with_anchor(data))
    o = patchrun.run(data, pf, acknowledge_signature=True)
    assert o.out != data
    with pytest.raises(GuardError, match="anchor"):
        patchrun.run(data, patchfile.parse(_with_anchor(data, wrong=True)), acknowledge_signature=True)
    # the revert drops the window (it hashes unpatched bytes) and still works
    assert patchrun.run(o.out, pf.inverse(), acknowledge_signature=True).out == data


@pytest.mark.parametrize("extra,msg", [
    ('anchor_sha256_16 = "0123456789abcdef"\n', "go together"),
    ('anchor_len = 8\n', "go together"),
    ('anchor_before = 2\n', "needs"),
    ('anchor_sha256_16 = "0123"\nanchor_len = 8\n', "16 lowercase hex"),
    ('anchor_sha256_16 = "0123456789abcdef"\nanchor_len = 0\n', "at least 1"),
])
def test_toml_anchor_window_is_validated(extra, msg):
    base = "name='x'\nreason='r'\nevidence='[C]'\n[applies-to]\nfamily='MST9U4'\n[[edit]]\ntarget='app'\noffset=0\nold='00'\nnew='01'\n"
    with pytest.raises(FormatError, match=msg):
        patchfile.parse(base + extra)


def test_shipped_osd_plus_sign_uses_the_hash_form():
    pf = patchfile.load(ROOT / "mstarfw" / "patches" / "osd-plus-sign.toml")
    e = pf.edits[0]
    assert len(e.old) == 1 and e.anchor_len == 38 and e.anchor_before == 20 and len(e.anchor_sha256_16) == 16


# ---- picture-table signatures: prefix plus hash ----------------------------------------------------
def test_long_signature_is_a_prefix_plus_a_verified_hash():
    from mstarfw.formats.tables import load_catalogue
    from mstarfw.formats.tables.scan import _sig_hits

    long_ones = [d for d in load_catalogue() if d.signature_sha256_16]
    assert {d.id for d in long_ones} == {"overdrive_grid", "six_axis_other"}
    for d in long_ones:
        prefix = bytes.fromhex(d.signature_hex)
        assert len(prefix) == 32 and d.signature_len > 32
        assert _sig_hits(b"\x00" * 8 + b"x" * 40, d) == []
        # a prefix hit whose remaining bytes do not hash to the recorded value is rejected
        wrong = prefix + b"\x00" * (d.signature_len - 32)
        assert _sig_hits(b"\xff" * 5 + wrong + b"\xff" * 5, d) == []
        # a descriptor whose hash covers the planted bytes finds them (and only the verified occurrence)
        mine = replace(d, signature_sha256_16=hashlib.sha256(wrong).hexdigest()[:16])
        assert _sig_hits(b"\xff" * 5 + wrong + prefix + b"\xee" + b"\xff" * 5, mine) == [5]
