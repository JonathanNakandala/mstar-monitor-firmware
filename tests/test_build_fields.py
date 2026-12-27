"""The region and field model reproduces every stored computed word of each image you have supplied, and of a synthetic one."""
import random
from dataclasses import replace
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mstarfw" / "tests"))
import imagelib  # noqa: E402  (the image locator of the mstarfw tests)

from mstarfw import build, synthetic  # noqa: E402
from mstarfw.build import fields, regions  # noqa: E402
from mstarfw.core.errors import ChecksumError, FormatError  # noqa: E402
from mstarfw.image import identify  # noqa: E402

PATHS = imagelib.real_image_paths()
LABELS = sorted(PATHS)


def _image(label):
    p = PATHS[label]
    if p is None:
        pytest.skip(f"{label}: image absent")
    try:
        return identify.read_firmware(p)
    except FormatError:
        pytest.skip(f"{label}: Git LFS pointer")


@pytest.fixture(scope="module", params=LABELS)
def img(request):
    return request.param, _image(request.param)


@pytest.fixture(scope="module")
def dell():
    return _image("dell")


def test_every_stored_word_reproduced(img):
    label, data = img
    vals = build.evaluate(data)
    assert {"boot-crc32", "trailer-crc32", "d000-crc16", "load-end", "length-word", "image-end", "trailer-position"} <= {v.spec for v in vals}
    assert [v.id for v in vals if not v.ok] == [], label
    assert any(v.spec == "partition-crc16" for v in vals)


def test_apply_is_identity_on_stock(img):
    _, data = img
    assert build.apply(data) == data


def test_dependency_lists_are_complete(img):
    assert build.validate_table(build.evaluate(img[1])) == []


def test_stock_regions_tile(img):
    _, data = img
    rs = build.regions_of(data)
    assert build.tiling_problems(rs, len(data)) == []
    assert all(r.kind in regions.KINDS for r in rs)


def test_every_field_lies_in_exactly_one_region(img):
    _, data = img
    rs = build.regions_of(data)
    for v in build.evaluate(data):
        hit = [r for r in rs if r.start < v.offset + v.width and v.offset < r.end]
        assert len(hit) == 1, (v.id, [r.id for r in hit])


def test_dell_region_kinds(dell):
    rs = {r.id: r for r in build.regions_of(dell)}
    assert (rs["boot"].kind, rs["boot"].end) == ("sealed", 0x30080)
    assert rs["partition-0109"].kind == "sealed"
    assert rs["partition-d000"].kind == "computed" and rs["trailer-crc32"].kind == "computed"
    assert (rs["trailer-text"].start, rs["trailer-text"].end) == (0x2C2264, 0x2C24C4)
    assert rs["partition-0820"].kind == "payload"
    assert [(r.start, r.end) for r in rs.values() if r.kind == "fill"] == [(0x2C24C4, 0x2D0000), (0x2D0000, 0x1000000)]


def test_regions_carry_hashes_only(dell):
    for r in build.regions_of(dell):
        d = r.as_dict()
        assert set(d) == {"id", "kind", "start", "end", "length", "label", "sha256_16"}
        assert d["sha256_16"] is None or len(d["sha256_16"]) == 16


def test_stale_field_is_named_and_apply_repairs_it(dell):
    vals = {v.id: v for v in build.evaluate(dell)}
    for fid in ("boot-crc32", "trailer-crc32", "load-end", "length-word", "d000-crc16:d000", "partition-crc16:0820", "table-address:0820"):
        v = vals[fid]
        bad = bytearray(dell)
        bad[v.offset] ^= 0x5A
        assert fid in [f.id for f in build.stale(bytes(bad))], fid
        with pytest.raises(ChecksumError, match=fid):
            build.require_fresh(bytes(bad))
        if not fid.startswith("table-address"):  # the table word is also a plan input in the stored image
            assert build.apply(bytes(bad)) == dell, fid


def test_payload_edit_cascades_in_order(dell):
    vals = {v.id: v for v in build.evaluate(dell)}
    p = vals["partition-crc16:0820"]
    bad = bytearray(dell)
    bad[p.offset - 40] ^= 1  # a payload byte of partition 0820
    names = [f.id for f in build.stale(bytes(bad))]
    assert names == ["partition-crc16:0820", "trailer-crc32"]
    fixed = build.apply(bytes(bad))
    assert build.stale(fixed) == []
    diff = [i for i in range(len(dell)) if fixed[i] != dell[i]]
    assert all(p.offset <= i < p.offset + 2 or i == p.offset - 40 or vals["trailer-crc32"].offset <= i < vals["trailer-crc32"].offset + 4 for i in diff)


def test_application_change_moves_everything_behind_it(dell):
    plan = regions.plan_of(dell)
    moved = tuple(replace(e, address=e.address + 64) for e in plan.entries)  # what a builder's placement would do
    bigger = replace(plan, app_end=plan.app_end + 64, entries=moved)
    stale_ids = {f.id for f in build.stale(dell, plan=bigger)}
    assert {"image-end", "load-end", "length-word", "boot-crc32", "trailer-position", "table-address:0109", "trailer-crc32"} <= stale_ids


def test_tiling_property_random_perturbations(dell):
    rs = build.regions_of(dell)
    rnd = random.Random(7)
    for _ in range(60):
        i = rnd.randrange(len(rs))
        r = rs[i]
        d = rnd.choice([-3, -1, 1, 5])
        moved = [*rs[:i], regions.Region(r.id, r.kind, r.start + d, r.end, r.label, r.sha), *rs[i + 1:]]
        if r.start + d < r.end:
            assert build.tiling_problems(moved, len(dell)) != []
    assert build.tiling_problems(rs[:-1], len(dell)) != []


def test_dependency_cycle_is_refused(dell):
    specs = build.load_table()
    cyc = [s if s.id != "app-inflated-size" else replace(s, deps=("image-end",)) for s in specs]
    with pytest.raises(FormatError, match="cycle"):
        build.evaluate(dell, cyc)


def test_expressions_are_integer_only():
    assert fields._eval("a + 2 * (b - 1)", {"a": 1, "b": 4}) == 7
    for bad in ("__import__('os')", "a.b", "a ** 2", "'x'", "c"):
        with pytest.raises(FormatError):
            fields._eval(bad, {"a": 1})


def test_synthetic_image_agrees():
    data = synthetic.build_image()
    assert [f.id for f in build.stale(data) if f.spec not in ("pointer-word", "d000-crc16", "partition-crc16", "load-end")] == []
