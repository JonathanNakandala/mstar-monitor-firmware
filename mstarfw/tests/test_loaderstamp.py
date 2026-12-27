"""sboot loader stamp reader: synthetic images, plus the real images when present."""

import pytest

from imagelib import real_image_paths
from mstarfw import synthetic
from mstarfw.image import identify, loaderstamp

STAMP = b"MSVC0000S3\x00SBT_YYMMDD00536735000"


def test_stamp_is_32_bytes_and_parses():
    assert len(STAMP) == 32
    s = loaderstamp.parse_stamp(STAMP, 5)
    assert (s.type, s.id, s.version, s.date, s.changelist, s.reserve) == ("00", "00S3", "SBT_", "YYMMDD", "00536735", "000")
    assert loaderstamp.parse_stamp(STAMP[:-1]) is None
    assert loaderstamp.parse_stamp(b"XSVC" + STAMP[4:]) is None


def test_header_relative_and_copies():
    data = bytearray(0x30000)
    data[0xFFE0:0x10000] = STAMP
    data[0x2F000 : 0x2F000 + 32] = STAMP
    s = loaderstamp.find_loader_stamp(bytes(data), 0x10000)
    assert s.offset == 0xFFE0 and s.anchor == "header-relative" and s.copies == (0x2F000,)


def test_scan_fallback_when_header_is_elsewhere():
    data = bytearray(0x20000)
    data[0xFFE0:0x10000] = STAMP
    s = loaderstamp.find_loader_stamp(bytes(data), 0x11000)
    assert s.offset == 0xFFE0 and s.anchor == "scan"


def test_absent_and_late_only():
    assert loaderstamp.find_loader_stamp(bytes(1000)) is None
    late = bytearray(0x50000)
    late[0x45000 : 0x45000 + 32] = STAMP
    assert loaderstamp.find_loader_stamp(bytes(late)) is None


def test_identify_shows_stamp():
    img = bytearray(synthetic.build_image())
    assert "loader_stamp" not in identify.identify(bytes(img)).details
    img[0xFFE0:0x10000] = STAMP
    d = identify.identify(bytes(img)).details["loader_stamp"]
    assert d["offset"] == 0xFFE0 and d["changelist"] == "00536735" and d["copies"] == []


@pytest.mark.slow
@pytest.mark.parametrize("label", ["dell", "lg", "ktc", "gp27u"])
def test_real_images(label):
    p = real_image_paths().get(label)
    if p is None or p.read_bytes().startswith(identify.LFS_PREFIX):
        pytest.skip("image not available")
    s = identify.identify(p).details["loader_stamp"]
    assert s["offset"] == 0xFFE0 and s["changelist"] == "00536735"
