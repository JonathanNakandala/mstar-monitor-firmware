"""The class releases (REL-1..7), the classify fixes (table quirks, structural family match), and the proof
that a read-side release does not weaken write refusal. Synthetic data only; the real-image tests skip when the file is absent."""

import dataclasses
import json
import struct
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mstarfw import classification as cl
from mstarfw import protected, synthetic
from mstarfw.cli import app
from mstarfw.core import containers, tablequirks
from mstarfw.image import layout
from mstarfw.image import rawstrings as rs
from test_classify import _Spy

runner = CliRunner()
REPO = Path(__file__).resolve().parents[2]
UNSET = tablequirks.UNSET
RELEASED = {  # family -> (decision, ids): G5 general OSD partitions
    "dell-up2718q": ("REL-1", ("0810", "0820", "0880")), "samsung-odyssey-g5": ("REL-1", ("0816", "0826")),
    "lg-28mq780": ("REL-1", ("0819",)), "hp-u28": ("REL-1", ("b001", "b003", "b005", "b007")),
    "dell-s718ql": ("REL-5", ("c100", "c500"))}


# ------------------------------------------------------------------------------------------------ the released records


@pytest.mark.parametrize("family", sorted(RELEASED))
def test_released_osd_partitions_are_g5_general_with_their_decision(family):
    dec, ids = RELEASED[family]
    d = protected.load(family)
    for i in ids:
        pc = d.partition_class(int(i, 16))
        assert pc is not None and (pc.klass, pc.state, pc.release_decision) == ("G5", "general", dec), (family, i)
        assert pc.evidence and pc.readable() and pc.ops()["M"] == "free"  # the class table; the protected-domain rule and the catalogue still gate modification


def test_lg_0827_is_released_on_lg_only_and_other_families_keep_p1():
    lg = protected.load("lg-28mq780")
    assert (lg.partition_class(0x827).klass, lg.partition_class(0x827).release_decision) == ("G5", "REL-2")
    for f in ("lg-27gl850",):  # KTC, GP27U and Dough 0817/0827 are released per image by REL-7: see test_classify_osd_release.py
        for im in protected.load(f).images:
            for r in im.ranges:
                if r.id in ("0817", "0827"):
                    assert r.classification.klass in ("P1", "U") and r.classification.state == "protected", (f, r.id)


def test_hp_c002_is_g6_provisional_with_the_010f_stop_rule_and_d000_is_s2_general():
    pc = protected.load("hp-u28").partition_class(0xC002)
    assert (pc.klass, pc.state, pc.release_decision) == ("G6", "provisional", "REL-4") and "stop" in pc.stop_rule and not pc.readable()
    d0 = cl.baseline().for_id(0xD000)
    assert (d0.klass, d0.state, d0.release_decision) == ("S2", "general", "REL-3")


def test_things_not_released_stay_protected():
    d = protected.load("dell-s718ql")
    for i in (0x811, 0x821, 0x881, 0x107):
        assert d.partition_class(i) is None
    up = protected.load("dell-up3218k")  # only these are released: 0811, 0821 and 0881
    for i in (0x880, 0x109, 0x817, 0x827, 0x110, 0x111, 0x112, 0x120, 0x121, 0x122):
        assert up.partition_class(i) is None
    r107 = next(r for im in protected.load("dell-s718ql").images for r in im.ranges if r.id == "0107")
    assert (r107.classification.klass, r107.classification.state) == ("P2", "protected")
    assert any(e.kind == "consumer" and e.grade == "[C]" for e in r107.classification.evidence)
    assert cl.baseline().for_id(0x811) is None


# ------------------------------------------------------------------------------------------------ write refusal is unchanged


def test_the_global_id_rule_is_unchanged():
    assert protected.hdcp_partition_ids() == {0x109, 0x10A, 0x10F, 0x816, 0x817, 0x826, 0x827, 0x107}


