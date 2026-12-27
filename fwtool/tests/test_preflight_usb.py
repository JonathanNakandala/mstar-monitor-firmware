"""`mstarfw preflight --target usb`, gates G0-G6, offline, on the private Dell dump (read only) and synthetic images.

Fake chips only: nothing here opens a device. The dump-based tests skip when the dump is absent. Images are built in
memory; the CLI test writes two 16 MiB files into tmp_path and deletes them as soon as the command has run.
"""
import json
import zlib
from functools import lru_cache

import pytest
from typer.testing import CliRunner

import imagelib  # noqa: E402

from fwtool import layout as fw_layout, steps  # noqa: E402
from mstarfw import build, synthetic  # noqa: E402
from mstarfw.build import pin as pinmod  # noqa: E402
from mstarfw.cli import app  # noqa: E402
from mstarfw.codecs import deflate  # noqa: E402
from mstarfw.core.errors import FormatError  # noqa: E402
from mstarfw.image import flashplan, identify, preflight, sigfamily  # noqa: E402

runner = CliRunner()
FAMILY = "dell-up2718q"
GATES = ["G0", "G1", "G2", "G3", "G4", "G5", "G6"]


# -- images ------------------------------------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _dump() -> bytes:
    p = imagelib.real_image_paths().get("dell")
    if p is None:
        pytest.skip("dell image absent")
    try:
        return identify.read_firmware(p)
    except FormatError:
        pytest.skip("Git LFS pointer")


@pytest.fixture(scope="module")
def dell() -> bytes:
    return _dump()


def _pack(content: bytes) -> bytes:
    best = None
    for level, mem, strat in ((9, 8, 0), (9, 9, 0), (9, 7, 1), (9, 8, 1), (8, 8, 0)):
        c = zlib.compressobj(level, zlib.DEFLATED, -15, mem, strat)
        out = c.compress(content) + c.flush()
        best = out if best is None or len(out) < len(best) else best
    return best


def _edit_partition(stock: bytes, ident: int) -> bytes:
    plan = build.plan_of(stock)
    e = next(x for x in plan.entries if x.ident == ident)
    content, _ = deflate.inflate(stock[e.address:e.end])
    new = bytearray(content)
    new[:1500] = bytes(1500)
    stream = _pack(bytes(new))
    out = bytearray(stock)
    out[e.address:e.address + len(stream)] = stream
    return bytes(out)


def _edit_app(stock: bytes) -> bytes:
    plan = build.plan_of(stock)
    content, used = deflate.inflate(stock[plan.app_start:plan.app_end])
    new = bytearray(content)
    new[0x4000:0x4000 + 2000] = bytes(2000)
    stream = _pack(bytes(new))
    assert len(stream) < used
    out = bytearray(stock)
    out[plan.app_start:plan.app_start + len(stream)] = stream
    return bytes(out)


@lru_cache(maxsize=None)
def _case(name: str) -> bytes:
    stock = _dump()
    if name == "pinned-0820":
        return pinmod.pin(_edit_partition(stock, 0x820), stock, opt_in=True).image
    if name == "unpinned-0820":
        return build.apply(_edit_partition(stock, 0x820))
    if name == "pinned-app":
        return pinmod.pin(_edit_app(stock), stock, opt_in=True).image
    if name == "unpinned-app":
        return build.apply(_edit_app(stock))
    raise KeyError(name)


def _usb(base: bytes, target: bytes, **kw) -> dict:
    kw.setdefault("family", FAMILY)
    return preflight.usb_preflight(base, target, **kw)


def _gate(doc: dict, gid: str) -> dict:
    return next(g for g in doc["gates"] if g["id"] == gid)


def _check(doc: dict, gid: str, cid: str) -> dict:
    return next(c for c in _gate(doc, gid)["checks"] if c["check"] == cid)


# -- the verdicts of the plan --------------------------------------

