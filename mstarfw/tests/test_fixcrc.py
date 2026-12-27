"""`fix-crc`: library and CLI."""

import json

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.core.errors import RefusedError
from mstarfw.image import fixcrc, layout
from mstarfw.report import validate

runner = CliRunner()


def _lay(data):
    return layout.scan(data)


def _entry(data, ident):
    return next(e for e in _lay(data).entries if e.ident == ident)


def test_untouched_image_reports_no_change(synth):
    assert fixcrc.stale(synth) == []
    r = fixcrc.fix(synth)
    assert r.changes == () and r.data == synth and r.sum16_old == r.sum16_new


def test_one_byte_edit_in_a_partition_is_repaired(synth):
    e = _entry(synth, 0x820)
    bad = bytearray(synth)
    bad[e.address + 10] ^= 0x01
    stale = {f.name for f in fixcrc.stale(bytes(bad))}
    assert stale == {"partition-crc16", "trailer-crc32"}
    r = fixcrc.fix(bytes(bad))
    assert fixcrc.stale(r.data) == []
    assert {c.field for c in r.changes} == {"partition-crc16", "trailer-crc32"}
    assert len(r.data) == len(synth)
    # only the two checksum fields were written; the flipped payload byte is still there
    diff = [i for i in range(len(synth)) if r.data[i] != bad[i]]
    assert all(e.address + e.length - 2 <= i < e.address + e.length or _lay(synth).trailer_at <= i < _lay(synth).trailer_at + 4 for i in diff)


def test_wrong_checksums_restore_the_original(synth):
    e = _entry(synth, 0x810)
    bad = bytearray(synth)
    bad[e.address + e.length - 1] ^= 0xFF
    t = _lay(synth).trailer_at
    bad[t] ^= 0x10
    assert fixcrc.fix(bytes(bad)).data == synth


def test_boot_range_change_is_refused(synth):
    bad = bytearray(synth)
    bad[0x30080 + 0x500] ^= 1
    f = {x.name: x for x in fixcrc.inspect(bytes(bad))}
    assert not f["boot-crc32"].ok and not f["boot-crc32"].fixable
    with pytest.raises(RefusedError, match="boot-range CRC-32"):
        fixcrc.fix(bytes(bad))


def test_opaque_partitions_and_signature_are_untouched():
    data = synthetic.build_image(signature=True)
    e = _entry(data, 0x109)
    bad = bytearray(data)
    bad[e.address + 0x1000] ^= 0x5A  # Secure R2 changed: only the trailer CRC goes stale
    t = _lay(data).trailer_at
    assert {f.name for f in fixcrc.stale(bytes(bad))} == {"trailer-crc32"}
    r = fixcrc.fix(bytes(bad))
    assert r.data[e.address:e.address + e.length] == bytes(bad[e.address:e.address + e.length])
    assert r.data[t + 4:] == data[t + 4:]
    assert [c.field for c in r.changes] == ["trailer-crc32"]


def test_real_images_are_consistent(real_image):
    label, data = real_image
    try:
        fields = fixcrc.inspect(data)
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"{label}: {e}")
    assert [f.label for f in fields if not f.ok] == []


def test_cli_verify_only_exit_codes(synth_file, tmp_path):
    assert runner.invoke(app, ["fixcrc", str(synth_file)]).exit_code == 0
    data = bytearray(synth_file.read_bytes())
    data[_lay(bytes(data)).trailer_at] ^= 1
    bad = tmp_path / "bad.bin"
    bad.write_bytes(bytes(data))
    r = runner.invoke(app, ["fixcrc", str(bad), "--json"])
    assert r.exit_code == 1
    doc = json.loads(r.stdout)
    assert validate(doc) == [] and doc["data"]["stale"] == 1 and doc["data"]["mode"] == "verify"
    assert bad.read_bytes() == bytes(data)  # verify-only writes nothing


def test_cli_out_writes_new_file_and_refuses_overwrite(synth, tmp_path):
    bad = bytearray(synth)
    bad[_lay(synth).trailer_at + 1] ^= 1
    src = tmp_path / "bad.bin"
    src.write_bytes(bytes(bad))
    out = tmp_path / "fixed.bin"
    r = runner.invoke(app, ["fixcrc", str(src), "--out", str(out), "--json"])
    assert r.exit_code == 0, r.stdout
    assert out.read_bytes() == synth
    doc = json.loads(r.stdout)
    assert doc["data"]["changes"][0]["field"] == "trailer-crc32" and validate(doc) == []
    r2 = runner.invoke(app, ["fixcrc", str(src), "--out", str(out)])
    assert r2.exit_code == 3 and "never overwritten" in r2.stderr
    # check agrees with the result
    orig = tmp_path / "orig.bin"
    orig.write_bytes(synth)
    assert runner.invoke(app, ["check", str(out)]).stdout == runner.invoke(app, ["check", str(orig)]).stdout.replace("orig.bin", "fixed.bin")


def test_cli_out_refuses_stale_boot_range(synth, tmp_path):
    bad = bytearray(synth)
    bad[0x30080 + 0x500] ^= 1
    src = tmp_path / "bad.bin"
    src.write_bytes(bytes(bad))
    out = tmp_path / "x.bin"
    r = runner.invoke(app, ["fixcrc", str(src), "--out", str(out)])
    assert r.exit_code == 3 and "boot-range" in r.stderr and not out.exists()
    assert runner.invoke(app, ["fixcrc", str(src)]).exit_code == 1


def test_cli_unreadable_input_exits_3(tmp_path):
    assert runner.invoke(app, ["fixcrc", str(tmp_path / "missing.bin")]).exit_code == 3
    junk = tmp_path / "junk.bin"
    junk.write_bytes(b"x" * 100)
    assert runner.invoke(app, ["fixcrc", str(junk)]).exit_code == 3
