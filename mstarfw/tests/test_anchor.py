"""Patch anchoring: `image/shingle.py` (the fingerprint) and `image/anchor.py` (rebasing a
patch's edits with it), plus the `mstarfw patch anchor` command and the anchor-aware `check`/`apply`/`revert`.

Own harness, own golden folder (tests/golden/anchor/): everything here is synthetic (`mstarfw.synthetic` and hand-
built byte buffers), so it passes before `mstarfw patch anchor`/`--anchor-threshold`/`--force` are registered
anywhere else. No vendor image is needed; `test_dell_anchor_*` additionally checks against the real Dell dump when
present (skipped otherwise, like the rest of the suite's `needs_dump` tests).
"""

import random

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.core.errors import FormatError
from mstarfw.image import anchor, edit, patchfile, shingle
from mstarfw.image.model import FirmwareImage
from mstarfw.image.writer import write
from patchlib import image as synthetic_image

runner = CliRunner()

# ---- shingle.py: instruction length, skeleton, fingerprint, score, locate -------------------------------------


@pytest.mark.parametrize("decoder,want", [(0, 3), (1, 3), (2, 3), (3, 3), (4, 2), (5, 4), (6, 4), (7, 4)])
def test_instruction_length_follows_the_decoder_field(decoder, want):
    # ghidra-aeon/data/languages/aeon_ORBIS32.sinc: decoder 0-3 -> bn.inst24 (3 bytes), 4 -> bt.inst16 (2 bytes),
    # 5-7 -> bg.inst32 (4 bytes); decoder is the top 3 bits of the first byte for every token width.
    assert shingle.instruction_length(decoder << 5) == want
    assert shingle.instruction_length((decoder << 5) | 0b11111) == want  # the low 5 bits never change the length


def test_skeleton_mask_keeps_the_opcode_and_drops_the_rest():
    assert shingle.OPCODE_MASK == 0xFC
    for b in (0x00, 0x03, 0x9C, 0xFF, 0x80, 0xA7):
        assert shingle.skeleton_from(bytes([b, 0, 0, 0]), 0, 4)[1][0] == b & 0xFC


def _rand_buffer(n_instr: int, seed: int) -> bytes:
    """`n_instr` back-to-back AEON-shaped instructions (random decoder, random remaining bits), so the walk from
    offset 0 never desyncs -- a deterministic stand-in for real code, with no vendor bytes."""
    rnd = random.Random(seed)
    out = bytearray()
    for _ in range(n_instr):
        d = rnd.randrange(8)
        length = shingle.instruction_length(d << 5)
        out.append((d << 5) | rnd.randrange(32))
        out += bytes(rnd.randrange(256) for _ in range(length - 1))
    return bytes(out)


def test_fingerprint_hex_round_trips_point_and_skeleton():
    buf = _rand_buffer(400, 1)
    fp = shingle.fingerprint(buf, 300, 4)
    back = shingle.Fingerprint.from_hex(fp.hex())
    assert back.skeleton == fp.skeleton and back.point == fp.point
    assert back.start == 0  # start is never serialised: it is only meaningful against the original buffer


def test_fingerprint_from_plain_hex_is_still_accepted():
    fp = shingle.Fingerprint.from_hex("c0a0")
    assert fp.skeleton == bytes.fromhex("c0a0") and fp.point == 0


def test_score_identical_is_one_and_empty_is_one():
    buf = _rand_buffer(100, 2)
    fp = shingle.fingerprint(buf, 50, 2)
    assert shingle.score(fp.skeleton, fp.skeleton) == 1.0
    assert shingle.score(b"", b"") == 1.0


def test_score_drops_when_an_instruction_boundary_changes():
    buf = _rand_buffer(400, 3)
    offset = 300
    fp = shingle.fingerprint(buf, offset, 4)
    boundaries, _ = shingle.skeleton_from(buf, 0, len(buf))
    import bisect

    i = bisect.bisect_left(boundaries, offset)
    mutated = bytearray(buf)
    mutated[boundaries[i + 2]] ^= 0xFF  # flip an opcode byte well inside the captured window
    fp2 = shingle.fingerprint(bytes(mutated), offset, 4)
    s = shingle.score(fp.skeleton, fp2.skeleton)
    assert 0.0 <= s < 1.0, s


def test_score_is_zero_for_short_different_skeletons():
    assert shingle.score(b"\x00\x04", b"\x08\x0c") == 0.0  # shorter than SHINGLE_K and not equal