def test_pinned_0820_edit_is_partition_only(dell):
    doc = _usb(dell, _case("pinned-0820"))
    assert doc["verdict"] == "partition-only" == doc["default_config_verdict"]
    assert doc["required_level"] == "L1" and doc["requires"] == []
    assert [g["status"] for g in doc["gates"]] == ["pass", "pass", "pass", "pass", "deferred", "deferred", "deferred"]
    addrs = [s["address"] for s in doc["sectors"]]
    assert addrs and 0x10000 not in addrs and 0x2C2000 not in addrs
    assert {s["class"] for s in doc["sectors"]} == {"open"} and not any(s["boot_checked"] for s in doc["sectors"])
    assert doc["offline_ok"] is True and doc["write_ready"] is False
    assert doc["signature"]["status"] == "stale" and doc["signature"]["carried_unchanged"] is True  # [0, trailer) changed, string carried


def test_unpinned_0820_edit_is_partition_plus_trailer_commit(dell):
    doc = _usb(dell, _case("unpinned-0820"))
    assert doc["verdict"] == "partition+trailer-commit"
    assert doc["default_config_verdict"] == "programmer-only"  # fwtool's default Config refuses the trailer sector
    assert doc["required_level"] == "L2" and any("locked_span" in r for r in doc["requires"])
    last = next(s for s in doc["sectors"] if s["address"] == 0x2C2000)
    assert last["class"] == "commit-last" and doc["write_order"][-1] == 0x2C2000
    assert doc["offline_ok"] is True
    assert "trailer-rewrite" in _gate(doc, "G4")["required"] and "partition:0820" in _gate(doc, "G4")["required"]


def test_unpinned_application_edit_is_programmer_only(dell):
    doc = _usb(dell, _case("unpinned-app"))
    assert doc["verdict"] == "programmer-only" and doc["offline_ok"] is False
    assert _gate(doc, "G2")["status"] == "fail"
    assert "0x10000" in _check(doc, "G2", "no-refused-sector")["detail"] and 0x10000 not in doc["write_order"]


def test_pinned_application_edit_is_boot_critical(dell):
    doc = _usb(dell, _case("pinned-app"))
    assert doc["verdict"] == "boot-critical" and doc["required_level"] == "L3"
    assert any("--boot-critical" in r for r in doc["requires"])
    boot = [s["address"] for s in doc["sectors"] if s["boot_checked"]]
    assert boot and 0x10000 not in boot
    order = doc["write_order"]  # boot-checked sectors after every other open sector (fwtool Flasher._plan)
    assert order[-len(boot):] == boot or set(order[-len(boot):]) == set(boot)
    assert "boot-range-write" in _gate(doc, "G4")["required"] and doc["offline_ok"] is True


def test_identical_images_are_a_rehearsal_and_nothing_more(dell):
    doc = _usb(dell, dell)
    assert doc["verdict"] == "no-change" and doc["sectors"] == [] and doc["write_order"] == []
    assert _check(doc, "G2", "something-to-write")["status"] == "pass"
    assert _gate(doc, "G4")["required"] == ["identity"] and doc["write_ready"] is False


# -- unknown families: no gate may pass --------------------------------------------------------------------------

def _no_gate_passes_after_g0(doc: dict) -> None:
    assert _gate(doc, "G0")["status"] == "fail"
    assert [g["status"] for g in doc["gates"][1:]] == ["not-evaluated"] * 6
    assert doc["offline_ok"] is False and doc["write_ready"] is False and doc["verdict"] is None and doc["plan_id"] is None


def test_no_declared_family_fails_g0(dell):
    _no_gate_passes_after_g0(_usb(dell, _case("pinned-0820"), family=None))


@pytest.mark.parametrize("name", ["ktc-example", "dell-up3218k", "Dell-UP2718Q", ""])
def test_unlisted_family_fails_g0(dell, name):
    doc = _usb(dell, _case("pinned-0820"), family=name)
    _no_gate_passes_after_g0(doc)
    assert doc["family"]["known"] is False


def test_other_family_image_fails_the_geometry_even_with_the_dell_name():
    foreign = synthetic.build_image(signature=True)
    foreign = foreign + b"\xff" * (flashplan.FAMILIES[FAMILY]["flash_bytes"] - len(foreign))
    doc = _usb(foreign, foreign)
    _no_gate_passes_after_g0(doc)
    assert any(c["status"] == "fail" and c["check"].startswith("anchor:") for c in _gate(doc, "G0")["checks"])


