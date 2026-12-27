"""`mstarfw edid dump` / `edid read` and the full EDID decode, on EDIDs built in this file (no real monitor or firmware data)."""

import json
import subprocess
from pathlib import Path

import pytest
from tests.conftest import REPO
from typer.testing import CliRunner

from mstarfw.cli import app
from mstarfw.formats import edid_full

runner = CliRunner()
HDR_CODE = 96  # 50 * 2**(96/32) = 400 nits


def cta_block(*, bad_checksum: bool = False) -> bytes:
    blocks = bytes([0x42, 0x90, 0x61])  # video: native VIC 16, VIC 97
    blocks += bytes([0x67, 0x03, 0x0C, 0x00, 0x10, 0x00, 0x30, 60])  # HDMI VSDB: 1.0.0.0, DC 30/36, 300 MHz
    blocks += bytes([0x67, 0xD8, 0x5D, 0xC4, 0x01, 120, 0x80, 0x00])  # HDMI Forum VSDB: 600 MHz, SCDC
    blocks += bytes([0xE6, 0x06, 0x05, 0x01, HDR_CODE, HDR_CODE, 0x80])  # HDR static: SDR + PQ
    blocks += bytes([0xE3, 0x05, 0xE0, 0x00])  # colorimetry: BT2020 cYCC, YCC, RGB
    b = bytearray(128)
    b[0], b[1], b[2], b[3] = 0x02, 3, 4 + len(blocks), 0x70
    b[4 : 4 + len(blocks)] = blocks
    b[127] = (-sum(b[:127])) % 256
    if bad_checksum:
        b[127] ^= 0x55
    return bytes(b)


def make_edid(name="SYNTH27", serial_text="SECRET123456", ext=True, ext_blob=None, week=5, mfg="SYN") -> bytes:
    b = bytearray(128)
    b[0:8] = edid_full.base.MAGIC
    b[8:10] = sum((ord(c) - 64) << s for c, s in zip(mfg, (10, 5, 0))).to_bytes(2, "big")
    b[10:12] = (0x1234).to_bytes(2, "little")
    b[12:16] = (0xDEADBEEF).to_bytes(4, "little")
    b[16], b[17], b[18], b[19], b[20], b[126] = week, 2022 - 1990, 1, 4, 0xB5, 1 if ext else 0
    d = bytearray(18)
    d[0:2], d[2], d[3], d[4] = (53325).to_bytes(2, "little"), 3840 & 255, 160, (3840 >> 8) << 4
    d[5], d[6], d[7] = 2160 & 255, 62, (2160 >> 8) << 4
    b[54:72] = d
    for at, tag, text in ((72, 0xFC, name), (90, 0xFF, serial_text)):
        n = bytearray(18)
        n[3] = tag
        n[5:18] = (text + "\n").encode().ljust(13)
        b[at : at + 18] = n
    r = bytearray(18)
    r[3], r[5:10] = 0xFD, bytes([48, 144, 30, 140, 60])
    b[108:126] = r
    b[127] = (-sum(b[:127])) % 256
    return bytes(b) + ((ext_blob or cta_block()) if ext else b"")


@pytest.fixture()
def image(tmp_path):
    p = tmp_path / "synthetic_image.bin"
    p.write_bytes(b"\x11" * 33 + make_edid() + b"\x22" * 50 + make_edid(name="SECOND", ext=False) + b"\x33" * 20)
    return p


def j(*argv):
    r = runner.invoke(app, [*argv, "--json"])
    return r, (json.loads(r.stdout) if r.stdout.strip().startswith("{") else None)


def test_decode_cta_and_base_fields():
    d = edid_full.decode(make_edid())
    assert d["checksum_ok"] and d["all_checksums_ok"] and d["version"] == "1.4" and d["digital"] and d["bit_depth"] == 10
    assert d["dtds"][0]["h"] == 3840 and d["dtds"][0]["refresh_hz"] == 60.0
    assert d["range_limits"] == {"v_hz": [48, 144], "h_khz": [30, 140], "max_pixel_clock_mhz": 600}
    c = d["ext_blocks"][0]
    assert c["kind"] == "CTA-861" and c["vics"] == [16, 97] and c["native_vics"] == [16]
    assert c["hdmi"] == {"phys_addr": "1.0.0.0", "deep_color": ["30", "36"], "max_tmds_mhz": 300}
    assert c["hdmi_forum"]["max_tmds_mhz"] == 600 and c["hdmi_forum"]["scdc"]
    assert c["hdr"]["eotf"] == ["SDR", "ST2084-PQ"] and c["hdr"]["max_nits"] == 400
    assert c["colorimetry"] == ["BT2020cYCC", "BT2020YCC", "BT2020RGB"]