def test_locate_finds_a_pure_shift_with_score_one():
    buf = _rand_buffer(500, 4)
    offset = 300
    fp = shingle.fingerprint(buf, offset, 4)
    pad = bytes([0x80, 0x00]) * 10  # 10 whole 2-byte instructions: a length-preserving, alignment-preserving shift
    shifted = buf[:50] + pad + buf[50:]
    cands = shingle.locate(shifted, fp, near=offset, top=1)
    assert cands and cands[0].score == 1.0
    assert cands[0].offset == fp.start + len(pad)


def test_locate_ties_prefer_the_candidate_nearest_near():
    # The same whole-instruction block verbatim at two positions (a far one and a near one, separated by filler
    # that is itself whole instructions, so both copies decode identically); `near` must win the exact tie.
    unit = bytes([0x00, 0x11, 0x22]) * 6  # 18 bytes of 3-byte (decoder 0) instructions
    filler = bytes([0x80, 0x00]) * 50  # 100 bytes of 2-byte (decoder 4) instructions
    buf = unit + filler + unit  # far copy at 0, near copy at len(unit) + len(filler)
    fp = shingle.fingerprint(buf, 0, len(unit), before=0, after=0)  # exactly the far copy, no filler baked in
    near_copy_offset = len(unit) + len(filler)
    cands = shingle.locate(buf, fp, near=near_copy_offset, top=5)
    assert cands[0].score == 1.0
    assert cands[0].offset == near_copy_offset  # not the far copy at 0, despite the identical tie


# ---- anchor.py: make_anchor / rebase on a real (synthetic) image -----------------------------------------------


def _edit_at(content: bytes, offset: int, length: int = 4) -> patchfile.Edit:
    old = content[offset:offset + length]
    new = bytes(b ^ 0x01 for b in old)
    return patchfile.Edit("app", offset, old, new, "[C]")


def _shift_app(img: FirmwareImage, pad_len_instrs: int = 15, at: int = 50) -> bytes:
    """A copy of `img` whose application content has `pad_len_instrs` whole 2-byte filler instructions inserted at
    byte `at`: every byte from `at` onward moves by `2 * pad_len_instrs`, nothing else changes."""
    content = img.app.content
    pad = bytes([0x80, 0x00]) * pad_len_instrs
    new_content = content[:at] + pad + content[at:]
    res = edit.replace_application(img, new_content, acknowledge_possible_signature=True)
    return write(res.image)


def test_make_anchor_then_rebase_relocates_across_a_shift():
    data = synthetic.build_image(secret=b"MST9U4 synthetic boot")
    img = FirmwareImage.parse(data)
    content = img.app.content
    e = _edit_at(content, 200)
    e = patchfile.replace(e, anchor=anchor.make_anchor(content, e))

    data2 = _shift_app(img, pad_len_instrs=15, at=50)
    pf = patchfile.PatchFile("t", "r", "[C]", "MST9U4", (e,))
    rebased, relocations = anchor.rebase(pf, data2)

    assert len(relocations) == 1
    r = relocations[0]
    assert r.rebased and r.score == 1.0
    assert r.found_offset == 200 + 30  # 15 instructions * 2 bytes
    assert rebased.edits[0].offset == r.found_offset
    img2 = FirmwareImage.parse(data2)
    assert img2.app.content[r.found_offset:r.found_offset + e.length] == e.old


def test_rebase_is_a_pass_through_when_the_stored_offset_still_works():
    data = synthetic_image()
    img = FirmwareImage.parse(data)
    content = img.app.content
    e = _edit_at(content, 100)
    e = patchfile.replace(e, anchor=anchor.make_anchor(content, e))
    pf = patchfile.PatchFile("t", "r", "[C]", "MST9U4", (e,))
    rebased, relocations = anchor.rebase(pf, data)
    assert relocations == []  # nothing needed anchoring: no Relocation entry at all
    assert rebased.edits[0].offset == 100
    assert rebased == pf


def test_rebase_respects_the_threshold_and_force():
    data = synthetic.build_image(secret=b"MST9U4 synthetic boot")
    img = FirmwareImage.parse(data)
    content = img.app.content
    e = _edit_at(content, 200)
    e = patchfile.replace(e, anchor=anchor.make_anchor(content, e))
    data2 = _shift_app(img, pad_len_instrs=15, at=50)
    pf = patchfile.PatchFile("t", "r", "[C]", "MST9U4", (e,))

    _, strict = anchor.rebase(pf, data2, threshold=1.01, force=False)
    assert strict[0].score == 1.0 and not strict[0].rebased
    assert "threshold" in strict[0].reason

    forced, loose = anchor.rebase(pf, data2, threshold=1.01, force=True)
    assert loose[0].rebased
    assert forced.edits[0].offset == loose[0].found_offset


