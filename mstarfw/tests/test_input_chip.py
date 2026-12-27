"""REL-9: partition 010F (input front-end chip firmware) is readable on the listed KTC, GP27U and Dough images,
its closed blocks are not, changing it stays refused, and nothing else moved."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from imagelib import GP27U, KTC, _library
from mstarfw import protected, synthetic
from mstarfw.core import containers
from mstarfw.image import (
    access,
    edidscan,
    flashmap,
    inputchip,
    layout,
    rawstrings,
    search,
)
from mstarfw.image.model import FirmwareImage

IMAGES = {"ktc-m27p20p": KTC, "cooler-master-gp27u": GP27U, "dough-spectrum-one": _library("dough-spectrum-one", "*_es07d02-101_update-image_*.bin")}


def _real(family: str) -> tuple[Path, bytes]:
    p = IMAGES[family]
    if not p.exists():
        pytest.skip("firmware absent")
    return p, p.read_bytes()


def _part(data: bytes, ident: int):
    return next(e for e in layout.scan(data).entries if e.ident == ident)


@pytest.mark.needs_dump
@pytest.mark.parametrize("family", sorted(IMAGES))
def test_010f_is_readable_but_for_its_closed_blocks(family):
    path, data = _real(family)
    sha, e = hashlib.sha256(data).hexdigest(), _part(data, 0x10F)
    closed = inputchip.closed_spans(sha)
    assert inputchip.is_released(sha) and closed and all(e.address <= lo < hi <= e.address + e.length for lo, hi, _ in closed)
    spans = access.image_access(data).spans
    assert not any(why == "partition 010f" or why == "010f" for _, _, why in spans)
    assert {(lo, hi) for lo, hi, why in spans if why == inputchip.CLOSED_BLOCK} == {(lo, hi) for lo, hi, _ in closed}
    region = next(r for r in edidscan.plan(data).regions if r.name == "partition 010f")
    assert all(not any(region.data[lo - e.address : hi - e.address]) for lo, hi, _ in closed)
    part = next(r for r in search.regions(FirmwareImage.read(path)) if r.name == "part 010f")
    assert part.data == region.data
    plan = rawstrings.build_plan(path, sha256=sha)
    ten_f = [s for s in plan.allowed if s.name == "010f"]
    assert ten_f and not any(s.start < hi and lo < s.end for s in ten_f for lo, hi, _ in closed)
    assert sum(s.length for s in ten_f) == e.length - sum(hi - lo for lo, hi, _ in closed)
    row = next(x for x in flashmap.extents(containers.parse_image(data)) if x["part"] == "010f")
    assert row["note"] == f"raw ({inputchip.LABEL})"


@pytest.mark.needs_dump
@pytest.mark.parametrize("family", sorted(IMAGES))
def test_changing_010f_is_still_refused(family):
    _, data = _real(family)
    e = _part(data, 0x10F)
    closed = inputchip.closed_spans(hashlib.sha256(data).hexdigest())
    for at in (e.address, e.address + 0x1000, closed[0][0], e.address + e.length - 1):
        other = bytearray(data)
        other[at] ^= 0xFF
        v = protected.check_change(data, bytes(other))
        assert not v.ok and any(f.domain == "hdcp" and "010f" in f.label for f in v.refused), at
        with pytest.raises(protected.RefusedError):
            protected.enforce(data, bytes(other))


@pytest.mark.needs_dump
@pytest.mark.parametrize("family", sorted(IMAGES))
def test_the_other_protected_partitions_stay_closed(family):
    path, data = _real(family)
    sha = hashlib.sha256(data).hexdigest()
    spans = access.image_access(data).spans
    plan = rawstrings.build_plan(path, sha256=sha)
    for e in layout.scan(data).entries:
        if e.ident not in (0x0109, 0x010A, 0x0817, 0x0827):
            continue
        assert any(lo <= e.address and e.address + e.length <= hi for lo, hi, _ in spans), f"{e.ident:04x}"
        assert not any(r.name == f"partition {e.ident:04x}" for r in edidscan.plan(data).regions)
        assert not any(r.name == f"part {e.ident:04x}" for r in search.regions(FirmwareImage.read(path)))
        if e.ident in (0x0109, 0x010A):  # 0817/0827 keep their own release (REL-7)
            assert not any(s.name == f"{e.ident:04x}" for s in plan.allowed)
    assert {0x0109, 0x010A, 0x010F, 0x0817, 0x0827} <= protected.hdcp_partition_ids()  # the write rule's list did not shrink


def test_an_unlisted_image_gets_probably_and_stays_closed(tmp_path):
    data = synthetic.build_image(raw_partitions={0x10F: b"\x00" * 4096})
    p = tmp_path / "img.bin"
    p.write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()
    assert not inputchip.is_released(sha) and inputchip.label(sha).startswith("probably")
    assert 0x10F in access.closed_ids(data)
    assert [r.name for r in edidscan.plan(data).regions] == ["application"]
    assert "part 010f" not in [r.name for r in search.regions(FirmwareImage.read(p))]
    for family in (None, "ktc-m27p20p"):
        plan = rawstrings.build_plan(p, family=family, sha256=sha)
        assert "010f" not in [s.name for s in plan.allowed]
    with pytest.raises(ValueError):
        inputchip.blank(b"\x00", sha)
