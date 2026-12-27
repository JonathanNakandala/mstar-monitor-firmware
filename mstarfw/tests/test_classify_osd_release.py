"""REL-7: 0817 and 0827 released as G5 general OSD data on KTC, GP27U, Dough (and LG 0827) by fingerprint, READ-SIDE only.
Synthetic data only; the real-image test skips when the library file is absent."""

import hashlib
import random
from pathlib import Path

import pytest
from test_classify_releases import _listed

from mstarfw import protected, synthetic
from mstarfw.codecs import deflate
from mstarfw.core import containers
from mstarfw.image import osd_fingerprint as fp
from mstarfw.image import rawstrings as rs

OD = "REL-7"
FAMILIES = ("ktc-m27p20p", "cooler-master-gp27u", "dough-spectrum-one")
REPO = Path(__file__).resolve().parents[2]


def _blob_len(content: bytes) -> int:
    return len(containers.build_partition_blob(deflate.compress(content, deflate.ZlibParams(9, 8)), len(content)))


def _fit(base: bytes, target: int, seed: int = 5) -> bytes:
    """`base` followed by deterministic incompressible padding so that the stored (compressed) partition is exactly `target` bytes."""
    rnd = random.Random(seed)
    pad = bytes(rnd.randrange(256) for _ in range(target + 64))
    for k in range(target + 64):
        if _blob_len(base + pad[:k]) == target:
            return base + pad[:k]
    raise AssertionError("no padding fits")


def released_0817() -> bytes:
    return _fit(synthetic.make_bitmaps(sizes=[(4, 4, 1)] * 20), fp.FINGERPRINT[0x0817]["length"])


def released_0827() -> bytes:
    return _fit(synthetic.make_strings(languages=2, count=102), fp.FINGERPRINT[0x0827]["length"])


def key_like(target: int) -> bytes:
    return _fit(bytes(random.Random(7).randrange(256) for _ in range(64)), target, seed=8)


def _plan(tmp_path, monkeypatch, family, ident, payload):
    data = synthetic.build_image(partitions={ident: payload})
    p = tmp_path / "s.bin"
    p.write_bytes(data)
    _listed(monkeypatch, data, family, ident)
    return p, rs.build_plan(p, family=family, sha256=hashlib.sha256(data).hexdigest())


# ------------------------------------------------------------------------------------------------ the data


def test_every_listed_ktc_gp27u_and_dough_0817_0827_record_is_released_with_two_evidence_kinds_and_the_decision():
    seen = 0
    for f in FAMILIES:
        for im in protected.load(f).images:
            for r in (x for x in im.ranges if x.id in ("0817", "0827")):
                c = r.classification
                assert (c.klass, c.state, c.release_decision) == ("G5", "general", OD), (f, im.name, r.id)
                assert len({e.kind for e in c.evidence if e.grade == "[C]"}) >= 2 and r.raw["classification"]["fingerprint"]["length"] == fp.FINGERPRINT[int(r.id, 16)]["length"]
                assert r.domain == "hdcp" and r.sha256_16 is None  # write side unchanged; no hash recorded
                seen += 1
    assert seen >= 2 * 15
    for pc in (protected.load(f).partition_class(i) for f in FAMILIES for i in (0x817, 0x827)):
        assert pc is None  # no family-wide class: the release is per listed image only


def test_everything_else_stays_protected():
    for f in protected.family_names():
        d = protected.load(f)
        for r in [x for im in d.images for x in im.ranges] + list(d.family_ranges):
            if (f in FAMILIES and r.id in ("0817", "0827")) or (f, r.id) == ("lg-28mq780", "0827"):
                continue
            if r.role in ("secure-r2-firmware", "key-container", "pm-key-range") or r.kind == "register":
                assert r.classification.state == "protected" and r.classification.klass in ("P1", "P2", "P3", "U"), (f, r.id)
    assert protected.hdcp_partition_ids() == {0x109, 0x10A, 0x10F, 0x816, 0x817, 0x826, 0x827, 0x107}  # the id rule is unchanged


# ------------------------------------------------------------------------------------------------ the fingerprint