@pytest.mark.parametrize("label", ["lg", "ktc", "gp27u"])
def test_real_foreign_images_fail_g0(label):
    p = imagelib.real_image_paths().get(label)
    if p is None:
        pytest.skip(f"{label} image absent")
    try:
        data = identify.read_firmware(p)
    except FormatError:
        pytest.skip("not a firmware file here")
    doc = _usb(data, data)
    _no_gate_passes_after_g0(doc)


def test_manifest_family_must_agree(dell):
    doc = _usb(dell, _case("pinned-0820"), manifest={"target": {"family": "dell-up3218k"}})
    assert _check(doc, "G0", "manifest-family")["status"] == "fail" and _gate(doc, "G0")["status"] == "fail"


def test_wrong_size_fails_g0(dell):
    doc = _usb(dell, _case("pinned-0820")[:-4096])
    assert _check(doc, "G0", "size:target")["status"] == "fail"
    assert doc["gates"][1]["status"] == "not-evaluated"


# -- G1 ---------------------------------------------------------------------------------------------------------

def test_stale_crc_in_target_fails_g1(dell):
    bad = bytearray(_case("pinned-0820"))
    bad[0x1A3000] ^= 1  # a content byte: the partition CRC-16 and the trailer CRC-32 are now stale
    doc = _usb(dell, bytes(bad))
    assert _check(doc, "G1", "V1-fields")["status"] == "fail" and doc["offline_ok"] is False


def test_verifiers_are_listed_when_skipped_and_used_when_supplied(dell):
    t = _case("pinned-0820")
    doc = _usb(dell, t)
    assert [s["verifier"] for s in doc["skipped_verifiers"]] == ["V2", "V4", "V5"]
    ok = _usb(dell, t, verifiers={"V2": {"status": "pass", "detail": "boots"}, "V4": {"status": "pass"}, "V5": {"status": "pass"}})
    assert ok["skipped_verifiers"] == [] and _gate(ok, "G1")["status"] == "pass"
    bad = _usb(dell, t, verifiers={"V4": {"status": "fail", "detail": "hang"}})
    assert _gate(bad, "G1")["status"] == "fail" and [s["verifier"] for s in bad["skipped_verifiers"]] == ["V2", "V5"]


def test_expect_footprint_is_checked(dell):
    t = _case("unpinned-0820")
    bad = _usb(dell, t, manifest={"target": {"family": FAMILY}, "expect": {"forbidden": ["0x2c2000"]}})
    assert _check(bad, "G1", "V6-footprint")["status"] == "fail"
    n = len(_usb(dell, t)["sectors"])
    good = _usb(dell, t, manifest={"target": {"family": FAMILY}, "expect": {"changed_sectors": n}})
    assert _check(good, "G1", "V6-footprint")["status"] == "pass"
    assert _check(_usb(dell, t, manifest={"target": {"family": FAMILY}, "expect": {"changed_sectors_max": n - 1}}), "G1", "V6-footprint")["status"] == "fail"


# -- G2: classes, locked spans, page mode and the landing-page rule ----------------------------------------------

@pytest.mark.parametrize("at", [0x2C2258, 0x2C2264, 0x2C2300, 0x2C2FFF, 0x2C3000, 0x2CFFFF])
def test_a_changed_locked_span_byte_is_refused(dell, at):
    t = bytearray(_case("unpinned-0820"))
    t[at] ^= 1
    doc = _usb(dell, bytes(t))
    assert doc["verdict"] == "programmer-only" and _gate(doc, "G2")["status"] == "fail"
    assert "locked span" in _check(doc, "G2", "no-refused-sector")["detail"] or at in (0x2C2258,)


def test_changes_below_the_floor_or_in_0109_or_free_flash_are_refused(dell):
    # 0xFF0000 alone is the scratch sector (test_scratch_sector.py); its two neighbours stay refused
    for at in (0x0, 0x2FFFF, 0x15E478, 0x17E47F, 0x400000, 0x940000, 0xFEF000, 0xFEFFFF, 0xFF1000, 0xFFF000):
        t = bytearray(dell)
        t[at] ^= 1
        doc = _usb(dell, bytes(t))
        assert doc["verdict"] == "programmer-only", hex(at)
        assert next(s for s in doc["sectors"] if s["address"] == at - at % 4096)["class"] == "refuse"