def test_rebase_without_an_anchor_reports_but_does_not_guess():
    data = synthetic.build_image(secret=b"MST9U4 synthetic boot")
    img = FirmwareImage.parse(data)
    content = img.app.content
    e = _edit_at(content, 200)  # no anchor set
    data2 = _shift_app(img, pad_len_instrs=15, at=50)
    pf = patchfile.PatchFile("t", "r", "[C]", "MST9U4", (e,))
    _, relocations = anchor.rebase(pf, data2)
    assert len(relocations) == 1 and not relocations[0].rebased and relocations[0].found_offset is None
    assert "no anchor" in relocations[0].reason


# ---- patchfile.py: the optional `anchor` key, old files unaffected ----------------------------------------------

BASE = 'name="t"\nreason="r"\nevidence="[C]"\n[applies-to]\nfamily="MST9U4"\n'


def test_anchor_key_is_optional_and_back_compatible():
    text = BASE + '[[edit]]\ntarget="app"\noffset=0\nold="00"\nnew="01"\n'
    pf = patchfile.parse(text)
    assert pf.edits[0].anchor == ""


def test_anchor_key_round_trips_through_to_toml():
    text = BASE + '[[edit]]\ntarget="app"\noffset=0\nold="00"\nnew="01"\nanchor="4:c838680844"\n'
    pf = patchfile.parse(text)
    assert pf.edits[0].anchor == "4:c838680844"
    again = patchfile.parse(patchfile.to_toml(pf))
    assert again.edits[0].anchor == "4:c838680844"
    assert again.edits[0].offset == 0 and again.edits[0].old == b"\x00" and again.edits[0].new == b"\x01"


def test_malformed_anchor_is_refused():
    text = BASE + '[[edit]]\ntarget="app"\noffset=0\nold="00"\nnew="01"\nanchor="not-hex"\n'
    with pytest.raises(FormatError, match="anchor"):
        patchfile.parse(text)


def test_to_toml_preserves_applies_to_and_requires():
    data = synthetic.build_image(secret=b"MST9U4 synthetic boot")
    img = FirmwareImage.parse(data)
    e = _edit_at(img.app.content, 10)
    pf = patchfile.PatchFile("t", "r", "[C]", "MST9U4", (e,), description="d", fw_version="1.0", requires=("a thing",))
    back = patchfile.parse(patchfile.to_toml(pf))
    assert back.description == "d" and back.fw_version == "1.0" and back.requires == ("a thing",)


# ---- CLI: `patch anchor`, and anchor-aware check/apply/revert, through every render format -----------------------


def _write_patch(tmp_path, content, offset=200, name="t") -> tuple:
    old = content[offset:offset + 4]
    new = bytes(b ^ 1 for b in old)
    p = tmp_path / f"{name}.toml"
    p.write_text(f'name="{name}"\nreason="r"\nevidence="[C]"\n[applies-to]\nfamily="MST9U4"\n'
                 f'[[edit]]\ntarget="app"\noffset={offset}\nold="{old.hex()}"\nnew="{new.hex()}"\n')
    return p, old, new


def test_cli_patch_anchor_writes_an_anchored_copy(tmp_path):
    data = synthetic.build_image(secret=b"MST9U4 synthetic boot")
    img_path = tmp_path / "img.bin"
    img_path.write_bytes(data)
    content = FirmwareImage.parse(data).app.content
    pf_path, *_ = _write_patch(tmp_path, content)
    out_path = tmp_path / "anchored.toml"

    r = runner.invoke(app, ["patch", "anchor", str(pf_path), str(img_path), "--toml", str(out_path)])
    assert r.exit_code == 0, r.stdout
    assert out_path.exists()
    pf = patchfile.load(out_path)
    assert pf.edits[0].anchor  # an anchor was added
    assert not pf_path.read_text().count("anchor")  # the original file is untouched


def test_cli_check_relocates_on_a_shifted_image_and_every_format_renders(tmp_path):
    data = synthetic.build_image(secret=b"MST9U4 synthetic boot")
    img = FirmwareImage.parse(data)
    img_path = tmp_path / "img.bin"
    img_path.write_bytes(data)
    pf_path, *_ = _write_patch(tmp_path, img.app.content)
    anchored = tmp_path / "anchored.toml"
    assert runner.invoke(app, ["patch", "anchor", str(pf_path), str(img_path), "--toml", str(anchored)]).exit_code == 0

    shifted_path = tmp_path / "shifted.bin"
    shifted_path.write_bytes(_shift_app(img, pad_len_instrs=15, at=50))

    for fmt in ("text", "json", "md", "html"):
        r = runner.invoke(app, ["patch", "check", str(anchored), str(shifted_path), "--format", fmt])
        assert r.exit_code in (0, 1), (fmt, r.stdout)  # NO-GO (1) is expected here: an unacknowledged signature check
        assert "anchor" in r.stdout.lower()
    r = runner.invoke(app, ["patch", "check", str(anchored), str(shifted_path)])
    assert "0xe6" in r.stdout  # 200 + 2*15 = 230 = 0xe6: the relocated offset
    assert "1.00" in r.stdout


