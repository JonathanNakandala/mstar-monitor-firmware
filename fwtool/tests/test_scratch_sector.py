"""The scratch sector 0xff0000 of the Dell UP2718Q.

`mstarfw preflight --target usb` accepts a plan whose ONLY changed sector is that one, so that the step test-sector (first USB
write and its undo) can be done. Nothing else became writable: with any other changed sector the scratch sector is
refused as before, its neighbours are refused, and the per-sector classifier still refuses it. Fake chips only.
"""
import dataclasses
import json
from pathlib import Path

import pytest


import privatedir
from fwtool import cli, flasher, gate, layout, ledger, report  # noqa: E402
from fwtool.fake import FakeBridge  # noqa: E402
from fwtool.isp import IspFlash  # noqa: E402
from fwtool.journal import Journal  # noqa: E402
from mstarfw.image import flashplan, preflight  # noqa: E402
from test_preflight_usb import FAMILY, _check, _dump, _gate, _usb  # noqa: E402

SCRATCH, SECTOR = gate.SCRATCH_SECTOR, layout.SECTOR
UNIT = "desk-monitor"
# One changed byte somewhere else: boot code, an open partition sector, the module sector, the trailer text, free flash below
# and above 8 MiB, both neighbours of the scratch sector, the last sector.
OTHERS = (0x0, 0x2FFFF, 0x1A0010, 0x374000, 0x2C2300, 0x2D0000, 0x400000, 0x940000, 0xFEF000, 0xFEFFFF, 0xFF1000, 0xFFF000)


@pytest.fixture(scope="module")
def dell() -> bytes:
    return _dump()


