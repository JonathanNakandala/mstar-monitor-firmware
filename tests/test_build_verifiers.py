"""The verifier suite (mstarfw.build.verify) is independent of the builder and catches corruption.

Synthetic images always run; real-dump tests skip when the file is absent. The negative tests corrupt ONE field (or
region) at a time on an image the builder's own field model says is fresh, and require the verifier to name it.
"""
import ast
import copy
import hashlib
import json
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mstarfw" / "tests"))
import imagelib  # noqa: E402

from mstarfw import build, synthetic  # noqa: E402
from mstarfw.build import manifest as man  # noqa: E402
from mstarfw.build import verify  # noqa: E402
from mstarfw.core import checksums  # noqa: E402
from mstarfw.core.errors import FormatError  # noqa: E402
from mstarfw.image import identify  # noqa: E402

PATHS = imagelib.real_image_paths()
SECRET, R2 = b"SECRET-PM-CODE", b"SECURE-R2-MARK"


def _base() -> bytes:
    return synthetic.build_image(raw_partitions={0x10F: bytes(random.Random(2).randrange(256) for _ in range(2048))}, tail=0)


def signed(sig_seed=3) -> bytes:
    """A synthetic image with the Dell trailer shape: text, then a 264 hex character signature string."""
    rnd = random.Random(sig_seed)
    sig = bytes(rnd.choice(b"0123456789ABCDEF") for _ in range(264))
    return build.apply(_base()) + b"MODEL M2T102\x00\x00" + sig + bytes(16)


def hp_shaped() -> bytes:
    rnd = random.Random(11)
    block = bytearray(rnd.randrange(256) for _ in range(786))
    block[-25:] = (b"mstar" * 5)[:25]
    return build.apply(_base()) + bytes(rnd.randrange(256) for _ in range(256)) + bytes(block)


def V01_FAILS(rep):
    return st(rep)["V01-structure"] in ("fail", "warn")


def by(rep):
    return {c["id"]: c for c in rep["checks"]}


def st(rep):
    return {k: c["status"] for k, c in by(rep).items()}


def flip(data: bytes, at: int, mask: int = 0x01) -> bytes:
    b = bytearray(data)
    b[at] ^= mask
    return bytes(b)


@pytest.fixture(scope="module")
def stock():
    return signed()


@pytest.fixture(scope="module")
def base_rep(stock):
    return verify.verify(stock, stock=stock)


def _real(label):
    p = PATHS.get(label)
    if p is None:
        pytest.skip(f"{label}: image absent")
    try:
        return identify.read_firmware(p)
    except FormatError:
        pytest.skip(f"{label}: Git LFS pointer")


@pytest.fixture(scope="module")
def dell():
    return _real("dell")


# ------------------------------------------------------------------ independence

FORBIDDEN = ("mstarfw.build.fields", "mstarfw.build.regions", "mstarfw.build.assemble", "mstarfw.build.manifest", "mstarfw.build.pin",
             "mstarfw.build.sealed", "mstarfw.core.containers", "mstarfw.core.checksums", "mstarfw.codecs", "mstarfw.image", "fwtool")


