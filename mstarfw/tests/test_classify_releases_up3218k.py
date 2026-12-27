"""The releases REL-6 and REL-10 (dell-up3218k 0811, 0821 and 0881 to G5 general, read side only).
Synthetic data only; the real-image tests skip when the library image is absent."""

import dataclasses
from pathlib import Path

import pytest

from mstarfw import classification as cl
from mstarfw import protected, synthetic
from mstarfw.image import layout
from mstarfw.image import rawstrings as rs

REPO = Path(__file__).resolve().parents[2]
DECISION = "REL-6"
FAMILY = "dell-up3218k"


def test_0811_and_0821_are_g5_general_with_the_decision_and_three_evidence_kinds():
    d = protected.load(FAMILY)
    assert d.schema == "mstarfw.protected-domains/2"
    assert [i for i, _ in d.partition_classes] == [0x811, 0x821, 0x881]
    for i in (0x811, 0x821):
        pc = d.partition_class(i)
        assert (pc.klass, pc.state, pc.release_decision) == ("G5", "general", DECISION)
        assert sorted((e.kind, e.grade) for e in pc.evidence) == [("consumer", "[C]"), ("metadata", "[C]"), ("transfer", "[I]")]
        assert pc.readable()


def test_0881_is_released_as_a_picture_pack_for_reading():
    pc = protected.load(FAMILY).partition_class(0x881)
    assert (pc.klass, pc.state, pc.release_decision) == ("G5", "general", "REL-10") and pc.readable()
    assert "picture" in pc.notes and "2026-12-27" in pc.notes and "read-side only" in pc.notes


def test_nothing_else_of_the_up3218k_is_released():
    d = protected.load(FAMILY)
    for i in (0x880, 0x109, 0x10A, 0x10F, 0x110, 0x111, 0x112, 0x120, 0x121, 0x122, 0x817, 0x827):
        assert d.partition_class(i) is None, i
    for im in d.images:  # the listed ranges are unchanged: 0109 is still P2 protected, the PM windows P1
        for r in im.ranges:
            assert r.classification.state == "protected" and r.classification.klass == ("G1" if r.space == "ap-code" else "P2" if r.kind == "partition" else "P1"), r.id
    for r in d.family_ranges:
        assert r.classification.state == "protected", r.id


def test_no_other_family_gained_the_decision():
    for f in protected.family_names():
        if f == FAMILY:
            continue
        d = protected.load(f)
        assert all(c.release_decision != DECISION for _, c in d.partition_classes), f
        assert all(r.classification.release_decision != DECISION for im in d.images for r in im.ranges), f


def test_the_global_id_rule_is_unchanged():
    assert protected.hdcp_partition_ids() == {0x109, 0x10A, 0x10F, 0x816, 0x817, 0x826, 0x827, 0x107}


# ------------------------------------------------------------------------------------------------ write side is unchanged


def _verdict(data: bytes, ident: int, family: protected.FamilyData | None = None, monkeypatch=None):
    e = next(x for x in layout.scan(data).entries if x.ident == ident)
    b = bytearray(data)
    b[e.address + 5] ^= 0xFF
    return protected.check_change(data, bytes(b), approvals=[("DELL-015", "OX8-1")], catalogue={})


@pytest.mark.parametrize("ident", [0x811, 0x821])
def test_the_release_adds_no_write_path_for_0811_and_0821(monkeypatch, ident):
    """The partition-id rule and the listed ranges decide write refusal, and the release touches neither: the verdict for a patch into
    0811/0821 is identical with and without the new partition_classes records (it is not a refusal: these ids were never in the id
    rule, so this is not a regression; modification is gated by the protected-domain rule and the catalogue at the build step)."""
    data = synthetic.build_image(raw_partitions={ident: b"\x44" * 64})
    after = _verdict(data, ident)
    fam = protected.load(FAMILY)
    monkeypatch.setattr(protected, "load", lambda f: dataclasses.replace(fam, partition_classes=()))
    before = _verdict(data, ident)
    assert (after.ok, after.basis, after.refused, after.unapproved, after.approved) == (before.ok, before.basis, before.refused, before.unapproved, before.approved)


