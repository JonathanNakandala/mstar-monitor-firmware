"""EDID find / parse / summary on a synthetic block, and the real KTC / GP27U images when present."""

import json

import pytest
from typer.testing import CliRunner

from imagelib import GP27U, KTC
from mstarfw.cli import app
from mstarfw.formats import edid
from mstarfw.image import edidscan

runner = CliRunner()


def make_edid(mfg="ABC", product=0x1234, name="TESTMON", ext=0, week=5, year=2022) -> bytes:
    b = bytearray(128)
    b[0:8] = edid.MAGIC
    m = sum((ord(c) - 64) << s for c, s in zip(mfg, (10, 5, 0)))
    b[8:10] = m.to_bytes(2, "big")
    b[10:12] = product.to_bytes(2, "little")
    b[12:16] = (7).to_bytes(4, "little")
    b[16], b[17], b[18], b[19], b[21], b[22], b[126] = week, year - 1990, 1, 4, 60, 34, ext
    # 3840x2160, 533.25 MHz, h blank 160, v blank 62
    d = bytearray(18)
    d[0:2] = (53325).to_bytes(2, "little")
    d[2], d[3], d[4] = 3840 & 255, 160 & 255, (3840 >> 8) << 4 | (160 >> 8)
    d[5], d[6], d[7] = 2160 & 255, 62, (2160 >> 8) << 4 | (62 >> 8)
    b[54:72] = d
    n = bytearray(18)
    n[3] = 0xFC
    n[5:18] = (name + "\n").encode().ljust(13)
    b[72:90] = n
    b[127] = (-sum(b[:127])) % 256
    return bytes(b)


def test_parse_fields():
    e = edid.parse(make_edid(), 0x40)
    assert (e.manufacturer, e.product, e.year, e.week, e.name, e.checksum_ok, e.offset) == ("ABC", 0x1234, 2022, 5, "TESTMON", True, 0x40)
    assert e.timings[0].as_dict()["mode"] == "3840x2160@60.0"
    assert (e.width_cm, e.height_cm) == (60, 34)


def test_find_and_summary_skip_bad_checksum():
    good = make_edid()
    bad = bytearray(make_edid(name="BAD"))
    bad[127] ^= 1
    buf = b"\xaa" * 10 + good + b"\x00" * 7 + good + bytes(bad)
    found = edid.find(buf)
    assert len(found) == 3 and sum(e.checksum_ok for e in found) == 2
    rows = edid.summary(found)
    assert len(rows) == 1 and rows[0]["count"] == 2 and rows[0]["name"] == "TESTMON"
    assert len(edid.summary(found, valid_only=False)) == 2


def test_parse_rejects_non_edid():
    with pytest.raises(ValueError):
        edid.parse(b"\x00" * 128)


def test_cli_edid_on_a_raw_file(tmp_path):
    f = tmp_path / "blob.bin"
    f.write_bytes(b"\x11" * 64 + make_edid(name="CLI") + b"\x22" * 64)
    r = runner.invoke(app, ["edid", str(f), "--json"])
    assert r.exit_code == 0, r.output
    d = json.loads(r.output)["data"]
    assert d["blocks"] == 1 and d["edids"][0]["name"] == "CLI"


@pytest.mark.needs_dump
@pytest.mark.parametrize("p,model", [(KTC, "M27P20P"), (GP27U, "GP27-FUS")])
def test_real_images_report_the_product_edid_of_the_input_chip_partition(p, model):
    """The products' EDIDs are in partition 010F, released for reading on the listed images (REL-9)."""
    r = runner.invoke(app, ["edid", str(p), "--json"])
    assert r.exit_code == 0, r.output
    d = json.loads(r.output)["data"]
    assert model in [e["name"] for e in d["edids"]]
    # these listed files have a record for the key area of bank 0, so the start-up area is read without it; bank 1 has none: closed whole
    assert d["scan"]["regions"] == ["boot", "application", "partition 010f"]
    assert {"boot 0x101a3+0x1a1", "boot 0x20080+0x10000"} <= {s["name"] for s in d["scan"]["skipped"]}
    boot = edidscan.plan(p.read_bytes()).regions[0].data
    assert boot[0x101A3:0x101A3 + 0x1A1].count(0) == 0x1A1 and boot[0x20080:0x30080].count(0) == 0x10000
    assert sum(s["name"].startswith("010f block ") for s in d["scan"]["skipped"]) >= 3
