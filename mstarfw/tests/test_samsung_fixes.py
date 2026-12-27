"""Partition tables with 64+ entries are valid (Samsung G5 has 64 and 68); PM banks follow the descriptor (0x11080 on Samsung/LG update images)."""

import struct

import pytest
from typer.testing import CliRunner

from imagelib import REPO
from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.core import containers
from mstarfw.image import facts, fixcrc, identify, layout, pmcode, preflight

runner = CliRunner()
SAM = REPO / "firmware-library/mstar/mst9u4/samsung-odyssey-g5-lc34g55t"
SAMSUNG = {v: next(iter(SAM.glob(f"*_{v}_update-image_*.bin")), None) for v in ("1005.3", "1012.1")}
needs_samsung = pytest.mark.skipif(not all(SAMSUNG.values()), reason="Samsung G5 images absent")


def _many(n: int) -> bytes:
    return synthetic.build_image(raw_partitions={0x2000 + i: bytes([i]) * 16 for i in range(n)})


@pytest.mark.parametrize("n", [62, 70, 120])
def test_large_partition_tables_are_accepted(n):
    data = _many(n)
    lay = layout.scan(data)
    assert len(lay.entries) == n + 2 + 4 and not [x for x in lay.notes if x[0] == layout.FAIL]
    assert [x for x in lay.notes if x[1] == "table-count" and x[0] == layout.WARN]
    assert all(c.status != preflight.FAIL for c in preflight.run(data))
    assert fixcrc.fix(data).data == data


def test_small_tables_have_no_count_note():
    assert not [x for x in layout.scan(synthetic.build_image()).notes if x[1] == "table-count"]


def test_count_beyond_capacity_still_fails():
    data = bytearray(synthetic.build_image())
    at = containers.find_table(bytes(data))
    struct.pack_into(">H", data, at + 12, layout.MAX_TABLE_ENTRIES + 1)
    lay = layout.scan(bytes(data))
    assert not lay.entries and [x for x in lay.notes if x[0] == layout.FAIL and x[1] == "table-count"]
    assert layout.MAX_TABLE_ENTRIES == 557


@needs_samsung
@pytest.mark.parametrize("ver,count", [("1005.3", 64), ("1012.1", 68)])
def test_samsung_preflight_and_fixcrc(ver, count):
    data = identify.read_firmware(SAMSUNG[ver], None)
    assert len(layout.scan(data).entries) == count
    assert all(c.status != preflight.FAIL for c in preflight.run(data))
    assert fixcrc.fix(data).data == data  # nothing stale, nothing changed
    r = runner.invoke(app, ["fixcrc", str(SAMSUNG[ver])])
    assert r.exit_code == 0, r.output


@needs_samsung
@pytest.mark.parametrize("ver", ["1005.3", "1012.1"])
def test_samsung_pm_banks_at_0x11080(ver):
    data = identify.read_firmware(SAMSUNG[ver], None)
    assert facts.pm_shift(data) == 0x1000
    assert [b["code_start"] for b in facts.pm_layout(data)] == [0x11080, 0x21080]
    inf = pmcode.info(data)
    assert [(b["bank"], b["flash_start"]) for b in inf] == [(0, 0x11080), (1, 0x21080)]
    assert all(b["vectors"][0]["opcode"] == "02" for b in inf)
    r = runner.invoke(app, ["pm", "info", str(SAMSUNG[ver])])
    assert r.exit_code in (0, 1) and "0x11080+c" in r.output and "0x21080+c" in r.output


def test_dell_style_pm_offset_unchanged():
    data = synthetic.build_image()
    assert facts.pm_shift(data) == 0
    assert pmcode.address_note([]) == "file offset == 8051 code address; bank 0 flash = 0x10080 + c, bank 1 flash = 0x20080 + c"