def _listed(monkeypatch, data: bytes, family: str, ident: int, domain: str = "hdcp"):
    """Make the synthetic image a listed image of `family` whose range for `ident` is the REAL record (released class, domain untouched)
    moved onto the synthetic partition."""
    import hashlib

    fam = protected.load(family)
    real = next(r for im in fam.images for r in im.ranges if r.kind == "partition" and int(r.id, 16) == ident)
    e = next(x for x in layout.scan(data).entries if x.ident == ident)
    moved = dataclasses.replace(real, start=e.address, end=e.address + e.length)
    im = protected.ImageEntry("synthetic", hashlib.sha256(data).hexdigest(), 0x30080, 0x32080, (moved,))
    fake = dataclasses.replace(fam, images=(im,), family_ranges=())
    monkeypatch.setattr(protected, "load_all", lambda: (fake,))
    monkeypatch.setattr(protected, "load", lambda f: fake)
    return real, e


@pytest.mark.parametrize(("family", "ident"), [("lg-28mq780", 0x827), ("samsung-odyssey-g5", 0x816), ("samsung-odyssey-g5", 0x826)])
def test_a_patch_into_a_released_range_that_is_still_hdcp_domain_is_refused(monkeypatch, family, ident):
    data = synthetic.build_image(raw_partitions={ident: b"\x11" * 64})
    real, e = _listed(monkeypatch, data, family, ident)
    assert real.domain == "hdcp" and real.classification.klass == "G5" and real.classification.state == "general"  # released AND still hdcp
    b = bytearray(data)
    b[e.address + 5] ^= 0xFF
    v = protected.check_change(data, bytes(b))
    assert not v.ok and any(f.domain == "hdcp" and f.range_id == f"{ident:04x}" for f in v.refused)
    with pytest.raises(protected.RefusedError, match="^refused:protected-domain"):
        protected.enforce(data, bytes(b), approvals=[("DELL-015", "OX8-1")], catalogue={})  # no approval path


@pytest.mark.parametrize("ident", [0x816, 0x826, 0x827])
def test_an_unlisted_image_still_refuses_the_id_rule_partitions(ident):
    data = synthetic.build_image(raw_partitions={ident: b"\x22" * 64})
    e = next(x for x in layout.scan(data).entries if x.ident == ident)
    b = bytearray(data)
    b[e.address + 9] ^= 0xFF
    v = protected.check_change(data, bytes(b))
    assert v.basis == "rule" and any(f.range_id == f"{ident:04x}" for f in v.refused)


def test_the_id_rule_message_says_modification_needs_a_separate_approval_for_a_released_class(monkeypatch):
    import hashlib

    fam = protected.load("lg-28mq780")
    data = synthetic.build_image(raw_partitions={0x827: b"\x33" * 64})
    im = protected.ImageEntry("x", hashlib.sha256(data).hexdigest(), 0x30080, 0x32080, ())  # listed, but no range for 0827: the id rule applies
    fake = dataclasses.replace(fam, images=(im,), family_ranges=())
    monkeypatch.setattr(protected, "load_all", lambda: (fake,))
    monkeypatch.setattr(protected, "load", lambda f: fake)
    e = next(x for x in layout.scan(data).entries if x.ident == 0x827)
    b = bytearray(data)
    b[e.address + 1] ^= 0xFF
    v = protected.check_change(data, bytes(b))
    msg = " ".join(f.reason for f in v.refused if f.range_id == "0827")
    assert "classified G5 general" in msg and "REL-2" in msg and "modification stays refused until it has its own approval" in msg


# ------------------------------------------------------------------------------------------------ read side: rawstrings


@pytest.mark.parametrize(("family", "ident", "expect_open"), [("lg-28mq780", 0x827, False), ("ktc-m27p20p", 0x827, False), ("dell-up2718q", 0x810, True),
                                                               ("ktc-m27p20p", 0x810, False), ("samsung-odyssey-g5", 0x826, True), ("lg-28mq780", 0x817, False)])