def test_page_mode_is_stated_and_the_landing_rule_applies_to_a1_zero(dell):
    t = bytearray(dell)
    t[0x1A0010] ^= 1  # page 0x1a0000: a2 a1 = 1a 00; a lost a2 byte programs page 0 of block 00: boot code
    doc = _usb(dell, bytes(t))
    pm, lr = doc["page_mode"], doc["landing_page_rule"]
    assert "full-page" in pm["default"] and pm["full_page_sectors"] == 1 and pm["single_byte_sectors"] == 0
    # the whole sector is reprogrammed, so its pages 0-2 (a1 = 00, 01, 02) all land in firmware (0x0, 0x10000, 0x20000)
    assert lr["applies"] is True and lr["protected_landings"] == [{"program_page": 0x1A0000 + 0x100 * i, "lost_a2_lands_at": 0x10000 * i} for i in range(3)]
    assert _check(doc, "G2", "landing-page-rule")["status"] == "warn" and _gate(doc, "G2")["status"] == "pass"
    assert any("guard for the lost-a2" in r for r in doc["requires"])
    strict = _usb(dell, bytes(t), strict_landing_page=True)
    assert _check(strict, "G2", "landing-page-rule")["status"] == "fail" and _gate(strict, "G2")["status"] == "fail"


@pytest.mark.parametrize("page", [0x1A1600, 0x1A1700])
def test_landing_rule_covers_0109_pages(dell, page):
    t = bytearray(dell)
    t[page + 1] ^= 1  # a1 = 16 / 17: block 0x16/0x17 page 0 is inside partition 0109
    lr = _usb(dell, bytes(t))["landing_page_rule"]
    assert lr["applies"] and {"program_page": page, "lost_a2_lands_at": (page >> 8 & 0xFF) << 16} in lr["protected_landings"]


def test_the_pinned_0820_edit_does_not_trigger_the_landing_rule(dell):
    doc = _usb(dell, _case("pinned-0820"))
    assert doc["landing_page_rule"]["applies"] is False and _check(doc, "G2", "landing-page-rule")["status"] == "pass"
    assert doc["page_mode"]["full_page_sectors"] == len(doc["sectors"])


def test_module_sector_is_single_byte_mode(dell):
    t = bytearray(dell)
    t[0x374000] = 0x55
    doc = _usb(dell, bytes(t))
    s = next(x for x in doc["sectors"] if x["address"] == 0x374000)
    assert s["page_mode"] == "single-byte" and s["class"] == "open"
    assert doc["page_mode"]["single_byte_sectors"] == 1 and doc["landing_page_rule"]["applies"] is False


# -- the classes agree with fwtool over the whole chip ----------------------------------------------------------

@pytest.mark.parametrize("locked", [False, True])
def test_classes_match_fwtool_for_every_sector(locked):
    n = flashplan.FAMILIES[FAMILY]["flash_bytes"]
    view = flashplan.policy_view(FAMILY)
    base = bytes(n)
    target = bytearray(n)
    for a in range(0, n, 4096):
        target[a] = 1  # every sector differs at its first byte
    for a in (0x2C2260, 0x2C2300):
        target[a] = 1
    target = bytes(target)
    stricter = 0
    for a in range(0, n, 4096):
        fw = fw_layout.write_class(a, base, target, locked_span=locked)
        mine = flashplan.classify_sector(view, a, base, target, locked_span=locked)[0]
        if fw.kind == "refuse":
            assert mine == "refuse", hex(a)
        elif a < 0x400000:
            assert mine == fw.kind, hex(a)
        else:
            assert mine == "refuse", hex(a)  # preflight fences free flash from 0x400000 outright (stricter than fwtool)
            stricter += 1
    assert stricter > 0


def test_policy_view_reads_the_json_file_fwtool_reads():
    assert flashplan.load_policy(FAMILY) == fw_layout.load_policy()
    assert flashplan.policy_sha256(FAMILY) == __import__("hashlib").sha256(fw_layout.POLICY_FILE.read_bytes()).hexdigest()
    assert flashplan.landing_page(0x1A2000) == fw_layout.landing_page(0x1A2000)
    assert all(flashplan.page_mode(a) == ("single-byte" if a >= fw_layout.SAFE_FROM or a == fw_layout.MODULE_AREA else "full-page") for a in (0x1000, 0x374000, 0x940000, 0xFF0000))


