"""fwtool consumes the reviewed reports before the first erase, and guards the landing pages.
Fake bridge only, synthetic images; nothing here touches a device. The reports are built by hand in the
mstarfw.preflight-usb/1 / mstarfw.build.verify shapes (fwtool does not import mstarfw)."""
import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fwtool import cli, flasher, layout, report
from fwtool.builder import boot_critical, changed_sectors
from fwtool.fake import FakeBridge
from fwtool.firmware import sha256
from fwtool.flash import FlashError
from fwtool.isp import IspFlash
from fwtool.journal import Journal
from test_fwtool import BASE, RESOURCE
from test_trailer_commit import TARGET as TRAILER_TARGET


def machine(image=BASE, config=None):
    bridge = FakeBridge(image)
    return bridge, flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None), config)


def preflight(base, target, *, locked_span=False, **over) -> dict:
    """What `mstarfw preflight --target usb` says, built from fwtool's own plan (a test double)."""
    plan = flasher.Flasher._plan(base, target, True, (), locked_span=locked_span)
    classes = {s: layout.write_class(s, base, target, locked_span=locked_span).kind for s in plan}
    critical = set(boot_critical(base, plan))
    doc = {
        "schema": report.PREFLIGHT_SCHEMA, "target": "usb", "family": {"declared": report.FAMILY, "known": True},
        "inputs": {"base": {"sha256": sha256(base), "size": len(base)}, "target": {"sha256": sha256(target), "size": len(target)}},
        "verdict": report.own_verdict(classes, critical), "plan_id": "0123456789ab",
        "sectors": [{"address": s, "class": classes[s], "boot_checked": s in critical} for s in plan],
        "write_order": list(plan),
        "gates": [{"id": g, "status": "deferred" if g in ("G5", "G6") else "pass"} for g in report.GATES],
        "offline_ok": True, "write_ready": False,
    }
    doc.update(over)
    return doc


def save(tmp_path, name, doc) -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(doc))
    return path


def review_of(tmp_path, doc, **kw) -> report.Review:
    return report.Review.load(save(tmp_path, "pre.json", doc), **kw)


def untouched(bridge) -> bool:
    return not bridge.erased and not bridge.programmed


# -- the report that matches ---------------------------------------------------------------------


def test_matching_report_is_accepted_and_its_hash_is_journaled(tmp_path):
    bridge, engine = machine()
    review = review_of(tmp_path, preflight(BASE, RESOURCE))
    assert engine.apply(RESOURCE, BASE, tmp_path / "s", review=review) == len(changed_sectors(BASE, RESOURCE))
    journal = Journal.load(tmp_path / "s")
    assert journal.preflight_sha256 == review.preflight_sha256 and journal.plan_id == "0123456789ab"
    assert bytes(bridge.memory) == RESOURCE


def test_envelope_form_is_accepted(tmp_path):
    doc = {"schema": "mstarfw.report/1", "data": preflight(BASE, RESOURCE)}
    review = review_of(tmp_path, doc)
    assert not review.check_images(BASE, RESOURCE)


def test_build_and_verify_reports_are_checked_when_given(tmp_path):
    sectors = changed_sectors(BASE, RESOURCE)
    build = {"output_sha256": sha256(RESOURCE), "size": len(RESOURCE),
             "footprint": {"sectors": len(sectors), "offsets": [hex(s) for s in sectors]}}
    verify = {"schema": report.VERIFY_SCHEMA, "image": {"sha256": sha256(RESOURCE)},
              "inputs": {"stock_sha256": sha256(BASE)}, "verdict": "warn", "summary": {"fail": 0}}
    pre = preflight(BASE, RESOURCE)
    ok = review_of(tmp_path, pre, build=save(tmp_path, "b.json", build), verify=save(tmp_path, "v.json", verify))
    assert ok.check_images(BASE, RESOURCE) == []
    assert ok.journal_fields()["build_report_sha256"] and ok.journal_fields()["verify_report_sha256"]
    for label, mutate in (("build", lambda b, v: b.update(output_sha256="0" * 64)),
                          ("build", lambda b, v: b["footprint"]["offsets"].append("0x1000")),
                          ("verifier", lambda b, v: v["image"].update(sha256="0" * 64)),
                          ("verifier", lambda b, v: v.update(verdict="fail", summary={"fail": 2})),
                          ("verifier", lambda b, v: v["inputs"].update(stock_sha256="0" * 64))):
        b, v = copy.deepcopy(build), copy.deepcopy(verify)
        mutate(b, v)
        bad = review_of(tmp_path, pre, build=save(tmp_path, "b.json", b), verify=save(tmp_path, "v.json", v))
        assert any(label in reason for reason in bad.check_images(BASE, RESOURCE)), (label, mutate)