def test_rawstrings_reads_a_released_partition_and_nothing_else(tmp_path, family, ident, expect_open):
    # LG 0827 is read only when its table length and flag match the released fingerprint (1648, compressed); this 64-byte stored
    # stand-in is refused (the matching fixture is in test_classify_osd_release.py). The Samsung's 0826 holds menu text, and in a file
    # that is not listed only that opens it (a stand-in without it stays closed: test_rawstrings.py).
    parts, raw = {0x110: synthetic.make_font(0)}, {ident: b"RELEASED-OSD-TEXT-OK\0".ljust(64, b"\0")}
    if ident == 0x826:
        parts[ident], raw = synthetic.make_strings(), {}
    data = synthetic.build_image(raw_partitions=raw, partitions=parts)
    p = tmp_path / "s.bin"
    p.write_bytes(data)
    plan = rs.build_plan(p, family=family)
    names = {s.name for s in plan.allowed}
    assert (f"{ident:04x}" in names) is expect_open, plan.skipped
    if not expect_open:
        assert any(s["region"] == f"{ident:04x}" for s in plan.skipped)
    assert "0109" not in names and "d000" not in names


def test_rawstrings_hdcp_cut_applies_only_to_the_released_range_itself(tmp_path, monkeypatch):
    """The released range is cut out of nothing, but another hdcp range of the same image still cuts and the Secure R2 slot stays closed."""
    data = synthetic.build_image(raw_partitions={0x827: b"X" * 64})
    p = tmp_path / "s.bin"
    p.write_bytes(data)
    plan = rs.build_plan(p, family="lg-28mq780")
    assert "0109" in {s["region"] for s in plan.skipped}


# ------------------------------------------------------------------------------------------------ classify: table quirks


def _table_image(rows: list[tuple[int, int, int, int]], size: int = 0x40000, planted_at: int | None = None) -> bytes:
    buf = bytearray(b"\xa5" * size)
    at = 0x32080
    buf[at:at + 12] = containers.TABLE_MAGIC.ljust(12, b"\0")[:12]
    buf[at + 12:at + 14] = len(rows).to_bytes(2, "big")
    for i, (ident, addr, ln, fl) in enumerate(rows):
        buf[at + 14 + 11 * i:at + 25 + 11 * i] = struct.pack(">HIIB", ident, addr, ln, fl)
    if planted_at is not None:  # a header-carried length of 0x1000 behind row 0881: classify must never read it
        buf[planted_at:planted_at + 16] = struct.pack(">I", 0x1000) + b"\x04" + b"\0" * 7 + tablequirks.HEADER_MAGIC
    return bytes(buf)


ROWS = [(0x110, 0x34000, 0x100, 4), (0x7777, UNSET, UNSET, 0xCC), (0x881, 0x38000, UNSET, 0xCC), (0xD000, 0x34100, 8, 0)]


def test_a_placeholder_row_and_a_header_carried_length_do_not_produce_absurd_extents(tmp_path):
    p = tmp_path / "q.bin"
    p.write_bytes(_table_image(ROWS, planted_at=0x38000))
    tr = cl.read_table(p)
    assert [e.ident for e in tr.entries] == [0x110, 0xD000] and sorted(q["kind"] for q in tr.quirks) == ["length-not-in-table", "placeholder"]
    fam, regions = cl.classify_image(tr, p.name)
    by = {r.id: r for r in regions}
    assert "7777" not in by  # a placeholder is not a region
    assert by["0881"].end is None and by["0881"].start == 0x38000 and by["0881"].basis == "table-quirk"
    assert by["0881"].cls.klass == "U" and by["0881"].cls.state == "protected" and not by["0881"].cls.readable()
    assert all(r.end is None or r.end <= tr.size for r in regions)  # no 0xccdecccc
    # the tail is covered up to the unsized partition, which runs to the end of the file
    tail = next(r for r in regions if r.id.startswith("trailer-"))
    assert tail.end == 0x38000
    r = runner.invoke(app, ["classify", str(p), "--json"])
    doc = json.loads(r.stdout)
    assert "ccdecccc" not in r.stdout
    row = next(x for x in doc["data"]["images"][0]["regions"] if x["id"] == "0881")
    assert row["end"] is None and row["basis"] == "table-quirk"
    t = runner.invoke(app, ["classify", str(p)])
    assert "length unknown" in t.stdout and "0xccdecccc" not in t.stdout