def with_scratch(image: bytes) -> bytes:
    """What `fwtool scratch` makes: the image with a test pattern in the scratch sector."""
    out = bytearray(image)
    out[SCRATCH:SCRATCH + SECTOR] = bytes(range(256)) * (SECTOR // 256)
    return bytes(out)


def flip(image: bytes, at: int) -> bytes:
    return image[:at] + bytes([image[at] ^ 1]) + image[at + 1:]


def before_view() -> flashplan.PolicyView:
    """The policy without the scratch sector."""
    return dataclasses.replace(flashplan.policy_view(FAMILY), scratch=None)


# -- the policy ----------------------------------------------------------------------------------------------------

def test_the_policy_names_exactly_that_sector_with_a_reason():
    pol = flashplan.load_policy(FAMILY)
    assert (int(pol["scratch"]["start"], 16), int(pol["scratch"]["end"], 16)) == (SCRATCH, SCRATCH + SECTOR) == (0xFF0000, 0xFF1000)
    assert "unused flash" in pol["scratch"]["reason"]
    assert flashplan.policy_view(FAMILY).scratch[:2] == (SCRATCH, SCRATCH + SECTOR)
    # it is not a range class: no list of the policy grew
    assert all(int(r["end"], 16) <= 0x400000 for k in ("refuse", "locked-span", "commit-last", "open") for r in pol[k])


def test_only_the_dell_policy_has_a_scratch_sector():
    files = sorted(Path(flashplan.__file__).resolve().parents[1].joinpath("data/layout_policy").glob("*.json"))
    assert [f.name for f in files if "scratch" in json.loads(f.read_text(encoding="utf-8"))] == ["dell-up2718q.json"]
    assert all("scratch" not in p for p in flashplan.profiles().values())
    assert all(flashplan.policy_view(f).scratch is None for f in flashplan.FAMILIES if f != FAMILY)


@pytest.mark.parametrize("scratch", [
    {"start": "0xFF0000", "end": "0xFF2000", "label": "x", "reason": "two sectors"},
    {"start": "0xFF0100", "end": "0xFF1100", "label": "x", "reason": "not aligned"},
    {"start": "0x3FF000", "end": "0x400000", "label": "x", "reason": "inside an open range"},
    {"start": "0x02F000", "end": "0x030000", "label": "x", "reason": "inside a refuse range"},
    {"start": "0x2C2000", "end": "0x2C3000", "label": "x", "reason": "the trailer sector"},
    {"start": "0x1000000", "end": "0x1001000", "label": "x", "reason": "outside the chip"},
    {"start": "0xFF0000", "end": "0xFF1000", "label": "x", "reason": " "},
    {"start": "0xFF0000", "end": "0xFF1000", "label": "x"},
    [0xFF0000, 0xFF1000],
])
def test_a_scratch_entry_that_is_not_one_free_sector_with_a_reason_is_refused(scratch):
    with pytest.raises(ValueError):
        flashplan.parse_policy({**flashplan.load_policy(FAMILY), "scratch": scratch})


def test_the_sector_classifier_is_unchanged(dell):
    view, target = flashplan.policy_view(FAMILY), with_scratch(dell)
    for locked in (False, True):
        for a in (SCRATCH - SECTOR, SCRATCH, SCRATCH + SECTOR):
            assert flashplan.classify_sector(view, a, dell, target, locked_span=locked) == (flashplan.REFUSE, flashplan.NO_RANGE)


# -- scratch only: accepted ---------------------------------------------------------------------------------------

def test_scratch_only_passes_the_offline_gates(dell):
    doc = _usb(dell, with_scratch(dell))
    assert doc["verdict"] == "partition-only" == doc["default_config_verdict"]
    assert [g["status"] for g in doc["gates"]] == ["pass", "pass", "pass", "pass", "deferred", "deferred", "deferred"]
    assert doc["offline_ok"] is True and doc["write_ready"] is False
    (row,) = doc["sectors"]
    assert (row["address"], row["class"], row["reason"], row["boot_checked"], row["page_mode"]) == (SCRATCH, "open", None, False, "single-byte")
    assert doc["write_order"] == [SCRATCH] and doc["landing_page_rule"]["applies"] is False
    assert _check(doc, "G2", "scratch-sector")["status"] == "pass"
    assert _gate(doc, "G4")["required"] == ["identity", "rehearsal"]  # what fwtool's ledger gate asks for this write
    assert gate.required([SCRATCH], dell, with_scratch(dell)) == ("E0", "E1")


def test_one_changed_byte_in_the_scratch_sector_is_scratch_only_too(dell):
    for at in (SCRATCH, SCRATCH + SECTOR - 1):
        doc = _usb(dell, flip(dell, at))
        assert doc["verdict"] == "partition-only" and [s["address"] for s in doc["sectors"]] == [SCRATCH]


def test_before_the_decision_the_same_image_was_programmer_only(dell):
    plan = flashplan.usb_plan(dell, with_scratch(dell), before_view())
    assert plan["verdict"] == "programmer-only" and plan["write_order"] == [] and plan["scratch_only"] is False
    assert (plan["sectors"][0]["class"], plan["sectors"][0]["reason"]) == ("refuse", flashplan.NO_RANGE)


def test_a_supplied_ledger_is_asked_for_identity_and_e1_only(dell):
    target = with_scratch(dell)
    assert _gate(_usb(dell, target, ledger={"identity", "E1"}), "G4")["status"] == "pass"
    assert _gate(_usb(dell, target, ledger={"identity"}), "G4")["status"] == "fail"


# -- scratch plus anything else: judged exactly as before -----------------------------------------------------------

@pytest.mark.parametrize("at", OTHERS, ids=hex)
def test_scratch_plus_one_other_byte_is_judged_as_before(dell, at):
    target = flip(with_scratch(dell), at)
    view = flashplan.policy_view(FAMILY)
    for locked in (False, True):
        now = flashplan.usb_plan(dell, target, view, locked_span=locked)
        assert now == flashplan.usb_plan(dell, target, before_view(), locked_span=locked)  # the whole plan, not only the verdict
        assert now["verdict"] == "programmer-only" and SCRATCH not in now["write_order"] and now["scratch_only"] is False
        row = next(s for s in now["sectors"] if s["address"] == SCRATCH)
        assert (row["class"], row["reason"]) == ("refuse", flashplan.NO_RANGE)
    doc = _usb(dell, target)
    assert doc["verdict"] == "programmer-only" and doc["offline_ok"] is False
    assert _gate(doc, "G2")["status"] == "fail" and _gate(doc, "G4")["status"] == "fail"
    assert f"{SCRATCH:#x}" in _check(doc, "G2", "no-refused-sector")["detail"]
    assert preflight.check_report(doc, base_sha256=doc["inputs"]["base"]["sha256"], target_sha256=doc["inputs"]["target"]["sha256"],
                                  allow=("partition-only", "partition+trailer-commit", "boot-critical"))


@pytest.mark.parametrize("at", OTHERS, ids=hex)
def test_the_other_byte_alone_is_judged_as_before(dell, at):
    target = flip(dell, at)
    for locked in (False, True):
        assert flashplan.usb_plan(dell, target, flashplan.policy_view(FAMILY), locked_span=locked) == flashplan.usb_plan(dell, target, before_view(), locked_span=locked)


@pytest.mark.parametrize("sector", [SCRATCH - SECTOR, SCRATCH + SECTOR], ids=hex)
def test_the_neighbouring_sectors_are_still_refused(dell, sector):
    assert sector in (0xFEF000, 0xFF1000)
    target = bytearray(dell)
    target[sector:sector + SECTOR] = bytes(range(256)) * (SECTOR // 256)
    doc = _usb(dell, bytes(target))
    assert doc["verdict"] == "programmer-only" and doc["write_order"] == [] and doc["offline_ok"] is False
    assert (doc["sectors"][0]["address"], doc["sectors"][0]["class"]) == (sector, "refuse")
    assert _gate(doc, "G2")["status"] == "fail" and _gate(doc, "G4")["status"] == "fail"


def test_a_shorter_or_longer_image_gets_no_scratch_exception(dell):
    view = flashplan.policy_view(FAMILY)
    longer = with_scratch(dell) + b"\xff" * SECTOR
    assert flashplan.usb_plan(dell, longer, view)["scratch_only"] is False
    assert flashplan.usb_plan(dell + b"\xff" * SECTOR, longer, view)["verdict"] == "programmer-only"


# -- other boards ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("family", [None, "samsung-odyssey-g5", "ktc-m27p20p", "cooler-master-gp27u", "hp-u28", "lg-28mq780", "dough-spectrum-one"])
def test_other_families_get_nothing(dell, family):
    doc = preflight.usb_preflight(dell, with_scratch(dell), family=family)
    assert doc["verdict"] is None and doc["offline_ok"] is False and doc["sectors"] == [] and doc["write_order"] == []
    assert [g["status"] for g in doc["gates"]] == ["fail"] + ["not-evaluated"] * 6


# -- fwtool: write, restore, record E2 (a fake chip that does not say it is simulated) ------------------------------

class Real(FakeBridge):
    simulated = False


@pytest.fixture
def book(tmp_path, monkeypatch):
    directory = privatedir.records(tmp_path, monkeypatch, UNIT, make=True)
    records = [{"experiment": e, "outcome": "pass", "at": "2026-01-01T00:00:00Z", "session_sha256": "1" * 64} for e in ("E0", "E1")]
    doc = {"schema": ledger.SCHEMA, "units": [{"label": UNIT, "family": FAMILY, "jedec": layout.JEDEC_ID.hex(), "size": layout.FLASH_SIZE, "records": records}]}
    (directory / ledger.FILE_NAME).write_text(json.dumps(doc))
    return directory


def engine(bridge) -> flasher.Flasher:
    return flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None), flasher.Config(link_frames=0, unit=UNIT))