# -- G3 signature ------------------------------------------------------------------------------------------------

def test_unchanged_signature_statement(dell):
    sig = _usb(dell, _case("pinned-0820"))["signature"]
    assert sig["family"] == "ecdsa-p521-132" and len(sig["sha256_16"]) == 16
    nochange = _usb(dell, dell)["signature"]
    assert nochange["status"] == "unchanged"


@pytest.mark.parametrize("how", ["strip", "replace", "extend"])
def test_a_stripped_or_changed_signature_fails_g3(dell, how):
    t = bytearray(_case("pinned-0820"))
    sf = sigfamily.detect(bytes(t), build.plan_of(dell).trailer_at)
    at = sf.signature_at
    if how == "strip":
        t[at:at + 264] = bytes(264)
    elif how == "replace":
        t[at] = ord("0") if t[at] != ord("0") else ord("1")
    else:
        t[at + 264:at + 266] = b"ab"
    doc = _usb(dell, bytes(t))
    assert _gate(doc, "G3")["status"] == "fail" and doc["offline_ok"] is False


def test_the_report_carries_no_signature_or_key_bytes(dell):
    doc = _usb(dell, _case("unpinned-0820"))
    text = json.dumps(doc)
    sf = sigfamily.detect(dell, build.plan_of(dell).trailer_at)
    assert dell[sf.signature_at:sf.signature_at + 264].decode() not in text
    for e in build.plan_of(dell).entries:
        if e.ident in (0x817, 0x827, 0x109):
            assert dell[e.address:e.address + 32].hex() not in text


# -- G4-G6 -------------------------------------------------------------------------------------------------------

def test_g4_uses_a_supplied_ledger_and_g5_g6_stay_deferred(dell):
    t = _case("pinned-0820")
    need = _gate(_usb(dell, t), "G4")["required"]
    assert {"identity", "rehearsal", "test-sector", "first-data-write", "partition:0820", "fault-sweep:partition-only"} <= set(need)
    full = _usb(dell, t, ledger=set(need))
    assert _gate(full, "G4")["status"] == "pass"
    assert [g["status"] for g in full["gates"][4:]] == ["pass", "deferred", "deferred"]
    assert full["offline_ok"] is True and full["write_ready"] is False
    short = _usb(dell, t, ledger=set(need) - {"test-sector"})
    assert _gate(short, "G4")["status"] == "fail" and "test-sector" in _check(short, "G4", "records")["detail"] and short["offline_ok"] is False


def test_step_names_are_those_of_fwtool_and_a_ledger_may_hold_the_codes(dell):
    assert preflight.STEP_NAMES == {code: steps.NAMES[code] for code in preflight.STEP_NAMES}
    t = _case("pinned-0820")
    codes = {name: code for code, name in preflight.STEP_NAMES.items()}
    held = {codes.get(n, n) for n in _gate(_usb(dell, t), "G4")["required"]}
    assert {"E1", "E2", "E3"} <= held
    assert _gate(_usb(dell, t, ledger=held), "G4")["status"] == "pass"
    assert _gate(_usb(dell, t, ledger=held - {"E2"}), "G4")["status"] == "fail"


def test_the_old_name_of_the_boot_range_step_still_counts(dell):
    t = _case("pinned-app")
    others = set(_gate(_usb(dell, t), "G4")["required"]) - {"boot-range-write"}
    assert _gate(_usb(dell, t, ledger=others), "G4")["status"] == "fail"
    for name in ("boot-range-write", "step9"):
        assert _gate(_usb(dell, t, ledger=others | {name}), "G4")["status"] == "pass"


def test_nothing_in_the_offline_report_can_authorise_a_write(dell):
    for name in ("pinned-0820", "unpinned-0820", "pinned-app"):
        doc = _usb(dell, _case(name), ledger=set(_gate(_usb(dell, _case(name)), "G4")["required"]))
        assert doc["write_ready"] is False and _gate(doc, "G6")["status"] == "deferred"


