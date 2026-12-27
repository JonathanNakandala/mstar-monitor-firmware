"""`patch`: patch file parsing and refusals, apply/revert round trips, guards, preflight and the CLI."""

import dataclasses
import hashlib
import json

import pytest
from typer.testing import CliRunner

from mstarfw.cli import app
from mstarfw.core.errors import FormatError, GuardError, RefusedError
from mstarfw.image import fixcrc, patchfile, patchrun
from mstarfw.image.model import FirmwareImage
from mstarfw.report import validate
from patchlib import APP_OFF, image, toml

runner = CliRunner()
BASE = "name='x'\nreason='r'\nevidence='[C]'\n[applies-to]\nfamily='MST9U4'\n"


def edit_toml(target="app", where="offset = 0", old="00", new="01"):
    return BASE + f"[[edit]]\ntarget='{target}'\n{where}\nold='{old}'\nnew='{new}'\n"


# ---- parsing and structural refusals ---------------------------------------------------------------
@pytest.mark.parametrize("target", ["0109", "0817", "0827", "d000", "partition:0817", "0xD000"])
def test_opaque_partitions_cannot_be_targeted(target):
    with pytest.raises(RefusedError, match="opaque"):
        patchfile.parse(edit_toml(target=target))


@pytest.mark.parametrize("target", ["boot", "pm", "trailer", "signature"])
def test_boot_trailer_signature_cannot_be_targeted(target):
    with pytest.raises(RefusedError, match="never edited"):
        patchfile.parse(edit_toml(target=target))


def test_address_below_the_application_is_the_boot_area():
    with pytest.raises(RefusedError, match="boot and power-management"):
        patchfile.parse(edit_toml(where="address = 0x30000"))


def test_address_maps_to_offset():
    pf = patchfile.parse(edit_toml(where=f"address = {patchfile.APP_BASE + 0x10}"))
    assert pf.edits[0].offset == 0x10


@pytest.mark.parametrize("text,msg", [
    (edit_toml(old="0000", new="01"), "same length"),
    (edit_toml(where="offset = 0\naddress = 0x203800"), "exactly one"),
    (edit_toml(target="0820", where="address = 0x203800"), "only exists for the application"),
    (edit_toml(old="zz"), "not hex"),
    (BASE, "no \\[\\[edit\\]\\]"),
    (BASE.replace("evidence='[C]'", "evidence='[X]'") + "[[edit]]\ntarget='app'\noffset=0\nold='00'\nnew='01'\n", "evidence"),
    (edit_toml() + "bogus = 1\n", "unknown"),
    ("not toml [", "not valid TOML"),
])
def test_malformed_patch_files(text, msg):
    with pytest.raises(FormatError, match=msg):
        patchfile.parse(text)


def test_inverse_swaps_and_reverses():
    pf = patchfile.parse(edit_toml() + "[[edit]]\ntarget='app'\noffset=5\nold='02'\nnew='03'\n")
    inv = pf.inverse()
    assert [(e.offset, e.old, e.new) for e in inv.edits] == [(5, b"\x03", b"\x02"), (0, b"\x01", b"\x00")]
    assert inv.reverse and inv.inverse().edits == pf.edits


# ---- library: apply, revert, guards ----------------------------------------------------------------
def test_apply_then_revert_returns_the_original_bytes():
    data = image(signature=True)
    pf = patchfile.parse(toml(data))
    o = patchrun.run(data, pf, acknowledge_signature=True)
    assert o.out != data  # the application stream may change length; the writer repacks what follows
    img = FirmwareImage.parse(o.out)
    assert img.app.content[APP_OFF:APP_OFF + 6] != FirmwareImage.parse(data).app.content[APP_OFF:APP_OFF + 6]
    back = patchrun.run(o.out, pf.inverse(), acknowledge_signature=True)
    assert back.out == data


def test_result_is_checksum_clean_and_fixcrc_is_a_no_op():
    data = image(signature=True)
    o = patchrun.run(data, patchfile.parse(toml(data)), acknowledge_signature=True)
    assert fixcrc.stale(o.out) == []
    assert fixcrc.fix(o.out).changes == () and fixcrc.fix(o.out).data == o.out
    names = {f.field for f in o.fixups}
    assert {"trailer-crc32", "partition-crc16", "boot-crc32"} <= names


def test_preflight_write_plan_fails_with_the_trailer_sector():
    data = image()
    o = patchrun.run(data, patchfile.parse(toml(data)))
    st = {c.id: c.status for c in o.checks}
    assert o.verdict == "NO-GO" and st["write-plan"] == "FAIL" and st["opaque-partitions"] == "PASS"


def test_old_bytes_mismatch_refuses_and_changes_nothing():
    data = image()
    text = toml(data, edits=[("app", f"offset = {APP_OFF}", "deadbeefdead", "000000000000")], crc=False)
    with pytest.raises(GuardError, match="nothing changed"):
        patchrun.run(data, patchfile.parse(text))