def test_serial_class_never_carries_the_value():
    d = edid_full.decode(make_edid())
    assert d["serial"] == {"class": "value", "shape": "AAAAAA999999", "has_int": True, "has_text": True}
    assert "SECRET" not in json.dumps(d) and "deadbeef" not in json.dumps(d).lower()
    assert edid_full.serial_class(0, None)["class"] == "none" and edid_full.serial_class(0, "00000000")["class"] == "placeholder"


def test_range_limits_use_the_edid14_offsets():
    b = bytearray(make_edid(ext=False))
    b[108 + 4] = 0x0A  # horizontal and vertical maximum + 255
    b[127] = (-sum(b[:127])) % 256
    assert edid_full.decode(bytes(b))["range_limits"]["h_khz"] == [30, 395] and edid_full.decode(bytes(b))["range_limits"]["v_hz"] == [48, 399]


def test_displayid_tiled_topology_block():
    b = bytearray(128)
    b[0], b[1], b[2] = 0x70, 0x12, 5 + 3 + 22 - 5
    tiled = bytes([0x80, 0x10 | 0x01, 0x00, 0x00]) + (1919).to_bytes(2, "little") + (2159).to_bytes(2, "little") + bytes(14)
    b[5:8] = bytes([0x12, 0x00, len(tiled)])
    b[8 : 8 + len(tiled)] = tiled
    b[127] = (-sum(b[:127])) % 256
    x = edid_full.decode(make_edid(ext_blob=bytes(b)))["ext_blocks"][0]
    assert x["kind"] == "DisplayID" and x["blocks"] == ["tiled-topology"]
    assert x["tiled"] == {"tiles": [2, 2], "tile_px": [1920, 2160], "single_enclosure": True}


def test_read_cli_decodes_without_the_serial(tmp_path):
    f = tmp_path / "e.bin"
    f.write_bytes(make_edid())
    r, doc = j("edid", "read", str(f))
    assert r.exit_code == 0, r.output
    e = doc["data"]["edid"]
    assert doc["command"] == "edid read" and e["name"] == "SYNTH27" and e["all_checksums_ok"] and e["trailing_bytes"] == 0
    assert "SECRET" not in r.stdout
    t = runner.invoke(app, ["edid", "read", str(f)])
    assert t.exit_code == 0 and "SYNTH27" in t.stdout and "SECRET" not in t.stdout and "value not shown" in t.stdout


def test_read_cli_reports_bad_checksums_as_findings(tmp_path):
    f = tmp_path / "bad.bin"
    f.write_bytes(make_edid(ext_blob=cta_block(bad_checksum=True)))
    r, doc = j("edid", "read", str(f))
    assert r.exit_code == 1 and {x["code"] for x in doc["findings"]} == {"ext-checksum"}
    b = bytearray(make_edid(ext=False))
    b[127] ^= 1
    f.write_bytes(bytes(b))
    r, doc = j("edid", "read", str(f))
    assert r.exit_code == 1 and doc["findings"][0]["code"] == "base-checksum"


@pytest.mark.parametrize("blob,needle", [(b"", "truncated"), (make_edid()[:100], "truncated"), (make_edid()[:128], "announces 1 extension"),
                                         (b"\x01" * 256, "header"), (make_edid(ext=False) + b"\x00" * 5, "multiple of 128")])
def test_read_cli_rejects_truncated_or_invalid_files(tmp_path, blob, needle):
    f = tmp_path / "x.bin"
    f.write_bytes(blob)
    r, doc = j("edid", "read", str(f))
    assert r.exit_code == 3 and needle in doc["error"]["message"], doc


def test_read_warns_about_trailing_whole_blocks(tmp_path):
    f = tmp_path / "t.bin"
    f.write_bytes(make_edid(ext=False) + bytes(128))
    r, doc = j("edid", "read", str(f))
    assert r.exit_code == 1 and doc["findings"][0]["code"] == "trailing-bytes" and doc["data"]["edid"]["trailing_bytes"] == 128


def test_dump_then_read_round_trips(image, tmp_path):
    out = tmp_path / "out" / "first.bin"
    r, doc = j("edid", "dump", str(image), "--index", "0", "-o", str(out))
    assert r.exit_code == 0, r.output
    assert out.read_bytes() == make_edid() and doc["data"]["files"][0]["bytes"] == 256 and doc["data"]["index"] == 0
    r2, doc2 = j("edid", "read", str(out))
    assert r2.exit_code == 0 and doc2["data"]["edid"].pop("trailing_bytes") == 0
    assert doc2["data"]["edid"] == doc["data"]["edid"] == edid_full.decode(make_edid())
    r3, d3 = j("edid", "dump", str(image), "--index", "1", "-o", str(tmp_path / "second.bin"))
    assert (tmp_path / "second.bin").read_bytes() == make_edid(name="SECOND", ext=False) and d3["data"]["files"][0]["bytes"] == 128