def test_cli_apply_uses_the_relocated_offset(tmp_path):
    data = synthetic.build_image(secret=b"MST9U4 synthetic boot")
    img = FirmwareImage.parse(data)
    img_path = tmp_path / "img.bin"
    img_path.write_bytes(data)
    pf_path, old, new = _write_patch(tmp_path, img.app.content)
    anchored = tmp_path / "anchored.toml"
    assert runner.invoke(app, ["patch", "anchor", str(pf_path), str(img_path), "--toml", str(anchored)]).exit_code == 0

    shifted_path = tmp_path / "shifted.bin"
    shifted_path.write_bytes(_shift_app(img, pad_len_instrs=15, at=50))
    out_path = tmp_path / "patched.bin"

    r = runner.invoke(app, ["patch", "apply", str(anchored), str(shifted_path), "--to", str(out_path),
                            "--acknowledge-signature"])
    assert r.exit_code in (0, 1), r.stdout
    assert out_path.exists()
    patched = FirmwareImage.parse(out_path.read_bytes())
    assert patched.app.content[230:234] == new


def test_cli_check_without_force_below_threshold_does_not_relocate(tmp_path):
    data = synthetic.build_image(secret=b"MST9U4 synthetic boot")
    img = FirmwareImage.parse(data)
    img_path = tmp_path / "img.bin"
    img_path.write_bytes(data)
    pf_path, *_ = _write_patch(tmp_path, img.app.content)
    anchored = tmp_path / "anchored.toml"
    assert runner.invoke(app, ["patch", "anchor", str(pf_path), str(img_path), "--toml", str(anchored)]).exit_code == 0

    shifted_path = tmp_path / "shifted.bin"
    shifted_path.write_bytes(_shift_app(img, pad_len_instrs=15, at=50))

    r = runner.invoke(app, ["patch", "check", str(anchored), str(shifted_path), "--anchor-threshold", "1.01"])
    assert r.exit_code == 3 and "below the 1.01 threshold" in r.stderr
    r2 = runner.invoke(app, ["patch", "check", str(anchored), str(shifted_path), "--anchor-threshold", "1.01", "--force"])
    assert "0xe6" in r2.stdout


# ---- golden: tests/golden/anchor/, this task's own folder --------------------------------------------------


def _run(args) -> str:
    r = runner.invoke(app, [str(a) for a in args])
    return f"exit={r.exit_code}\n--stdout--\n{r.stdout}\n--stderr--\n{r.stderr}"


def test_golden_anchor_and_check(golden, tmp_path):
    data = synthetic.build_image(secret=b"MST9U4 synthetic boot")
    img = FirmwareImage.parse(data)
    img_path, anchored = tmp_path / "img.bin", tmp_path / "anchored.toml"
    img_path.write_bytes(data)
    pf_path, *_ = _write_patch(tmp_path, img.app.content)

    golden.compare("anchor/write", _run(["patch", "anchor", str(pf_path), str(img_path), "--toml", str(anchored)]))

    shifted_path = tmp_path / "shifted.bin"
    shifted_path.write_bytes(_shift_app(img, pad_len_instrs=15, at=50))
    golden.compare("anchor/check-shifted", _run(["patch", "check", str(anchored), str(shifted_path)]))
    golden.assert_ok()


# ---- optional: the real Dell dump, read only (skipped when absent, per the repo's needs_dump convention) -------


@pytest.mark.needs_dump
def test_dell_anchor_relocates_to_itself(dell_bytes):
    img = FirmwareImage.parse(dell_bytes)
    content = img.app.content
    offset = min(500000, len(content) // 2)
    fp = shingle.fingerprint(content, offset, 4)
    cands = shingle.locate(content, fp, near=offset, top=1)
    assert cands and cands[0].score == 1.0 and cands[0].offset == fp.start

    mutated = bytearray(content)
    boundaries, _ = shingle.skeleton_from(content, 0, len(content))
    import bisect

    i = bisect.bisect_left(boundaries, offset)
    mutated[boundaries[i + 3]] ^= 0xFF
    fp2 = shingle.fingerprint(bytes(mutated), offset, 4)
    assert shingle.score(fp.skeleton, fp2.skeleton) < 1.0
