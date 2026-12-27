"""The map of what the flash tool writes: it follows the tool's rules, and a changed rule is noticed. Made-up images only."""

import dataclasses
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gen_write_map", ROOT / "scripts/gen_write_map.py")
write_map = importlib.util.module_from_spec(spec)
spec.loader.exec_module(write_map)

from fwtool import flasher, gate, layout, protected_guard  # noqa: E402
from mstarfw.image import flashplan  # noqa: E402

SECTOR = layout.SECTOR


def test_the_committed_picture_is_up_to_date():
    assert write_map.main(["--check"]) == 0


def test_the_parts_cover_the_chip_once():
    parts = write_map.parts()
    assert parts[0].start == 0 and parts[-1].end == layout.FLASH_SIZE
    assert all(a.end == b.start for a, b in zip(parts, parts[1:]))


def test_every_protected_place_is_refused():
    answers = write_map.verdicts()
    places = [(lo, hi) for lo, hi, _ in layout.PROTECTED]
    for doc in protected_guard.load_data():
        if doc["family"] == layout.POLICY["family"]:
            places += [(int(r["start"], 16), int(r["end"], 16)) for image in doc["images"]
                       for r in protected_guard._image_ranges(doc, image) if r["space"] == "flash" and r["domain"] == "hdcp"]
    assert len(places) > len(layout.PROTECTED)
    for lo, hi in places:
        assert {answers[s] for s in range(lo - lo % SECTOR, hi, SECTOR)} == {write_map.REFUSED}, hex(lo)


@pytest.mark.parametrize("part", write_map.parts(), ids=lambda p: hex(p.start))
def test_the_two_tools_give_the_same_answer_for_a_real_plan(part):
    """One sector of each part, through the planner of fwtool and of preflight with whole made-up chips."""
    view = flashplan.policy_view(layout.POLICY["family"])
    before = bytes(layout.FLASH_SIZE)
    after = bytearray(before)
    erased = layout.CALIBRATION_AREA[0] <= part.start < layout.CALIBRATION_AREA[1]  # else only a whole calibration is taken
    after[part.start : part.start + SECTOR] = (b"\xff" if erased else b"\x5a") * SECTOR
    after = bytes(after)
    plan = flashplan.usb_plan(before, after, view, locked_span=False)
    try:
        flasher.Flasher._plan(before, after, True, ())
        refused = layout.NO_NEW_DATA[0] <= part.start < layout.NO_NEW_DATA[1]  # Flasher.apply asks this one itself
    except flasher.Refused:
        refused = True
    refused |= any(s["class"] == flashplan.REFUSE for s in plan["sectors"])
    assert refused == (part.verdict == write_map.REFUSED)


def test_a_changed_rule_makes_another_picture(monkeypatch):
    changes = [(layout, "PROTECTED", (*layout.PROTECTED, (0x200000, 0x201000, "one more"))), (layout, "NO_NEW_DATA", (0x400000, 0x900000)),
               (layout, "NO_NEW_DATA", (0x300000, layout.SAFE_FROM)), (gate, "SCRATCH_SECTOR", gate.SCRATCH_SECTOR - SECTOR),
               (layout, "CALIBRATION_AREA", (0xA30000, 0xA40000)), (layout, "FREE_AREA", layout.FREE_AREA + SECTOR)]
    for module, name, value in changes:
        with monkeypatch.context() as m:
            m.setattr(module, name, value)
            assert write_map.main(["--check"]) == 1, name


def test_a_gate_that_no_longer_asks_for_the_way_back_is_noticed(monkeypatch):
    monkeypatch.setattr(gate, "required", lambda *_a, **_k: gate.BASIC)
    assert write_map.main(["--check"]) == 1


def test_a_place_that_preflight_opens_or_closes_is_noticed(monkeypatch):
    view = flashplan.policy_view(layout.POLICY["family"])
    for changed in (dataclasses.replace(view, copies=()), dataclasses.replace(view, scratch=None)):
        with monkeypatch.context() as m:
            m.setattr(flashplan, "policy_view", lambda _family, changed=changed: changed)
            assert write_map.main(["--check"]) == 1


def test_the_picture_does_not_promise_safety():
    picture = write_map.SVG.read_text()
    assert "Allowed does not mean safe" in picture and "For this model only" in picture
    assert "**Allowed does not mean safe.**" in (ROOT / "docs/tools/flash-tool.md").read_text()