# -- the report as a contract for R38 ---------------------------------------------------------------------------

def test_plan_id_is_deterministic_and_bound_to_the_inputs(dell):
    a, b = _usb(dell, _case("pinned-0820")), _usb(dell, _case("pinned-0820"))
    assert a == b and len(a["plan_id"]) == 12
    assert _usb(dell, _case("unpinned-0820"))["plan_id"] != a["plan_id"]


def test_check_report_gates_a_consumer(dell):
    t = _case("pinned-0820")
    doc = _usb(dell, t)
    base_sha, tgt_sha = doc["inputs"]["base"]["sha256"], doc["inputs"]["target"]["sha256"]
    assert preflight.check_report(doc, base_sha256=base_sha, target_sha256=tgt_sha) == []
    assert preflight.check_report(json.loads(json.dumps(doc)), base_sha256=base_sha, target_sha256=tgt_sha) == []
    assert any("different base or target" in p for p in preflight.check_report(doc, base_sha256=base_sha, target_sha256="0" * 64))
    assert any("not among the allowed" in p for p in preflight.check_report(doc, base_sha256=base_sha, target_sha256=tgt_sha, allow=("boot-critical",)))
    assert any("missing key" in p for p in preflight.check_report({"schema": preflight.USB_SCHEMA}, base_sha256="", target_sha256=""))
    bad = _usb(dell, _case("unpinned-app"))
    assert preflight.check_report(bad, base_sha256=bad["inputs"]["base"]["sha256"], target_sha256=bad["inputs"]["target"]["sha256"], allow=("programmer-only",))
    unknown = _usb(dell, t, family="nope")
    assert any("offline gate" in p for p in preflight.check_report(unknown, base_sha256=base_sha, target_sha256=tgt_sha, allow=(None,)))


# -- the command ---------------------------------------------------------------------------------------------------

def test_cli_usb_report(dell, tmp_path):
    base, tgt = tmp_path / "base.bin", tmp_path / "target.bin"
    base.write_bytes(dell)
    tgt.write_bytes(_case("pinned-0820"))
    try:
        r = runner.invoke(app, ["preflight", str(tgt), "--reference", str(base), "--target", "usb", "--family", FAMILY, "--json"])
        assert r.exit_code == 0, r.stdout
        doc = json.loads(r.stdout)["data"]
        assert all(k in doc for k in preflight.REQUIRED_KEYS) and doc["verdict"] == "partition-only"
        assert preflight.check_report(doc, base_sha256=doc["inputs"]["base"]["sha256"], target_sha256=doc["inputs"]["target"]["sha256"]) == []
        txt = runner.invoke(app, ["preflight", str(tgt), "--reference", str(base), "--target", "usb", "--family", FAMILY, "--no-color"])
        assert txt.exit_code == 0 and "G6" in txt.stdout and "write authorised: no" in txt.stdout
        assert runner.invoke(app, ["preflight", str(tgt), "--reference", str(base), "--target", "usb"]).exit_code == 1  # no family declared
        assert runner.invoke(app, ["preflight", str(tgt), "--reference", str(base), "--target", "usb", "--family", "other"]).exit_code == 1
        assert runner.invoke(app, ["preflight", str(tgt), "--target", "usb", "--family", FAMILY]).exit_code == 3  # no reference
        assert runner.invoke(app, ["preflight", str(tgt), "--reference", str(base), "--target", "tape"]).exit_code == 3
        led = tmp_path / "ledger.json"
        led.write_text(json.dumps({"records": [{"id": i} for i in _gate(doc, "G4")["required"]]}))
        r2 = runner.invoke(app, ["preflight", str(tgt), "--reference", str(base), "--target", "usb", "--family", FAMILY, "--ledger", str(led), "--json"])
        assert json.loads(r2.stdout)["data"]["gates"][4]["status"] == "pass" and doc["write_ready"] is False
    finally:
        base.unlink()
        tgt.unlink()


def test_the_file_preflight_is_unchanged_without_target():
    img = synthetic.build_image(signature=True)
    assert preflight.run(img, img)[0].id == "partition-table"
    assert [c.id for c in preflight.run(img, img)] == list(preflight.CHECKS)