@pytest.mark.parametrize("ident", [0x817, 0x827])
def test_a_patch_into_0817_or_0827_is_refused_with_no_approval_path(ident):
    data = synthetic.build_image(raw_partitions={ident: b"\x55" * 64})
    v = _verdict(data, ident)
    assert not v.ok and any(f.domain == "hdcp" and f.range_id == f"{ident:04x}" for f in v.refused)
    e = next(x for x in layout.scan(data).entries if x.ident == ident)
    b = bytearray(data)
    b[e.address + 5] ^= 0xFF
    with pytest.raises(protected.RefusedError, match="^refused:protected-domain"):
        protected.enforce(data, bytes(b), approvals=[("DELL-015", "OX8-1")], catalogue={})


def test_a_patch_into_the_up3218k_0109_range_is_still_refused(monkeypatch):
    import hashlib

    fam = protected.load(FAMILY)
    real = next(r for im in fam.images for r in im.ranges if r.kind == "partition" and r.id == "0109")
    assert (real.classification.klass, real.classification.state) == ("P2", "protected")
    data = synthetic.build_image(raw_partitions={0x109: b"\x66" * 64})
    e = next(x for x in layout.scan(data).entries if x.ident == 0x109)
    moved = dataclasses.replace(real, start=e.address, end=e.address + e.length)
    im = protected.ImageEntry("synthetic", hashlib.sha256(data).hexdigest(), 0x30080, 0x32080, (moved,))
    fake = dataclasses.replace(fam, images=(im,), family_ranges=())
    monkeypatch.setattr(protected, "load_all", lambda: (fake,))
    monkeypatch.setattr(protected, "load", lambda f: fake)
    b = bytearray(data)
    b[e.address + 3] ^= 0xFF
    with pytest.raises(protected.RefusedError, match="^refused:protected-domain"):
        protected.enforce(data, bytes(b), approvals=[("DELL-015", "OX8-1")], catalogue={})


# ------------------------------------------------------------------------------------------------ read side: rawstrings


@pytest.mark.parametrize(("ident", "expect_open"), [(0x811, True), (0x821, True), (0x881, True), (0x812, False), (0x817, False), (0x827, False)])
def test_rawstrings_reads_0811_0821_and_0881_but_not_neighbours(tmp_path, ident, expect_open):
    data = synthetic.build_image(raw_partitions={ident: b"RELEASED-OSD-TEXT-OK\0".ljust(64, b"\0")}, partitions={0x110: synthetic.make_font(0)})
    p = tmp_path / "s.bin"
    p.write_bytes(data)
    plan = rs.build_plan(p, family=FAMILY)
    names = {s.name for s in plan.allowed}
    assert (f"{ident:04x}" in names) is expect_open, plan.skipped
    if not expect_open:
        assert any(s["region"] == f"{ident:04x}" for s in plan.skipped)
    assert "0109" not in names and "d000" not in names


def test_the_same_ids_stay_closed_for_other_families(tmp_path):
    data = synthetic.build_image(raw_partitions={0x811: b"X" * 64, 0x821: b"Y" * 64})
    p = tmp_path / "s.bin"
    p.write_bytes(data)
    for fam in ("ktc-m27p20p", "lg-28mq780", "dell-up2718q"):
        names = {s.name for s in rs.build_plan(p, family=fam).allowed}
        assert not names & {"0811", "0821"}, fam


# ------------------------------------------------------------------------------------------------ real images (skip if absent)


def test_classify_on_the_real_up3218k_images_shows_0811_0821_and_0881_general():
    found = sorted((REPO / "firmware-library/mstar/mst9u4/dell-up3218k").glob("*.bin"))
    if not found:
        pytest.skip("needs the Dell UP3218K library images")
    for p in found:
        tr = cl.read_table(p)  # table only
        fam, regions = cl.classify_image(tr, p.name)
        by = {r.id: r for r in regions}
        assert fam == FAMILY
        for i in ("0811", "0821"):
            assert (by[i].cls.klass, by[i].cls.state, by[i].cls.release_decision) == ("G5", "general", DECISION), (p.name, i)
        assert (by["0881"].cls.klass, by["0881"].cls.state, by["0881"].cls.release_decision) == ("G5", "general", "REL-10")
        assert (by["0109"].cls.klass, by["0109"].cls.state) == ("P2", "protected")
        for i in ("0110", "0111", "0112", "0120", "0121", "0122"):
            if i in by:
                assert by[i].cls.release_decision != DECISION, i