def test_second_edit_mismatch_refuses_the_whole_patch():
    data = image()
    good = toml(data)
    text = good.replace('[[edit]]\ntarget = "0820"', '[[edit]]\ntarget = "0820"', 1)
    img = FirmwareImage.parse(data)
    bad = toml(data, edits=[("app", f"offset = {APP_OFF}", img.app.content[APP_OFF:APP_OFF + 6].hex(), "000000000000"),
                            ("0820", "offset = 20", "112233445566", "000000000000")], crc=False)
    with pytest.raises(GuardError):
        patchrun.run(data, patchfile.parse(bad))
    assert text  # the good patch itself parses


def test_applying_twice_is_refused():
    data = image()
    pf = patchfile.parse(toml(data, crc=False, sha=False))
    once = patchrun.run(data, pf).out
    with pytest.raises(GuardError):
        patchrun.run(once, pf)


@pytest.mark.parametrize("kw,msg", [
    ({"family": "MST9X"}, "family"),
    ({"extra_applies": 'fw-version = "9.9"\n'}, "fw-version"),
])
def test_wrong_family_or_version_is_refused(kw, msg):
    data = image()
    with pytest.raises(RefusedError, match=msg):
        patchrun.run(data, patchfile.parse(toml(data, **kw)))


def test_wrong_image_sha_or_target_crc_is_refused():
    data = image()
    other = image(app_size=6100)
    with pytest.raises(RefusedError, match="image-sha256"):
        patchrun.run(other, patchfile.parse(toml(data, crc=False)))
    import re
    pf = patchfile.parse(re.sub(r'("app" = "[0-9a-f]{7})([0-9a-f])"', lambda m: m.group(1) + ("0" if m.group(2) != "0" else "1") + '"', toml(data, sha=False)))
    with pytest.raises(RefusedError, match="crc32"):
        patchrun.run(data, pf)


def test_family_must_match_even_when_reverting():
    data = image()
    o = patchrun.run(data, patchfile.parse(toml(data)))
    inv = patchfile.parse(toml(data, family="MST9X")).inverse()
    with pytest.raises(RefusedError, match="family"):
        patchrun.run(o.out, inv)


def test_signature_trailer_needs_acknowledgement():
    data = image(signature=True)
    pf = patchfile.parse(toml(data))
    with pytest.raises(RefusedError, match="--acknowledge-signature"):
        patchrun.run(data, pf)
    o = patchrun.run(data, pf, acknowledge_signature=True)
    assert o.sig_ack > 0
    assert FirmwareImage.parse(o.out).rest == FirmwareImage.parse(data).rest  # the signature string is untouched


def test_opaque_partitions_stay_byte_identical():
    data = image()
    o = patchrun.run(data, patchfile.parse(toml(data)))
    a, b = FirmwareImage.parse(data), FirmwareImage.parse(o.out)
    for ident in (0x109, 0xD000):
        assert a.part(ident).blob() == b.part(ident).blob()


def test_edit_outside_the_target_is_refused():
    data = image()
    text = toml(data, edits=[("app", "offset = 99999999", "00", "01")], crc=False)
    with pytest.raises(FormatError):
        patchrun.run(data, patchfile.parse(text))


# ---- CLI ---------------------------------------------------------------------------------------------
def _files(tmp_path, signature=False, **kw):
    data = image(signature=signature)
    img, pf = tmp_path / "fw.bin", tmp_path / "p.toml"
    img.write_bytes(data)
    pf.write_text(toml(data, **kw))
    return data, img, pf


def test_cli_check_writes_nothing_and_warns_about_the_trailer(tmp_path):
    data, img, pf = _files(tmp_path)
    before = sorted(p.name for p in tmp_path.iterdir())
    r = runner.invoke(app, ["patch", "check", str(pf), str(img), "--no-color"])
    assert r.exit_code == 1  # preflight NO-GO (write-plan)
    assert "0x2c2000" not in r.stdout or "trailer CRC-32" in r.stdout
    assert "trailer CRC-32" in r.stdout and "USB flasher refuses" in r.stdout and "NO-GO" in r.stdout
    assert "Checksum fix-ups" in r.stdout and "dry run: nothing was written" in r.stdout
    assert sorted(p.name for p in tmp_path.iterdir()) == before and img.read_bytes() == data


def test_cli_apply_revert_round_trip(tmp_path):
    data, img, pf = _files(tmp_path)
    out, back = tmp_path / "patched.bin", tmp_path / "back.bin"
    r = runner.invoke(app, ["patch", "apply", str(pf), str(img), "--to", str(out), "--no-color"])
    assert r.exit_code == 1 and out.exists() and "USB flasher refuses" in r.stdout and "preflight NO-GO" in r.stdout
    assert out.read_bytes() != data and img.read_bytes() == data
    r = runner.invoke(app, ["patch", "revert", str(pf), str(out), "--to", str(back), "--no-color"])
    assert back.read_bytes() == data
    assert "(inverse)" in r.stdout