def test_the_synthetic_fixtures_match_the_released_fingerprint():
    for ident, make in ((0x817, released_0817), (0x827, released_0827)):
        content = make()
        assert fp.verify(ident, content) and fp.gate(ident, _blob_len(content), 4)
        assert not fp.gate(ident, _blob_len(content), 0) and not fp.gate(ident, _blob_len(content) + 1, 4)
    assert not fp.verify(0x817, key_like(5424)) and not fp.verify(0x827, key_like(1648)) and not fp.verify(0x816, released_0817())


@pytest.mark.parametrize(("family", "ident", "make"), [(f, i, m) for f in FAMILIES for i, m in ((0x817, released_0817), (0x827, released_0827))])
def test_a_released_family_fixture_opens_and_is_scanned(tmp_path, monkeypatch, family, ident, make):
    p, plan = _plan(tmp_path, monkeypatch, family, ident, make())
    assert f"{ident:04x}" in {s.name for s in plan.allowed}, plan.skipped
    rs.scan_path(p, plan, ("ascii",))
    assert not [s for s in plan.skipped if s["region"] == f"{ident:04x}"]


@pytest.mark.parametrize(("ident", "make", "length"), [(0x817, released_0817, 5424), (0x827, released_0827, 1648)])
def test_the_same_id_with_another_fingerprint_is_refused(tmp_path, monkeypatch, ident, make, length):
    p, plan = _plan(tmp_path, monkeypatch, "ktc-m27p20p", ident, make() + bytes(range(7, 250)))  # a different stored length
    assert f"{ident:04x}" not in {s.name for s in plan.allowed}
    assert any(s["region"] == f"{ident:04x}" and "fingerprint does not match" in s["reason"] for s in plan.skipped)


@pytest.mark.parametrize(("ident", "length"), [(0x817, 5424), (0x827, 1648)])
def test_a_key_like_payload_under_the_same_id_and_length_is_refused_after_the_structure_check(tmp_path, monkeypatch, ident, length):
    p, plan = _plan(tmp_path, monkeypatch, "ktc-m27p20p", ident, key_like(length))
    assert f"{ident:04x}" in {s.name for s in plan.allowed}  # the table gate passes (same id, length and flag) ...
    assert [h for h in rs.scan_path(p, plan, ("ascii", "utf16le")) if h.region == f"{ident:04x}"] == []  # ... the structure check drops it before any scan
    assert any(s["region"] == f"{ident:04x}" and "structure check failed" in s["reason"] for s in plan.skipped)


def test_an_unlisted_image_still_refuses_the_id_rule_partitions(tmp_path):
    data = synthetic.build_image(partitions={0x817: released_0817(), 0x827: released_0827()})
    p = tmp_path / "u.bin"
    p.write_bytes(data)
    plan = rs.build_plan(p, family="ktc-m27p20p")  # a family is named but the image is not listed and does not match a listed table
    assert not {"0817", "0827"} & {s.name for s in plan.allowed}


# ------------------------------------------------------------------------------------------------ write refusal is unchanged


@pytest.mark.parametrize(("family", "ident"), [(f, i) for f in FAMILIES for i in (0x817, 0x827)])
def test_a_patch_into_a_released_0817_0827_is_still_refused(monkeypatch, family, ident):
    data = synthetic.build_image(partitions={ident: released_0817() if ident == 0x817 else released_0827()})
    real, e = _listed(monkeypatch, data, family, ident)
    assert real.domain == "hdcp" and real.classification.state == "general"  # released AND still hdcp
    b = bytearray(data)
    b[e.address + 3] ^= 0xFF
    v = protected.check_change(data, bytes(b))
    assert not v.ok and any(f.domain == "hdcp" and f.range_id == f"{ident:04x}" for f in v.refused)
    with pytest.raises(protected.RefusedError, match="^refused:protected-domain"):
        protected.enforce(data, bytes(b), approvals=[("KTC-035", "OX8-1")], catalogue={})


def test_the_released_partitions_of_a_real_ktc_image_pass_the_fingerprint():
    from mstarfw import classification as cl

    path = REPO / "firmware-library/mstar/mst9u4/ktc-m27p20p/ktc-m27p20p_M2720-2.0.3A_update-image_e1c8ae48a9ad.bin"
    if not path.exists():
        pytest.skip("library image absent")
    plan = rs.build_plan(path, family="ktc-m27p20p", regions=["0817", "0827"])
    assert {s.name for s in plan.allowed} == {"0817", "0827"}
    assert cl.read_table(path).entries
