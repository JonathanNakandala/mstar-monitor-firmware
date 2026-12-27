"""dell_dump.read_image leaves out the areas of a UP2718Q flash dump that no tool here has a reason to look at."""

import pytest
from fwtool import dell_dump


def test_only_the_dell_dump_is_holed(tmp_path):
    for name, holed in (("UP2718Q-full-9.bin", True), ("other.bin", False)):
        path = tmp_path / name
        path.write_bytes(b"\x11" * dell_dump.SIZE)  # synthetic: no vendor bytes
        got = dell_dump.read_image(path)
        assert dell_dump.is_dell_dump(path) is holed
        for start, _ in dell_dump.HOLES:  # the ends of the PM holes are the rebuilt stub head
            assert got[start] == (0xFF if holed else 0x11)


@pytest.mark.parametrize("size", [0x100, 0x12600, 0x30000, dell_dump.SIZE])
def test_the_skipping_reader_never_returns_the_holes(tmp_path, size):
    path = tmp_path / "any.bin"
    path.write_bytes(b"\x11" * size)  # synthetic
    want = bytearray(b"\x11" * size)
    for start, end in dell_dump.HOLES:
        want[start : min(end, size)] = b"\xff" * max(0, min(end, size) - start)
    assert dell_dump.read_skipping(path) == bytes(want)
    assert dell_dump.read_scan(path) == (bytes(want) if size == dell_dump.SIZE else b"\x11" * size)