def test_dump_refuses_to_overwrite_without_force(image, tmp_path):
    out = tmp_path / "keep.bin"
    out.write_bytes(b"precious")
    r, doc = j("edid", "dump", str(image), "--index", "0", "-o", str(out))
    assert r.exit_code == 3 and "--force" in doc["error"]["message"] and out.read_bytes() == b"precious"
    r, _ = j("edid", "dump", str(image), "--index", "0", "-o", str(out), "--force")
    assert r.exit_code == 0 and out.read_bytes() == make_edid()


def test_dump_split_writes_one_file_per_block(image, tmp_path):
    out = tmp_path / "s.bin"
    r, doc = j("edid", "dump", str(image), "--index", "0", "-o", str(out), "--split")
    assert r.exit_code == 0
    base, ext = tmp_path / "s.base.bin", tmp_path / "s.ext1.bin"
    assert base.read_bytes() + ext.read_bytes() == make_edid() and not out.exists()
    assert [f["block"] for f in doc["data"]["files"]] == [0, 1]


def test_dump_unknown_index_and_default_folder(image, tmp_path, monkeypatch):
    r, doc = j("edid", "dump", str(image), "--index", "9", "-o", str(tmp_path / "n.bin"))
    assert r.exit_code == 3 and "no EDID with index 9" in doc["error"]["message"]
    from mstarfw.commands import edid as cmd

    monkeypatch.setattr(cmd.library, "find_repo", lambda *a, **k: tmp_path)
    r, doc = j("edid", "dump", str(image), "--index", "1")
    assert r.exit_code == 0 and Path(doc["data"]["files"][0]["path"]).parent == tmp_path / ".mstarfw" / "edid"


def test_dump_never_writes_to_tracked_or_unignored_repo_paths(image):
    if subprocess.run(["git", "ls-files", "--error-unmatch", "README.md"], cwd=REPO, capture_output=True).returncode:
        pytest.skip("not a git work tree with README.md tracked")
    tracked = REPO / "README.md"
    before = tracked.read_bytes()
    r, doc = j("edid", "dump", str(image), "--index", "0", "-o", str(tracked), "--force")
    assert r.exit_code == 3 and "tracked" in doc["error"]["message"] and tracked.read_bytes() == before
    loose = REPO / "zz_edid_test_output.txt"
    r, doc = j("edid", "dump", str(image), "--index", "0", "-o", str(loose))
    assert r.exit_code == 3 and "not ignored" in doc["error"]["message"] and not loose.exists()


def test_list_masks_serials_and_numbers_the_blocks(image):
    r, doc = j("edid", str(image))
    d = doc["data"]
    assert d["blocks"] == 2 and [e["index"] for e in d["edids"]] == [0, 1] and d["scan"]["mode"] == "raw-file"
    assert "SECRET" not in r.stdout and "serial_text" not in r.stdout
    t = runner.invoke(app, ["edid", str(image)])
    assert t.exit_code == 0 and "#0" in t.stdout and "SECRET" not in t.stdout


def test_010f_of_an_unlisted_image_is_not_scanned(tmp_path):
    """The release of 010f is per listed image; elsewhere it is only probably input chip firmware and is not read."""
    from mstarfw import synthetic
    from mstarfw.image import edidscan

    data = synthetic.build_image(raw_partitions={0x10F: b"\x00" * 16 + make_edid(name="IN010F") + b"\x00" * 16})
    plan = edidscan.plan(data)
    assert plan.mode == "partition-table" and [r.name for r in plan.regions] == ["application"]
    skipped = {s["name"]: s["reason"] for s in plan.skipped}
    assert "not a listed image" in skipped["partition 010f"] and "never read" in skipped["partition 0109"] and "never read" in skipped["boot-and-pm"]
    assert edidscan.hits(plan) == []
    f = tmp_path / "img.bin"
    f.write_bytes(data)
    r, doc = j("edid", str(f))
    assert r.exit_code == 0 and doc["data"]["blocks"] == 0 and "IN010F" not in r.stdout


def test_raw_scan_leaves_out_the_boot_area_and_protected_partitions(tmp_path):
    """`--raw` reads the file as stored, so it must not find a block placed in a protected partition; the open one is found."""
    from mstarfw import synthetic
    from mstarfw.image import edidscan

    block = make_edid(name="HIDDEN", ext=False)
    img = synthetic.build_image(raw_partitions={0x817: b"\0" * 32 + block + b"\0" * 32, 0x130: b"\0" * 32 + make_edid(name="OPEN", ext=False) + b"\0" * 32})
    assert img.count(block) == 1
    p = tmp_path / "i.bin"
    p.write_bytes(img)
    r = runner.invoke(app, ["edid", str(p), "--raw", "--json"])
    doc = json.loads(r.stdout)["data"]
    assert [e["name"] for e in doc["edids"]] == ["OPEN"]
    assert {"boot-and-pm", "partition 0817", "partition 0109"} <= {s["name"] for s in doc["scan"]["skipped"]}
    assert block not in edidscan.raw_plan(img).regions[0].data