def test_classify_never_reads_the_header_behind_a_row_without_a_table_length(tmp_path):
    p = tmp_path / "q.bin"
    p.write_bytes(_table_image(ROWS, planted_at=0x38000))
    spy = _Spy(p)
    with spy.active():
        tr = cl.read_table(p)
        cl.classify_image(tr, p.name)
        runner.invoke(app, ["classify", str(p), "--json"])
    assert spy.reads
    probes = {(at, len(containers.TABLE_MAGIC)) for at in cl.table_candidates()}
    for rd in spy.reads:
        assert not (rd[0] < 0x38000 + 16 and 0x38000 < rd[0] + rd[1]) or rd in probes, f"read of {rd[1]} bytes at {rd[0]:#x}"


def test_classify_uses_the_one_tablequirks_implementation():
    ents = [containers.Entry(*r) for r in ROWS]
    normal, quirks = tablequirks.split_table_only(ents)
    assert [e.ident for _, e in normal] == [0x110, 0xD000] and [q["kind"] for q in quirks] == ["placeholder", "length-not-in-table"]
    # with data, the same rows are split by the existing function (header read); without, the extent is unknown
    _, q_data = tablequirks.split(_table_image(ROWS, planted_at=0x38000), ents)
    assert q_data[1]["kind"] == "header-length" and q_data[1]["stream_length"] == 0x1000
    assert "extent unknown" in tablequirks.describe(quirks[1])


def test_the_real_up3218k_images_classify_with_sane_extents_when_present():
    found = sorted((REPO / "firmware-library/mstar/mst9u4/dell-up3218k").glob("*.bin"))
    if not found:
        pytest.skip("needs the Dell UP3218K library images")
    for p in found:
        tr = cl.read_table(p)
        _, regions = cl.classify_image(tr, p.name)
        by = {r.id: r for r in regions}
        assert "7777" not in by and by["0881"].end is None and by["0881"].cls.klass == "G5"
        assert by["0811"].cls.klass == "G5" and by["0821"].cls.klass == "G5"  # released by REL-6
        assert all(r.end is None or r.end <= tr.size for r in regions)
        assert by["d000"].cls.klass == "S2" and by["d000"].cls.state == "general"


# ------------------------------------------------------------------------------------------------ classify: family match by structure


def test_a_renamed_image_with_a_listed_layout_matches_its_family_and_a_different_layout_does_not(tmp_path):
    rec = next(r for r in protected.load("dell-up2718q").images[0].ranges if r.kind == "partition" and r.id == "0109")
    p = tmp_path / "some-other-name.bin"
    p.write_bytes(_table_image([(0x109, rec.start, rec.end - rec.start, 0), (0x810, rec.end, 0x40, 4)], size=0x200000))
    fam, regions = cl.classify_image(cl.read_table(p), p.name)
    assert fam == "dell-up2718q"
    by = {r.id: r for r in regions}
    assert by["0810"].cls.klass == "G5" and by["0810"].basis == "record" and by["0109"].cls.klass == "P2"
    q = tmp_path / "moved.bin"  # 0109 one word later: not the listed layout, so no family (fail closed: id rule and baseline only)
    q.write_bytes(_table_image([(0x109, rec.start + 8, rec.end - rec.start, 0), (0x810, rec.end + 8, 0x40, 4)], size=0x200000))
    fam2, regions2 = cl.classify_image(cl.read_table(q), q.name)
    assert fam2 is None and {r.id: r for r in regions2}["0810"].cls.klass == "U"