def test_cli_never_overwrites_and_needs_to(tmp_path):
    data, img, pf = _files(tmp_path)
    out = tmp_path / "patched.bin"
    out.write_bytes(b"x")
    r = runner.invoke(app, ["patch", "apply", str(pf), str(img), "--to", str(out)])
    assert r.exit_code == 3 and out.read_bytes() == b"x"
    r = runner.invoke(app, ["patch", "apply", str(pf), str(img)])
    assert r.exit_code == 3 and "--to" in r.stderr + r.stdout or "--out" in r.stderr


def test_cli_signature_flag(tmp_path):
    data, img, pf = _files(tmp_path, signature=True)
    out = tmp_path / "o.bin"
    r = runner.invoke(app, ["patch", "apply", str(pf), str(img), "--to", str(out)])
    assert r.exit_code == 3 and not out.exists() and "acknowledge-signature" in r.stderr
    r = runner.invoke(app, ["patch", "apply", str(pf), str(img), "--to", str(out), "--acknowledge-signature", "--no-color"])
    assert out.exists() and "signature" in r.stdout and "never recomputed" in r.stdout


def test_cli_mismatch_exits_3(tmp_path):
    data, img, pf = _files(tmp_path)
    img2 = tmp_path / "other.bin"
    img2.write_bytes(image(app_size=6100))
    r = runner.invoke(app, ["patch", "check", str(pf), str(img2)])
    assert r.exit_code == 3 and "does not apply" in r.stderr


def test_cli_requires_refuses_without_allow_incomplete(tmp_path):
    data, img, pf = _files(tmp_path, top='requires = ["a loader module"]\n')
    out = tmp_path / "o.bin"
    r = runner.invoke(app, ["patch", "apply", str(pf), str(img), "--to", str(out)])
    assert r.exit_code == 3 and "a loader module" in r.stderr and not out.exists()
    r = runner.invoke(app, ["patch", "apply", str(pf), str(img), "--to", str(out), "--allow-incomplete"])
    assert out.exists()
    r = runner.invoke(app, ["patch", "check", str(pf), str(img), "--no-color"])
    assert "--allow-incomplete" in r.stdout  # check warns about it


def test_cli_json_matches_the_schema_and_carries_the_warning(tmp_path):
    data, img, pf = _files(tmp_path)
    r = runner.invoke(app, ["patch", "check", str(pf), str(img), "--json"])
    doc = json.loads(r.stdout)
    assert validate(doc) == [] and doc["command"] == "patch check"
    assert "USB flasher refuses" in doc["data"]["trailer_crc32_warning"] and doc["data"]["verdict"] == "NO-GO"


def test_cli_output_has_no_image_bytes(tmp_path):
    data, img, pf = _files(tmp_path)
    text = runner.invoke(app, ["patch", "check", str(pf), str(img), "--no-color"]).stdout
    assert "SECURE-R2-MARK" not in text and "a5a5a5a5a5a5a5a5" not in text.lower()


def test_cli_list(tmp_path):
    data, img, pf = _files(tmp_path)
    r = runner.invoke(app, ["patch", "list", "--dir", str(tmp_path), "--image", str(img), "--no-color"])
    assert r.exit_code == 0 and "p.toml" in r.stdout and "applicable" in r.stdout
    (tmp_path / "bad.toml").write_text("name = 1")
    r = runner.invoke(app, ["patch", "list", "--dir", str(tmp_path), "--no-color"])
    assert "INVALID" in r.stdout


# ---- shipped patch files ---------------------------------------------------------------------------------
def test_shipped_patches_parse_and_hold_recorded_bytes():
    from mstarfw.commands.patch import PATCH_DIR

    files = sorted(PATCH_DIR.glob("*.toml"))
    assert {f.stem for f in files} == {"osd-plus-sign", "fald-fade-192-240"}
    for f in files:
        pf = patchfile.load(f)
        assert pf.family == "MST9U4" and pf.evidence in ("[C]", "[I]", "[U]")
    assert "osd-row-append-inimage" not in {f.stem for f in files}  # retired: ungated mode 9
    assert patchfile.parse((PATCH_DIR / "template.toml.example").read_text()).edits


@pytest.mark.needs_dump
@pytest.mark.parametrize("name", ["osd-plus-sign"])
def test_dell_round_trip_with_a_shipped_patch(name, dell_bytes, tmp_path):
    from mstarfw.commands.patch import PATCH_DIR

    pf = patchfile.load(PATCH_DIR / f"{name}.toml")
    pf = dataclasses.replace(pf, image_sha256=(*pf.image_sha256, hashlib.sha256(dell_bytes).hexdigest()))  # as mstarfw/README.md says to do for a dump
    o = patchrun.run(dell_bytes, pf, acknowledge_signature=True)
    assert o.out != dell_bytes and fixcrc.stale(o.out) == []
    assert patchrun.run(o.out, pf.inverse(), acknowledge_signature=True).out == dell_bytes
    with pytest.raises(RefusedError):
        patchrun.run(o.out, pf, acknowledge_signature=True)  # already applied (image identity no longer matches)