def test_verifier_imports_no_builder_code():
    tree = ast.parse(Path(verify.__file__).read_text(encoding="utf-8"))
    mods = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            mods += [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            mods += [n.module or ""] + [f"{n.module}.{a.name}" for a in n.names]
    assert not [m for m in mods if m.startswith(FORBIDDEN)], mods
    assert not [m for m in mods if m.startswith("mstarfw")], mods


def test_own_crcs_agree_with_the_builders_and_across_formulations():
    rnd = random.Random(5)
    for n in (0, 1, 7, 300, 5000):
        blob = bytes(rnd.randrange(256) for _ in range(n))
        assert verify.crc32_msb(blob) == verify.crc32_via_zlib(blob) == checksums.crc32_boot(blob)
        assert verify.crc16_msb(blob) == verify.crc16_bitwise(blob) == checksums.crc16_partition(blob)


def test_own_parse_agrees_with_the_builders_plan(stock):
    plan = build.plan_of(stock)
    im = verify.parse(stock)
    assert (im.prefix, im.desc_at, im.table_at, im.app_start, im.app_end, im.app_inflated, im.trailer_at) == \
           (plan.prefix, plan.descriptor_at, plan.table_at, plan.app_start, plan.app_end, plan.app_inflated, plan.trailer_at)
    assert sorted((e.ident, e.planned) for e in im.ents) == sorted((e.ident, e.address) for e in plan.entries)


def test_own_field_evaluation_matches_the_builders_field_for_field(stock):
    mine = {f.id: (f.offset, f.width, f.stored, f.computed) for f in verify.evaluate_fields(verify.parse(stock))}
    theirs = {f.id: (f.offset, f.width, f.stored, f.computed) for f in build.evaluate(stock)}
    assert mine == theirs and len(mine) > 12


# ------------------------------------------------------------------ the report

def test_stock_image_passes_everything_it_can_run(base_rep):
    s = st(base_rep)
    assert all(v in ("pass", "skip") for v in s.values()), s
    assert s["V10-boot-judge"] == "skip" and s["V08-manifest"] == "skip"
    assert base_rep["verdict"] == "pass" and base_rep["complete"] is False
    assert "V10-boot-judge" in [x["id"] for x in base_rep["skipped"]] and "V10-boot-judge" not in base_rep["ran"]
    assert all(x["reason"] for x in base_rep["skipped"])


def test_without_stock_the_comparing_verifiers_are_skipped_with_a_reason_not_passed(stock):
    rep = verify.verify(stock)
    s = st(rep)
    assert s["V04-refuse-ranges"] == s["V05-trust-classes"] == s["V09-sealed"] == "skip"
    assert s["V01-structure"] == s["V02-fields"] == s["V03-crc-cross"] == "pass"
    assert s["V06-signature"] == "warn" and rep["signature"]["status"] == "unknown"
    assert {x["id"] for x in rep["skipped"]} >= {"V04-refuse-ranges", "V05-trust-classes", "V09-sealed"}


def test_report_is_deterministic_and_self_hashed(stock):
    a, b = verify.verify(stock, stock=stock), verify.verify(stock, stock=stock)
    assert verify.render(a) == verify.render(b)
    body = {k: v for k, v in a.items() if k != "report_sha256"}
    assert a["report_sha256"] == hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert a["schema"] == "mstarfw.verify-report/1"


def test_report_carries_no_sealed_bytes_or_signature(stock):
    mutated = flip(stock, 0x45)  # inside the boot area: V05/V09/V04 fail and print evidence
    for rep in (verify.verify(stock, stock=stock), verify.verify(mutated, stock=stock)):
        text = verify.render(rep)
        assert SECRET.decode() not in text and R2.decode() not in text and SECRET.hex() not in text and R2.hex() not in text
        sigstr = stock[-16 - 264:-16].decode()
        assert sigstr not in text and sigstr.lower() not in text


# ------------------------------------------------------------------ negative tests: one field at a time

def _field_cases(stock):
    fresh = build.evaluate(stock)
    assert all(f.ok for f in fresh)
    return fresh


def test_every_field_corruption_is_named_by_v02(stock):
    fresh = _field_cases(stock)
    assert {f.spec for f in fresh} >= {"boot-crc32", "trailer-crc32", "partition-crc16", "d000-crc16", "table-address", "length-word",
                                       "pointer-word", "load-end", "image-end", "trailer-position", "app-inflated-size"}
    for f in fresh:
        bad = flip(stock, f.offset + f.width - 1)  # the low byte of any width/endianness changes the word
        rep = verify.verify(bad, stock=stock)
        c = by(rep)["V02-fields"]
        assert c["status"] == "fail", f.id
        names = [x["field"] for x in c["evidence"]["stale"]]
        if f.id == "table-address:0109":
            # the lowest address anchors the packing: corrupting it shifts the whole plan, so many fields disagree (still a fail)
            assert names and V01_FAILS(rep), (f.id, names)
        else:
            assert f.id in names, (f.id, names)
        assert rep["verdict"] == "fail"
        # at least two verifiers object (V06 flags the signed range as edited even where no second structural check applies)
        assert sum(v != "pass" and v != "skip" for v in st(rep).values()) >= 2, (f.id, st(rep))


def test_structure_fields_are_also_caught_by_v01_or_v03_style_cross_checks(stock):
    fresh = {f.spec: f for f in build.evaluate(stock) if ":" not in f.id}
    for spec in ("image-end", "trailer-position", "app-inflated-size", "table-address"):
        f = next(f for f in build.evaluate(stock) if f.spec == spec)
        rep = verify.verify(flip(stock, f.offset + f.width - 1), stock=stock)
        assert st(rep)["V01-structure"] in ("fail", "warn") or spec == "table-address", (spec, st(rep))
        assert st(rep)["V02-fields"] == "fail"
    assert fresh


def test_a_builder_that_forgets_the_trailer_crc_is_caught(stock):
    """Simulated builder bug: edit a payload byte, recompute everything EXCEPT the trailer CRC-32."""
    plan = build.plan_of(stock)
    part = next(e for e in plan.entries if not e.compressed and e.ident not in (0x109, 0xD000))
    edited = flip(stock, part.address + 3) if part.length > 8 else None
    if edited is None:
        pytest.skip("no raw payload partition in the synthetic image")
    good = build.apply(edited)
    t = plan.trailer_at
    buggy = good[:t] + stock[t:t + 4] + good[t + 4:]
    assert verify.verify(good, stock=stock)["checks"][1]["status"] == "pass"
    c = by(verify.verify(buggy, stock=stock))["V02-fields"]
    assert c["status"] == "fail" and [x["field"] for x in c["evidence"]["stale"]] == ["trailer-crc32"]


def test_a_builder_that_forgets_a_partition_crc_is_caught(stock):
    plan = build.plan_of(stock)
    part = next(e for e in plan.entries if e.compressed and e.ident not in (0x109, 0xD000))
    edited = flip(stock, part.address + 3)
    stale_p = edited  # nothing recomputed
    c = by(verify.verify(stale_p, stock=stock))["V02-fields"]
    ids = [x["field"] for x in c["evidence"]["stale"]]
    assert f"partition-crc16:{part.ident:04x}" in ids and "trailer-crc32" in ids


def test_partition_table_damage_is_caught_by_v01(stock):
    im = verify.parse(stock)
    e0, e1 = sorted(im.ents, key=lambda e: e.addr)[:2]
    # gap between partitions: raise the stored address of the second one
    row = im.table_at + 14 + 11 * e1.index + 2
    bad = flip(stock, row + 3, 0x10)
    s = st(verify.verify(bad, stock=stock))
    assert s["V01-structure"] == "fail" and s["V02-fields"] == "fail"
    # duplicate id: give the second entry the first entry's id
    b = bytearray(stock)
    b[im.table_at + 14 + 11 * e1.index:im.table_at + 14 + 11 * e1.index + 2] = e0.ident.to_bytes(2, "big")
    rep = verify.verify(bytes(b), stock=stock)
    assert st(rep)["V01-structure"] == "fail" and "duplicate partition id" in by(rep)["V01-structure"]["summary"]


def test_application_stream_damage_is_caught(stock):
    im = verify.parse(stock)
    rep = verify.verify(flip(stock, im.app_start + 40, 0xFF), stock=stock)
    s = st(rep)
    assert s["V01-structure"] == "fail" or s["V02-fields"] == "fail"
    assert rep["verdict"] == "fail"


def test_descriptor_words_disagreeing_with_the_stream_fail_v01(stock):
    im = verify.parse(stock)
    rep = verify.verify(flip(stock, im.desc_at + 8 * 4 + 0, 0x10), stock=stock)  # trailer position word
    assert st(rep)["V01-structure"] == "fail" and st(rep)["V02-fields"] == "fail" and st(rep)["V04-refuse-ranges"] == "fail"


def test_boot_area_edit_fails_policy_trust_and_sealed(stock):
    rep = verify.verify(flip(stock, 0x45), stock=stock)  # inside the 8051 stub / loader
    s = st(rep)
    assert s["V04-refuse-ranges"] == s["V05-trust-classes"] == s["V09-sealed"] == "fail", s
    assert by(rep)["V05-trust-classes"]["evidence"]["zones"][0]["zone"] == "stage 1/2 and stub"


def test_secure_r2_edit_fails_trust_and_sealed(stock):
    part = next(e for e in verify.parse(stock).ents if e.ident == 0x109)
    rep = verify.verify(flip(stock, part.addr + 0x200), stock=stock)
    s = st(rep)
    assert s["V05-trust-classes"] == s["V09-sealed"] == "fail", s
    assert any(r["region"] == "partition-0109" and not r["equal"] for r in by(rep)["V09-sealed"]["evidence"]["regions"])


def test_signature_tail_edit_fails_v06_never_recomputed(stock):
    im = verify.parse(stock)
    sig = verify._signature(im)
    rep = verify.verify(flip(stock, sig["signature_at"] + 5), stock=stock)
    s = st(rep)
    assert s["V06-signature"] == "fail" and rep["signature"]["status"] == "altered" and s["V05-trust-classes"] == "fail" and s["V09-sealed"] == "fail"


def test_payload_edit_with_fresh_fields_is_stale_signature_warn_and_trust_pass(stock):
    plan = build.plan_of(stock)
    part = next(e for e in plan.entries if not e.compressed and e.ident not in (0x109, 0xD000))
    edited = build.apply(flip(stock, part.address + 2))
    rep = verify.verify(edited, stock=stock)
    s = st(rep)
    assert s["V02-fields"] == "pass" and s["V05-trust-classes"] == "pass" and s["V09-sealed"] == "pass"
    assert s["V06-signature"] == "warn" and rep["signature"]["status"] == "stale-after-edit" and "STALE" in rep["signature"]["statement"]
    assert by(rep)["V05-trust-classes"]["evidence"]["checks_affected"]
    assert rep["verdict"] == "warn"


def test_changed_trailer_crc_on_a_usb_target_fails_the_refuse_range_on_a_programmer_target_warns():
    """Real-shaped trailer: a synthetic image sits below the Dell refuse range, so build one whose policy range is crossed."""
    pol = verify._policy(verify.DEFAULT_FAMILY)
    lo = int(pol["refuse"][0]["start"], 16)
    hi = int(pol["refuse"][0]["end"], 16)
    stock = signed()
    edited = flip(stock, 0x45)  # offset 0x45 is inside [0, 0x30000)
    assert lo <= 0x45 < hi
    usb = by(verify.verify(edited, stock=stock, target="usb"))["V04-refuse-ranges"]
    prog = by(verify.verify(edited, stock=stock, target="programmer"))["V04-refuse-ranges"]
    assert usb["status"] == "fail" and prog["status"] == "warn" and usb["evidence"]["ranges"][0]["changed_bytes"] == 1


def test_size_change_is_a_fail(stock):
    rep = verify.verify(stock + b"\0", stock=stock)
    assert st(rep)["V04-refuse-ranges"] == "fail" and st(rep)["V05-trust-classes"] == "fail"


def test_garbage_is_a_fail_not_a_crash():
    rep = verify.verify(bytes(5000))
    assert rep["verdict"] == "fail" and st(rep)["V01-structure"] == "fail" and st(rep)["V02-fields"] == "skip"


# ------------------------------------------------------------------ manifest and build report

@pytest.fixture(scope="module")
def manifest(stock):
    return man.from_image(stock, "verifier-fixture")


def test_manifest_from_the_image_is_consistent(stock, manifest):
    rep = verify.verify(stock, stock=stock, manifest=manifest, build_report={"output_sha256": hashlib.sha256(stock).hexdigest(), "size": len(stock)})
    assert st(rep)["V08-manifest"] == "pass", by(rep)["V08-manifest"]
    # no stock: the sealed fingerprints fall back to the manifest hashes
    rep2 = verify.verify(stock, manifest=manifest)
    assert st(rep2)["V09-sealed"] == "pass" and by(rep2)["V09-sealed"]["evidence"]["compared_with"] == "manifest"


@pytest.mark.parametrize("edit,needle", [
    (lambda m: m["target"].__setitem__("flash_bytes", m["target"]["flash_bytes"] + 4096), "flash_bytes"),
    (lambda m: m["base"].__setitem__("sha256_image", "0" * 64), "base sha256"),
    (lambda m: m["sealed"][0].__setitem__("hash", "sha256:xyz"), "malformed hash"),
    (lambda m: m["payload"][0].__setitem__("length", hex(int(m["payload"][0]["length"], 0) - 1)), "gap"),
    (lambda m: m["payload"].append(copy.deepcopy(m["payload"][0])), "duplicate region id"),
    (lambda m: m.__setitem__("expect", {"changed_sectors": 3}), "expect"),
    (lambda m: m.__setitem__("schema", "other/1"), "schema"),
])
def test_manifest_damage_is_caught(stock, manifest, edit, needle):
    m = copy.deepcopy(manifest)
    edit(m)
    c = by(verify.verify(stock, stock=stock, manifest=m))["V08-manifest"]
    assert c["status"] == "fail" and needle in " ".join(c["evidence"]["bad"]), c


def test_build_report_hash_mismatch_is_caught(stock):
    c = by(verify.verify(stock, stock=stock, build_report={"output_sha256": "ab" * 32}))["V08-manifest"]
    assert c["status"] == "fail"


def test_sealed_hash_in_manifest_that_does_not_match_warns_without_stock(stock, manifest):
    m = copy.deepcopy(manifest)
    m["sealed"][1]["hash"] = "sha256:" + "11" * 32
    assert st(verify.verify(stock, manifest=m))["V09-sealed"] == "warn"


# ------------------------------------------------------------------ HP stage-2 tail shape (66b)

def test_hp_tail_shape_is_recognised_carried_and_never_touched():
    data = hp_shaped()
    rep = verify.verify(data, stock=data)
    assert rep["signature"]["family"] == "rsa2048-786" and rep["signature"]["signature_len"] == 256 and rep["signature"]["block_len"] == 786
    assert st(rep)["V06-signature"] == "pass"
    sig_at = rep["signature"]["signature_at"]
    assert st(verify.verify(flip(data, sig_at + 1), stock=data))["V06-signature"] == "fail"
    assert st(verify.verify(flip(data, sig_at + 256 + 5), stock=data))["V06-signature"] == "fail"
    # editing inside the signed range leaves the tail carried and STALE
    plan = build.plan_of(data)
    part = next(e for e in plan.entries if not e.compressed and e.ident not in (0x109, 0xD000))
    edited = build.apply(flip(data, part.address + 2))
    rep2 = verify.verify(edited, stock=data)
    assert rep2["signature"]["status"] == "stale-after-edit" and st(rep2)["V06-signature"] == "warn"


def test_unsigned_image_says_so():
    data = build.apply(_base())
    rep = verify.verify(data, stock=data)
    assert rep["signature"]["family"] is None and st(rep)["V06-signature"] == "pass"


# ------------------------------------------------------------------ the judge hook

def test_judge_hook_pass_fail_raise_and_skip(stock):
    assert st(verify.verify(stock, judge=lambda d: (True, "ok")))["V10-boot-judge"] == "pass"
    assert st(verify.verify(stock, judge=lambda d: (False, "would not boot")))["V10-boot-judge"] == "fail"

    def boom(d):
        raise RuntimeError("x")
    assert st(verify.verify(stock, judge=boom))["V10-boot-judge"] == "fail"
    assert st(verify.verify(stock))["V10-boot-judge"] == "skip"


# ------------------------------------------------------------------ real dumps

def test_real_dell_dump_passes(dell):
    rep = verify.verify(dell, stock=dell)
    s = st(rep)
    assert [k for k, v in s.items() if v not in ("pass", "skip")] == [], s
    assert rep["signature"]["family"] == "ecdsa-p521-132"
    assert rep["signature"]["status"] == "carried-unchanged"
    assert by(rep)["V09-sealed"]["evidence"]["regions"]
    text = verify.render(rep)
    assert "ecdsa" in text


def test_real_dell_corrupt_boot_crc_fails(dell):
    f = next(f for f in build.evaluate(dell) if f.spec == "boot-crc32")
    bad = flip(dell, f.offset)
    rep = verify.verify(bad, stock=dell)
    s = st(rep)
    assert s["V02-fields"] == "fail" and s["V04-refuse-ranges"] == "fail" and s["V05-trust-classes"] == "pass"


def test_real_dell_pinned_less_edit_needs_the_programmer_target(dell):
    plan = build.plan_of(dell)
    part = next(e for e in plan.entries if e.ident == 0x820) if any(e.ident == 0x820 for e in plan.entries) else next(e for e in plan.entries if not e.compressed and e.ident not in (0x109, 0xD000))
    edited = build.apply(flip(dell, part.address + 2))
    usb = verify.verify(edited, stock=dell, target="usb")
    prog = verify.verify(edited, stock=dell, target="programmer")
    # the plain edit moves the trailer CRC-32, which lies in a refuse range: only pinning keeps it; the verifier says so
    assert st(usb)["V02-fields"] == "pass"
    assert st(usb)["V04-refuse-ranges"] == "fail" and st(prog)["V04-refuse-ranges"] == "warn"
    assert usb["signature"]["status"] == "stale-after-edit"


def test_every_real_image_passes_structure_fields_and_cross_checks():
    ran = 0
    for label, p in sorted(PATHS.items()):
        if p is None:
            continue
        try:
            data = identify.read_firmware(p)
        except FormatError:
            continue
        rep = verify.verify(data, stock=data)
        s = st(rep)
        assert s["V01-structure"] in ("pass", "warn") and s["V02-fields"] == s["V03-crc-cross"] == "pass", (label, s, by(rep)["V01-structure"]["summary"])
        assert s["V04-refuse-ranges"] == s["V05-trust-classes"] == "pass" and s["V09-sealed"] in ("pass", "warn"), (label, s)
        ran += 1
    if not ran:
        pytest.skip("no real images present")


# ---- a shrunk, kept-layout application or partition (the pin pass form) is the same image to the loader, not a damaged one ----

def _shrunk(ident=None):
    """(stock, pinned image) of a synthetic image whose application (or partition `ident`) stream was shrunk and pinned."""
    import zlib
    from mstarfw.build import pin as pinmod
    from mstarfw.codecs import deflate
    stock = build.apply(synthetic.build_image())
    plan = build.plan_of(stock)
    e = next((x for x in plan.entries if x.ident == ident), None)
    at, end = (e.address, e.end) if e else (plan.app_start, plan.app_end)
    content, used = deflate.inflate(stock[at:end])
    new = bytearray(content)
    new[4:len(new) - 4] = bytes(len(new) - 8)  # same inflated length, far less to compress
    z = zlib.compressobj(9, zlib.DEFLATED, -15, 8, 0)
    stream = z.compress(bytes(new)) + z.flush()
    assert len(stream) < used
    out = bytearray(stock)
    out[at:at + len(stream)] = stream
    return stock, pinmod.pin(bytes(out), stock, opt_in=True).image, used - len(stream)


def test_kept_layout_shrunk_application_passes_v01_v02():
    stock, img, dead = _shrunk()
    rep = verify.verify(img, stock=stock)
    s = st(rep)
    assert s["V01-structure"] == "pass" and s["V02-fields"] == "pass" and s["V05-trust-classes"] == "pass"
    assert by(rep)["V01-structure"]["evidence"]["application_dead_bytes_before_tail"] == dead > 0
    im = verify.parse(img)
    assert im.app_end == verify.parse(stock).app_end and im.app_slack == dead  # the end is the slot end, as the descriptor says


def test_kept_layout_shrunk_partition_passes_v01():
    stock, img, dead = _shrunk(0x820)
    rep = verify.verify(img, stock=stock)
    assert st(rep)["V01-structure"] == "pass" and st(rep)["V02-fields"] == "pass"
    assert by(rep)["V01-structure"]["evidence"]["partition_dead_bytes_before_tail"] == dead > 0


def test_kept_layout_still_catches_a_wrong_slot_tail():
    stock, img, _ = _shrunk()
    plan = build.plan_of(stock)
    # the size word at the slot end no longer matches the inflated length: the stream-derived end is used, the descriptor end disagrees
    assert V01_FAILS(verify.verify(flip(img, plan.app_end - 6), stock=stock))
    assert st(verify.verify(flip(img, plan.app_end - 6), stock=stock))["V01-structure"] == "fail"
    # a descriptor end moved past the slot (with no size word there) is damage as before
    d = plan.descriptor_at
    bad = bytearray(img)
    bad[d + 12:d + 16] = (plan.app_end + 8).to_bytes(4, "little")
    assert st(verify.verify(bytes(bad), stock=stock))["V01-structure"] == "fail"
    # a partition whose last 8 bytes are not (size, BE EF, CRC-16) after a shrink is still named
    stock2, img2, _ = _shrunk(0x820)
    e = next(x for x in build.plan_of(stock2).entries if x.ident == 0x820)
    assert st(verify.verify(flip(img2, e.end - 4), stock=stock2))["V01-structure"] == "fail"


def test_unshrunk_image_reports_no_dead_bytes(base_rep):
    assert "application_dead_bytes_before_tail" not in by(base_rep)["V01-structure"]["evidence"]
