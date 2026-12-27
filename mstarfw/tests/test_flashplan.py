import json

import pytest
from typer.testing import CliRunner

from mstarfw.cli import app
from mstarfw.core import containers
from mstarfw.image import extract, flashplan

runner = CliRunner()


def test_identical_images(synth):
    p = flashplan.plan(synth, synth)
    assert p["counts"]["sectors"] == 0 and "nothing to flash" in flashplan.render(p)


def test_replace_partition_touches_trailer_and_is_programmer_only(synth):
    img = containers.parse_image(synth)
    new = bytearray(img.partitions[0x810].content)
    new[20] ^= 0x55
    mod, _ = extract.replace_partition(synth, 0x810, bytes(new), allow_resize=True)
    p = flashplan.plan(synth, mod)
    t = p["touches"]
    # the sector holding the end of 0109 also holds the next partitions, so it is flagged though 0109 bytes are unchanged
    assert t["trailer"]
    assert p["counts"]["programmer"] >= 1
    text = flashplan.render(p)
    assert "EXTERNAL SPI PROGRAMMER ONLY" in text and "Nothing was written" in text


def test_secure_r2_and_boot_range_and_table_flags(synth):
    img = containers.parse_image(synth)
    r2 = img.partitions[0x109].entry
    a = bytearray(synth)
    a[r2.address + 5] ^= 1
    p = flashplan.plan(synth, bytes(a))
    assert p["touches"]["secure_r2_0109"] and p["counts"]["programmer"] == 1
    b = bytearray(synth)
    b[img.table_at + 20] ^= 1
    p = flashplan.plan(synth, bytes(b))
    assert p["touches"]["partition_table"] and p["touches"]["boot_checked"]
    assert p["sectors"][0]["route"] == flashplan.USB_BOOT
    c = bytearray(synth)
    c[0x100] ^= 1
    p = flashplan.plan(synth, bytes(c))
    assert p["touches"]["below_0x30000"] and p["counts"]["programmer"] == 1


def test_plain_sector_goes_over_usb():
    data = bytearray(0x400000)
    data[:0] = b""
    from mstarfw import synthetic

    base = synthetic.build_image()
    big = bytearray(base) + b"\xff" * (0x400000 - len(base))
    mod = bytearray(big)
    mod[0x350000:0x350010] = b"\x01" * 16
    p = flashplan.plan(bytes(big), bytes(mod))
    assert p["counts"] == {**p["counts"], "sectors": 1, "usb": 1, "programmer": 0, "page_programs": 1}
    assert p["sectors"][0]["route"] == flashplan.USB
    assert p["estimate_seconds"]["write_only"][0] > 0
    assert "whole change set is in sectors the USB flasher accepts" in flashplan.render(p)


def test_runs_group_and_byte_mode():
    base = bytes([0xFF]) * 0x1000000
    from mstarfw import synthetic

    s = synthetic.build_image()
    base = s + base[len(s):]
    mod = bytearray(base)
    for a in (0x350000, 0x351000, 0x353000):
        mod[a] = 0
    mod[0x950000] = 0
    p = flashplan.plan(base, bytes(mod))
    assert [r["sectors"] for r in p["runs"]] == [2, 1, 1]
    last = p["sectors"][-1]
    assert last["byte_per_command"] and last["non_ff_bytes"] == 1


def test_cli(tmp_path, synth):
    a = tmp_path / "a.bin"
    b = tmp_path / "b.bin"
    a.write_bytes(synth)
    m = bytearray(synth)
    m[0x20000] ^= 1
    b.write_bytes(bytes(m))
    r = runner.invoke(app, ["flash-plan", str(a), str(b), "--json"])
    assert r.exit_code == 0 and json.loads(r.output)["touches"]["below_0x30000"]
    assert "EXTERNAL" in runner.invoke(app, ["flash-plan", str(a), str(b)]).output


@pytest.mark.slow
@pytest.mark.needs_dump
def test_real_dump_resource_replace_plan(dell_bytes):
    img = containers.parse_image(dell_bytes)
    c = bytearray(img.partitions[0x820].content)
    c[100] ^= 1
    mod, _ = extract.replace_partition(dell_bytes, 0x820, bytes(c), acknowledge_possible_signature=True)
    p = flashplan.plan(dell_bytes, mod)
    assert p["touches"]["trailer"] and p["counts"]["programmer"] >= 1
    assert p["boot_checked_range"] == [0x30080, 0x15E474]