# -- reports that must be refused before the first erase ------------------------------------------


def break_gate(doc):
    doc["gates"][2]["status"] = "fail"


def break_family(doc):
    doc["family"]["declared"] = "lg-27gp950"


def swap_class(doc):
    doc["sectors"][0]["class"] = "locked-span"


def drop_sector(doc):
    doc["sectors"].pop()


def add_sector(doc):
    doc["sectors"].append({"address": 0x200000, "class": "open", "boot_checked": False})


def reorder(doc):
    doc["write_order"].reverse()


def wrong_verdict(doc):
    doc["verdict"] = report.BOOT_CRITICAL


@pytest.mark.parametrize("mutate", [
    lambda d: d["inputs"]["target"].update(sha256="0" * 64),
    lambda d: d["inputs"]["base"].update(sha256="0" * 64),
    lambda d: d.update(schema="mstarfw.preflight-usb/2"),
    lambda d: d.update(offline_ok=False),
    lambda d: d.update(verdict="programmer-only"),
    lambda d: d.update(plan_id=""),
    lambda d: d.pop("sectors"),
    break_gate, break_family, swap_class, drop_sector, add_sector, reorder, wrong_verdict,
], ids=["target-hash", "base-hash", "schema", "offline", "programmer-only", "no-plan-id", "missing-key",
        "gate-fail", "family", "class", "missing-sector", "extra-sector", "order", "verdict"])
def test_a_report_that_does_not_match_refuses_before_the_first_erase(tmp_path, mutate):
    bridge, engine = machine()
    doc = preflight(BASE, RESOURCE)
    mutate(doc)
    with pytest.raises(flasher.Refused, match="report"):
        engine.apply(RESOURCE, BASE, tmp_path / "s", review=review_of(tmp_path, doc))
    assert untouched(bridge) and not (tmp_path / "s").exists()


def test_report_for_another_image_pair_is_refused(tmp_path):
    bridge, engine = machine()
    other = preflight(BASE, TRAILER_TARGET, locked_span=True)
    with pytest.raises(flasher.Refused, match="different"):
        engine.apply(RESOURCE, BASE, tmp_path / "s", review=review_of(tmp_path, other))
    assert untouched(bridge)


def test_report_for_a_different_chip_state_is_refused(tmp_path):
    """The chip holds one more changed sector than the base the report was made for: fwtool's own plan differs."""
    chip = bytearray(BASE)
    chip[0x200000] ^= 1
    bridge, engine = machine(bytes(chip))
    with pytest.raises(flasher.Refused, match="chip differs from the build base|disagrees"):
        engine.apply(RESOURCE, BASE, tmp_path / "s", review=review_of(tmp_path, preflight(BASE, RESOURCE)))
    assert untouched(bridge)


def test_without_a_report_nothing_changes(tmp_path):
    bridge, engine = machine()
    assert engine.apply(RESOURCE, BASE, tmp_path / "s") and Journal.load(tmp_path / "s").preflight_sha256 is None


# -- trailer commit through the report ------------------------------------------------------------


def test_trailer_commit_plan_needs_locked_span_and_a_matching_verdict(tmp_path):
    doc = preflight(BASE, TRAILER_TARGET, locked_span=True)
    assert doc["verdict"] == report.TRAILER_COMMIT and doc["write_order"][-1] == 0x2C2000
    bridge, engine = machine(config=flasher.Config(locked_span=True))
    assert engine.apply(TRAILER_TARGET, BASE, tmp_path / "s", review=review_of(tmp_path, doc))
    assert bytes(bridge.memory) == TRAILER_TARGET
    bridge, engine = machine()  # default config: the planner itself refuses, report or not
    with pytest.raises(flasher.Refused):
        engine.apply(TRAILER_TARGET, BASE, tmp_path / "t", review=review_of(tmp_path, doc))
    assert untouched(bridge)


