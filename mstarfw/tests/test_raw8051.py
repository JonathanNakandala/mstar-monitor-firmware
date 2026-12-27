"""Raw banked 8051 flash images: detection, description, lint line, library kind, and the static `zip-then-7z` derivation.

Everything is synthetic (no vendor bytes). The derivation test builds a tiny installer-shaped file: a PE-like prefix, then a ZIP whose
`data.3` member is a 7-Zip archive made by the local 7zz; it is skipped when 7zz is absent. Nothing is executed.
"""

import io
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from mstarfw.image import derive, identify, library, lint, raw8051

BANK = raw8051.BANK


def synthetic_8051(banks: int = 3, common: int = 0x400) -> bytes:
    head = bytes.fromhex("022b7e") + bytes(range(1, 0x40)) * 2
    head = (head + b"XPS 2720\0HH123456789X\0msAudioDAC_Init()\0").ljust(common, b"\x55")
    out = bytearray()
    for i in range(banks):
        w = bytearray(b"\xff" * BANK)
        w[: len(head)] = head
        w[common : common + 8] = bytes([0x60 + i]) * 8  # the banked code differs
        out += w
    return bytes(out)


def test_detect_and_describe():
    d = raw8051.describe(synthetic_8051())
    assert d["windows"] == 3 and d["common_head"] == 0x400 and d["vectors"]["reset"] == "LJMP 0x2b7e"
    assert d["ids"]["model_string"]["text"] == "XPS 2720" and d["note"] == "raw 8051 flash image, no MStar descriptor"
    assert d["window_ends"][0] == 0x408


@pytest.mark.parametrize("data", [b"", bytes(BANK), b"\x02" + bytes(2 * BANK - 1), b"\x02\x00\x00" + b"\xff" * (2 * BANK - 3), synthetic_8051()[:-1]])
def test_not_raw_8051(data):
    assert raw8051.detect(data) is False and raw8051.describe(data) is None


def test_partition_table_magic_excludes():
    d = bytearray(synthetic_8051())
    d[0x2000:0x2008] = raw8051.PART_TABLE_MAGIC
    assert raw8051.detect(bytes(d)) is False


def test_lint_says_raw_8051_and_nothing_fails():
    rep = lint.lint(synthetic_8051())
    codes = {f.code: f for f in rep.findings}
    assert rep.exit_code == 0 and "raw-8051-image" in codes and "raw 8051 flash image, no MStar descriptor" in codes["raw-8051-image"].message
    assert rep.layout.desc is None and rep.layout.table_at is None


def test_identify_and_describe_blob():
    data = synthetic_8051()
    r = identify.identify(data)
    assert r.kind == "unknown" and r.details["fingerprint"]["family"] == "raw-8051" and r.details["fingerprint"]["parsed"] is False
    c = library.describe_blob(data, "X.BIN")
    assert c["family"] == "raw-8051" and c["checks"]["parse"] == "raw-8051" and c["raw8051"]["windows"] == 3 and "partitions" not in c


@pytest.mark.skipif(shutil.which("7zz") is None and shutil.which("7z") is None, reason="needs a local 7-Zip")
def test_derive_zip_then_7z(tmp_path: Path):
    seven = shutil.which("7zz") or shutil.which("7z")
    src = tmp_path / "src"
    src.mkdir()
    img = synthetic_8051()
    (src / "PIRELLI.BIN").write_bytes(img)
    (src / "flasher.exe").write_bytes(b"MZ" + b"MStar ISP Utility - South Bridge GPIO" + b"W25Q32")
    (src / "GPIOAddr.ini").write_text("[Common]\nVendor = ISP\n\n[BOARD_A]\nX=1\n")
    arc = tmp_path / "data.3"
    subprocess.run([seven, "a", "-t7z", "-bd", str(arc) + ".7z", *map(str, src.iterdir())], check=True, capture_output=True)
    buf = io.BytesIO()
    buf.write(b"MZ" + bytes(300))  # a PE-like stub in front of the ZIP
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("data.3", Path(str(arc) + ".7z").read_bytes())
        z.writestr("Version.txt", "Title: Application: TEST Firmware\nVersion: A01\nOEM Version: V1\nComputers: Test: 1\nCreated: 01/02/2013\nLanguages: x\n")
    exe = tmp_path / "setup.exe"
    exe.write_bytes(buf.getvalue())
    before = exe.read_bytes()
    rule = {"method": "zip-then-7z", "zip_member": "data.3", "extract": ["PIRELLI.BIN"], "info_member": "Version.txt", "into": "work/out"}
    got = derive.run(exe, rule, tmp_path)
    assert (tmp_path / "work/out/PIRELLI.BIN").read_bytes() == img and not (tmp_path / "work/out/flasher.exe").exists()
    assert got["files"][0]["path"] == "work/out/PIRELLI.BIN" and exe.read_bytes() == before
    inst = got["installer"]
    assert inst["version_info"]["Version"] == "A01" and inst["ini_sections"] == ["Common", "BOARD_A"] and inst["executed"] is False
    assert "MStar ISP Utility - South Bridge GPIO" in inst["flasher_strings_present"] and "SERDB" not in inst["flasher_strings_present"]
    assert {m["name"] for m in got["members"]} == {"data.3", "Version.txt", "PIRELLI.BIN", "flasher.exe", "GPIOAddr.ini"}
    with pytest.raises(derive.DeriveError):
        derive.run(exe, {**rule, "extract": ["NOPE.BIN"]}, tmp_path)
    with pytest.raises(derive.DeriveError):
        derive.run(exe, {**rule, "into": "../outside"}, tmp_path / "work")
