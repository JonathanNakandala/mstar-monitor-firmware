import json

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.core import containers
from mstarfw.core.checksums import crc32_boot
from mstarfw.image import lint

runner = CliRunner()


def codes(rep, level=None):
    return {f.code for f in rep.findings if level is None or f.level == level}


def test_clean_synthetic_has_no_failures(synth):
    rep = lint.lint(synth)
    assert rep.exit_code <= 1, [f for f in rep.findings if f.level == "fail"]
    assert "boot-crc32" in codes(rep, "ok") and "app-inflate" in codes(rep, "ok") and "trailer-crc32" in codes(rep, "ok")
    assert rep.sum16 == sum(synth) & 0xFFFF


def test_boot_crc_corruption_fails(synth):
    img = containers.parse_image(synth)
    b = bytearray(synth)
    b[img.prefix + 0x100] ^= 1  # inside the boot-checked prefix
    rep = lint.lint(bytes(b))
    assert rep.exit_code == 2 and "boot-crc32" in codes(rep, "fail")


def test_partition_crc_and_marker(synth):
    img = containers.parse_image(synth)
    p = img.partitions[0x810]
    b = bytearray(synth)
    b[p.entry.address + p.entry.length - 1] ^= 0xFF  # CRC-16 byte
    rep = lint.lint(bytes(b))
    assert "part-0810" in codes(rep, "fail")
    b = bytearray(synth)
    b[p.entry.address + len(p.stream) + 4] = 0  # BE EF
    assert "part-0810" in codes(lint.lint(bytes(b)), "fail")


def test_trailer_crc_is_a_warning_not_a_failure(synth):
    img = containers.parse_image(synth)
    b = bytearray(synth)
    b[img.trailer_at] ^= 0xFF
    rep = lint.lint(bytes(b))
    assert "trailer-crc32" in codes(rep, "warn") and rep.exit_code == 1


def test_app_stream_corruption(synth):
    img = containers.parse_image(synth)
    b = bytearray(synth)
    b[img.app_start + 3] ^= 0xFF
    rep = lint.lint(bytes(b))
    assert rep.exit_code == 2


def test_oversize_and_garbage():
    assert lint.lint(b"\0" * 100).exit_code == 2
    big = bytearray(synthetic.build_image()) + bytes(lint.FLASH_SIZE)
    assert "image-size" in codes(lint.lint(bytes(big)), "fail")


def test_signature_flag():
    rep = lint.lint(synthetic.build_image(signature=True))
    assert "possible-signature" in codes(rep)
    assert "possible-signature" not in codes(lint.lint(synthetic.build_image()))


def test_against_flags_0109_and_boot_range(synth):
    img = containers.parse_image(synth)
    r2 = img.partitions[0x109].entry
    b = bytearray(synth)
    b[r2.address + 0x1000] ^= 1
    rep = lint.lint(bytes(b), synth)
    assert "against-0109" in codes(rep, "fail") and rep.exit_code == 2
    assert rep.diff["ranges"] == [[r2.address + 0x1000, r2.address + 0x1001]]
    b = bytearray(synth)
    b[img.app_start + 10] ^= 1
    rep = lint.lint(bytes(b), synth)
    assert "against-boot-checked" in codes(rep, "warn") and "against-0109" not in codes(rep)


def test_against_identical(synth):
    rep = lint.lint(synth, synth)
    assert "against" in codes(rep, "ok") and rep.diff["changed_bytes"] == 0


def test_against_below_floor(synth):
    b = bytearray(synth)
    b[0x20000] ^= 1
    assert "against-below-0x30000" in codes(lint.lint(bytes(b), synth), "fail")


def test_cli_exit_codes_and_json(tmp_path, synth):
    good = tmp_path / "a.bin"
    good.write_bytes(synth)
    bad = tmp_path / "b.bin"
    bad.write_bytes(b"\0" * 64)
    r = runner.invoke(app, ["check", str(good), "--json"])
    d = json.loads(r.output)
    assert r.exit_code == d["exit_code"] and r.exit_code in (0, 1)
    assert runner.invoke(app, ["check", str(bad)]).exit_code == 2
    r = runner.invoke(app, ["check", str(good), "--against", str(good)])
    assert "identical" in r.output
    assert good.read_bytes() == synth  # never modified


def test_crc_helper_matches_descriptor(synth):
    img = containers.parse_image(synth)
    assert crc32_boot(synth[img.prefix:img.end]) == img.desc[5]


@pytest.mark.slow
@pytest.mark.needs_dump
def test_real_dell_dump_lints_clean(dell_bytes):
    rep = lint.lint(dell_bytes)
    assert rep.exit_code <= 1, [f.as_dict() for f in rep.findings if f.level != "ok"]
    ids = codes(rep)
    assert {"boot-crc32", "app-inflate", "trailer-crc32", "possible-signature"} <= ids
    boot = next(f for f in rep.findings if f.code == "boot-crc32")
    assert boot.level == "ok" and "0xefe7399d" in boot.message
    assert rep.layout.boot_range == (0x30080, 0x15E474)
    assert rep.sum16 == sum(dell_bytes) & 0xFFFF
    assert len(dell_bytes) == lint.FLASH_SIZE and "image-size" in codes(rep, "ok")


@pytest.mark.slow
@pytest.mark.needs_dump
def test_real_dell_dump_against_itself(dell_bytes):
    assert lint.lint(dell_bytes, dell_bytes).diff["changed_bytes"] == 0
