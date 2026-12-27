"""unpack / pack: tree round trip, edits, budgets, safety. Trees only go under tmp_path."""

import json

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.core.errors import RefusedError
from mstarfw.image import tree
from mstarfw.image.model import FirmwareImage
from mstarfw.report import validate

runner = CliRunner()


def cli(*args):
    return runner.invoke(app, [str(a) for a in args])


def unpacked(tmp_path, data, name="in.bin"):
    src = tmp_path / name
    src.write_bytes(data)
    d = tmp_path / "tree"
    r = cli("unpack", src, d, "--json")
    assert r.exit_code == 0, r.stdout + r.stderr
    return src, d


def test_unpack_writes_tree_and_manifest(tmp_path, synth):
    src, d = unpacked(tmp_path, synth)
    man = json.loads((d / "manifest.json").read_text())
    img = FirmwareImage.parse(synth)
    assert man["schema"] == tree.SCHEMA and man["source"]["sha256"] == img.sha256()
    assert (d / "application.bin").read_bytes() == img.app.content
    ids = {r["id"]: r for r in man["partitions"]}
    assert ids["0109"]["carried"] and "file" not in ids["0109"] and not (d / "parts/0109.bin").exists()
    assert (d / "parts/0820.bin").read_bytes() == img.part(0x820).content
    assert all({"offset", "length", "codec"} <= r.keys() for r in man["partitions"])
    assert b"SECRET-PM-CODE" not in b"".join(f.read_bytes() for f in d.rglob("*") if f.is_file())


def test_untouched_round_trip_and_verify_original(tmp_path, synth):
    src, d = unpacked(tmp_path, synth)
    r = cli("pack", d, tmp_path / "out.bin", "--verify-original", src, "--json")
    assert r.exit_code == 0, r.stdout
    assert (tmp_path / "out.bin").read_bytes() == synth
    assert validate(json.loads(r.stdout)) == []


def test_pack_refuses_overwrite_and_unknown_base(tmp_path, synth):
    src, d = unpacked(tmp_path, synth)
    (tmp_path / "out.bin").write_bytes(b"x")
    assert cli("pack", d, tmp_path / "out.bin").exit_code == 3
    other = tmp_path / "other.bin"
    other.write_bytes(synthetic.build_dough_like())
    assert cli("pack", d, tmp_path / "o2.bin", "--base", other).exit_code == 3


def test_edited_resource_and_application_flow_into_image(tmp_path, synth):
    src, d = unpacked(tmp_path, synth)
    s = bytearray((d / "parts/0820.bin").read_bytes())
    s[-1] ^= 0x01
    (d / "parts/0820.bin").write_bytes(bytes(s))
    app_bytes = bytearray((d / "application.bin").read_bytes())
    app_bytes[100] ^= 0xFF
    (d / "application.bin").write_bytes(bytes(app_bytes))
    out = tmp_path / "edited.bin"
    r = cli("pack", d, out, "--json")
    assert r.exit_code == 0, r.stdout
    img = FirmwareImage.parse(out.read_bytes())
    assert img.part(0x820).content == bytes(s) and img.app.content == bytes(app_bytes) and all(img.checks().values())
    assert img.part(0x109).blob() == FirmwareImage.parse(synth).part(0x109).blob()
    chk = cli("check", out, "--json")  # `check` accepts the rebuilt image: no failure, same verdict as the untouched original
    assert chk.exit_code == cli("check", src).exit_code and chk.exit_code < 2 and "[FAIL" not in cli("check", out).stdout
    assert cli("pack", d, tmp_path / "v.bin", "--verify-original", src).exit_code == 1  # edited: not identical


def test_budget_overflow_names_partition(tmp_path, synth):
    _, d = unpacked(tmp_path, synth)
    import random

    rnd = random.Random(1)
    (d / "parts/0820.bin").write_bytes(bytes(rnd.randrange(256) for _ in range(40000)))
    r = cli("pack", d, tmp_path / "o.bin")
    assert r.exit_code == 3 and "0820" in r.stderr and "overflows its budget by" in r.stderr
    assert not (tmp_path / "o.bin").exists()


def test_raw_partition_size_change_refused(tmp_path):
    raw = synthetic.make_strings(languages=1, count=3)
    data = synthetic.build_image(raw_partitions={0x900: raw})
    img = FirmwareImage.parse(data)
    assert not img.part(0x900).compressed
    _, d = unpacked(tmp_path, data)
    f = d / "parts/0900.bin"
    if not f.exists():
        pytest.skip("synthetic raw partition is not a resource container")
    f.write_bytes(f.read_bytes() + b"\0")
    assert cli("pack", d, tmp_path / "o.bin").exit_code == 3


def test_signature_trailer_needs_acknowledgement(tmp_path):
    data = synthetic.build_image(signature=True)
    _, d = unpacked(tmp_path, data)
    (d / "application.bin").write_bytes(bytes([(d / "application.bin").read_bytes()[0] ^ 1]) + (d / "application.bin").read_bytes()[1:])
    assert cli("pack", d, tmp_path / "a.bin").exit_code == 3
    assert cli("pack", d, tmp_path / "b.bin", "--acknowledge-possible-signature").exit_code == 0


def test_missing_manifest_is_input_error(tmp_path):
    (tmp_path / "t").mkdir()
    assert cli("pack", tmp_path / "t", tmp_path / "o.bin").exit_code == 3


def test_non_empty_directory_refused(tmp_path, synth):
    src, d = unpacked(tmp_path, synth)
    assert cli("unpack", src, d).exit_code == 3
    assert cli("unpack", src, d, "--force").exit_code == 0


def test_library_budget_error():
    img = FirmwareImage.parse(synthetic.build_image())
    p = img.part(0x820)
    with pytest.raises(RefusedError, match="0820 overflows"):
        tree._budget_check(p, bytes(range(256)) * 400 + bytes(p.slot))


@pytest.mark.needs_dump
def test_every_real_image_round_trips_through_a_tree(real_image, tmp_path):
    label, data = real_image
    src, d = unpacked(tmp_path, data, f"{label}.bin")
    out = tmp_path / "out.bin"
    r = cli("pack", d, out, "--verify-original", src)
    assert r.exit_code == 0, (label, r.stdout[-400:], r.stderr)
    assert out.read_bytes() == data