# -- the command line -------------------------------------------------------------------------------


def cli_files(tmp_path, doc=None):
    for name, data in (("base", BASE), ("target", RESOURCE), ("chip", BASE)):
        (tmp_path / name).write_bytes(data)
    args = ["flash", "--base", str(tmp_path / "base"), "--target", str(tmp_path / "target")]
    if doc is not None:
        args += ["--preflight-report", str(save(tmp_path, "pre.json", doc))]
    return args


def test_cli_write_on_a_real_monitor_needs_the_report(tmp_path):
    args = cli_files(tmp_path) + ["--session", str(tmp_path / "s"), "--write"]
    assert cli.main(args) == 1  # refused before any device is opened (conftest fails any HID access)
    assert not (tmp_path / "s").exists()


def test_cli_dry_run_with_a_report_checks_it(tmp_path):
    good = cli_files(tmp_path, preflight(BASE, RESOURCE))
    assert cli.main(good) == 0
    bad_doc = preflight(BASE, RESOURCE)
    swap_class(bad_doc)
    assert cli.main(cli_files(tmp_path, bad_doc)) == 1
    stale = preflight(BASE, RESOURCE)
    stale["inputs"]["target"]["sha256"] = "0" * 64
    assert cli.main(cli_files(tmp_path, stale)) == 1
    unreadable = cli_files(tmp_path)[:] + ["--preflight-report", str(tmp_path / "missing.json")]
    assert cli.main(unreadable) == 1


def test_cli_simulated_write_with_a_report(tmp_path, monkeypatch):
    monkeypatch.setattr(IspFlash, "release", lambda self: None)
    args = cli_files(tmp_path, preflight(BASE, RESOURCE)) + ["--session", str(tmp_path / "s"),
                                                          "--simulate", str(tmp_path / "chip"), "--write"]
    assert cli.main(args) == 0
    assert Journal.load(tmp_path / "s").plan_id == "0123456789ab"
    bad = cli_files(tmp_path, {**preflight(BASE, RESOURCE), "offline_ok": False})
    chip_before = (tmp_path / "chip").read_bytes()
    assert cli.main(bad + ["--session", str(tmp_path / "s2"), "--simulate", str(tmp_path / "chip"), "--write"]) == 1
    assert (tmp_path / "chip").read_bytes() == chip_before and not (tmp_path / "s2").exists()


# -- the landing-page guard ------------------------------------------------------------------


def test_landing_hazard_follows_the_layout_classes():
    assert layout.landing_hazard(0x2C1600)  # lost a2 -> page 0x160000: partition 0109, refused
    assert layout.landing_hazard(0x2C0000)  # lost a2 -> page 0x000000: firmware
    assert layout.landing_hazard(0x2C0200)  # 0x020000: firmware
    assert not layout.landing_hazard(0x2D2C00)  # 0x2c0000: its sector holds no policy range
    assert not layout.landing_hazard(0x2C9400)  # 0x940000 is an opcode block, not a policy range
    assert not layout.landing_hazard(0x2D2D00)  # lands at 0x2d0000, free flash
    assert not layout.landing_hazard(0x2D3A00)  # 0x3a0000, free flash


def test_a_hazardous_landing_page_is_sent_one_byte_per_command():
    bridge = FakeBridge(BASE)
    flash = IspFlash(bridge, sleep=lambda _s: None)
    sent = []
    flash._program = lambda address, data: sent.append((address, len(data)))
    flash.program_page(0x2C1600, bytes(range(1, 9)))  # hazard: lost a2 would land in 0x160000
    assert sent == [(0x2C1600 + i, 1) for i in range(8)]
    sent.clear()
    flash.program_page(0x2D2D00, bytes(range(1, 9)))  # free-flash landing: still one command
    assert sent == [(0x2D2D00, 8)]
    with pytest.raises(FlashError):  # and a caller cannot ask for the full page there
        flash.program_page(0x2C1600, bytes(range(1, 9)), full=True)