def review_of(tmp_path, base: bytes, target: bytes) -> report.Review:
    path = tmp_path / "pre.json"
    path.write_text(json.dumps(_usb(base, target)))
    return report.Review.load(path)


def test_e2_end_to_end_with_the_real_preflight_report(dell, tmp_path, book):
    target = with_scratch(dell)
    review = review_of(tmp_path, dell, target)
    assert review.check_images(dell, target) == []
    bridge = Real(dell)
    assert engine(bridge).apply(target, dell, tmp_path / "S3", review=review) == 1
    assert bytes(bridge.memory) == target and set(bridge.erased) == {SCRATCH}
    assert engine(bridge).restore(tmp_path / "S3") == 1
    assert bytes(bridge.memory) == dell and set(bridge.erased) == {SCRATCH}
    journal = Journal.load(tmp_path / "S3")
    assert journal.plan_id == review.preflight["plan_id"] and journal.restoring and journal.complete
    argv = ["record", "E2", "--unit", UNIT, "--session", str(tmp_path / "S3"), "--outcome", "pass", "--append"]
    assert cli.main(argv) == 0
    assert [(r["experiment"], r["outcome"]) for r in ledger.load(book).records_for(UNIT)] == [("E0", "pass"), ("E1", "pass"), ("E2", "pass")]


def test_fwtool_refuses_the_report_of_scratch_plus_another_sector(dell, tmp_path, book):
    target = flip(with_scratch(dell), 0x300000)  # free flash that fwtool itself would write
    review = review_of(tmp_path, dell, target)
    assert any("programmer-only" in r for r in review.check_images(dell, target))
    bridge = Real(dell)
    with pytest.raises(flasher.Refused):
        engine(bridge).apply(target, dell, tmp_path / "S", review=review)
    assert not bridge.erased and not bridge.programmed and bytes(bridge.memory) == dell
