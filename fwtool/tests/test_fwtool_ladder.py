"""The no-programmer ladder past the clamp (fwtool/ladder.py), on the real stock image and a fake chip:
each stage, its record, every refusal, the way back over USB and over HDMI. Needs the flash dump, the
built manager, the built menu (build_custom.py) and what the slot lint reads; skipped without them.
Every image copy made here is deleted after its test."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import privatedir
from fwtool import steps
from fwtool import slot

from fwtool import builder, cli, codecopy, flasher, gate, ladder, layout, ledger, module, noprog, record
from fwtool.fake import Faults, PowerLost
from fwtool.firmware import app_stream, sha256
from fwtool.isp import IspFlash
from fwtool.manifest import PatchSet
from test_fwtool import REAL_DUMP
from test_fwtool_ledger_gate import UNIT, Real, untouched
from test_fwtool_no_programmer import Typed, backup_dir, write_ledger
from test_recover_ddc import erases, held, run

ROOT = Path(__file__).resolve().parents[2]
PATCHES = ROOT / "fwtool" / "patches"
from realdump import MANAGER, MENU, STOCK_APP  # noqa: E402  (the slot lint compares with the last one)
pytestmark = pytest.mark.skipif(
    not (REAL_DUMP.exists() and MANAGER.exists() and (MENU / "menu.bin").exists() and STOCK_APP.exists()),
    reason="needs the flash dump, the built menu and the decompressed application")

STAGES = tuple(s for s in ladder.STAGES if not s.name.startswith("cal-"))  # those: test_calibration_store.py
NAMES = [s.name for s in STAGES]
BEFORE_FIRST = ("E0", "E1", "E2", "E20")
# The menu code as built: `fwtool copy` takes nothing the slot lint does not pass.
BODY = (MENU / "menu.bin").read_bytes() if (MENU / "menu.bin").exists() else b""
FACTS = json.loads((MENU / "menu.json").read_text()) if (MENU / "menu.json").exists() else {"entry": 0, "hooks": []}
JUNK = bytes(range(256)) * 24  # no code at all


@pytest.fixture(autouse=True)
def book(tmp_path, monkeypatch):
    directory = privatedir.records(tmp_path, monkeypatch, UNIT)
    yield directory
    for path in tmp_path.rglob("*.bin"):  # copies of a whole chip
        path.unlink()


def info(body=BODY, **change):
    return codecopy.Info(body_bytes=len(body), entry=FACTS["entry"], interface=slot.MANAGER_IF, load=slot.FEATURE,
                         hooks=FACTS["hooks"]).model_copy(update=change).model_dump_json()


@pytest.fixture(scope="module")
def images():
    """name -> the chip after that stage; "stock" before any. And the build reports."""
    stock = REAL_DUMP.read_bytes()
    out, reports = {"stock": stock}, {}
    for name, files in (("clamp", ["clamp_record_select"]), ("loader", ["clamp_record_select", "safe_loader"]),
                        ("fixes", ["fixes_with_loader"])):
        out[name], reports[name] = builder.build(stock, PatchSet.load_all([PATCHES / f"{f}.json" for f in files]))
    out["manager"] = module.install(out["fixes"], MANAGER.read_bytes())
    out["copy-a"] = codecopy.install(out["manager"], BODY, info(), "a", 1)
    out["copy-b"] = codecopy.install(out["copy-a"], BODY, info(), "b", 2)
    return out, reports


@pytest.fixture(scope="module")
def without_fixes(images):
    """The recommended order: the manager and the copies straight over the loader image."""
    chips = dict(images[0])
    chips["manager"] = module.install(chips["loader"], MANAGER.read_bytes())
    chips["copy-a"] = codecopy.install(chips["manager"], BODY, info(), "a", 1)
    chips["copy-b"] = codecopy.install(chips["copy-a"], BODY, info(), "b", 2)
    return chips


SHORT = [n for n in NAMES if n != "fixes"]


def previous(images, name):
    return images[0][["stock", *NAMES][NAMES.index(name)]]


@pytest.fixture
def route(tmp_path, images):
    directory = backup_dir(tmp_path)

    def make(name, answer=None, **change):
        report = None
        if name in images[1]:
            report = tmp_path / f"{name}.json"
            report.write_text(images[1][name].model_dump_json())
        fields = {"eeprom_backup": directory, "fwtool_report": report,
                  "ask": Typed(noprog.phrase(ladder.BY_NAME[name]) if answer is None else answer)}
        return noprog.Route(**(fields | change))

    return make


def engine(bridge, route):
    return flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None), flasher.Config(unit=UNIT, link_frames=3),
                           no_programmer=route)


def seen(book, images, upto, extra=()):
    """A ledger holding E0.. and the confirmations of every stage before `upto`, with their images."""
    earlier = STAGES[: NAMES.index(upto)]
    write_ledger(book, *BEFORE_FIRST, e0=images[0]["stock"])
    led = ledger.load(book)
    for stage in earlier:
        led.append(UNIT, {"experiment": stage.record, "outcome": "pass", "at": "2026-01-02T00:00:00Z",
                          "session_sha256": "2" * 64, "image_sha256": sha256(images[0][stage.name])})
    for experiment, outcome in extra:
        led.append(UNIT, {"experiment": experiment, "outcome": outcome, "at": "2026-01-03T00:00:00Z",
                          "session_sha256": "3" * 64})


def confirm(experiment, session):
    return record.run([experiment, "--unit", UNIT, "--session", str(session), "--outcome", "pass", "--append"])


def test_the_pinned_digests_are_those_of_the_files(images):
    chips = images[0]
    assert ladder.sha256(app_stream(chips["clamp"]).data) == ladder.CLAMP_APP
    assert ladder.sha256(app_stream(chips["fixes"]).data) == ladder.FIXES_APP
    assert ladder._prefix(chips["loader"]) == ladder._prefix(chips["fixes"]) == ladder.LOADER_PREFIX
    assert ladder._sector_is(chips["manager"], layout.MODULE_AREA, ladder.MANAGER_SECTOR)
    assert module.build_id(app_stream(chips["stock"]).data) == ladder.APP_ID
    assert layout.CODE_COPIES == slot.SLOTS
    written = builder.changed_sectors(chips["stock"], chips["copy-b"])
    assert set(written) <= ladder.all_sectors()
    assert {s for s in builder.changed_sectors(chips["stock"], chips["fixes"])} == set(ladder.FIXES_SECTORS) - {0x33000}


def test_each_change_is_exactly_one_stage(images):
    chips = images[0]
    order = ["stock", *NAMES]
    for i, before in enumerate(order):
        for j, after in enumerate(order):
            found = ladder.identify(chips[before], chips[after])
            if j == i + 1:
                assert found is ladder.BY_NAME[after], (before, after)
            elif found is not None:  # the only other one: writing copy B on top of nothing but the manager
                pytest.fail(f"{before} -> {after} counts as {found.name}")


def test_one_changed_byte_anywhere_is_no_stage(images):
    chips = images[0]
    for name, at in (("loader", 0x300000), ("loader", 0x30080 + 0x200), ("fixes", 0x1A2000), ("fixes", 0x30080 + 0x2100),
                     ("manager", layout.MODULE_AREA + 100), ("copy-a", slot.SLOTS[0] + 40), ("copy-a", 0x300000)):
        bad = bytearray(chips[name])
        bad[at] ^= 1
        assert ladder.identify(previous(images, name), bytes(bad)) is None, (name, hex(at))


def test_the_whole_ladder_with_records_from_its_own_sessions(tmp_path, book, images, route):
    chips = images[0]
    write_ledger(book, *BEFORE_FIRST, e0=chips["stock"])
    bridge = Real(chips["stock"])
    for number, stage in enumerate(STAGES):
        later = STAGES[number + 1] if number + 1 < len(STAGES) else None
        way = route(stage.name)
        engine(bridge, way).apply(chips[stage.name], previous(images, stage.name), tmp_path / stage.name,
                                  allow_boot_critical=True)
        assert bytes(bridge.memory) == chips[stage.name] and way.ask.asked == 1
        if later:  # written, but not yet recorded as seen working: the next stage stays locked
            # An optional stage's record is not asked for; its image is then not one seen working.
            wanted = "not an image the records hold" if stage.optional else f"no record of {stage.record}"
            with pytest.raises(flasher.Refused, match=steps.plain(wanted)):
                engine(bridge, route(later.name)).apply(chips[later.name], chips[stage.name], tmp_path / "early",
                                                        allow_boot_critical=True)
            assert confirm(later.record, tmp_path / stage.name) == 1  # nor recorded as another stage
        assert confirm(stage.record, tmp_path / stage.name) == 0
    assert not [r for r in ledger.load(book).records_for(UNIT) if r["experiment"] == "E10"]


def test_route_records_need_e20(tmp_path, book, images, route):
    chips = images[0]
    seen(book, images, "loader")
    bridge = Real(chips["clamp"])
    engine(bridge, route("loader")).apply(chips["loader"], chips["clamp"], tmp_path / "s", allow_boot_critical=True)
    led = ledger.load(book)
    led.append(UNIT, {"experiment": "E20", "outcome": "fail", "at": "2026-01-04T00:00:00Z", "session_sha256": "4" * 64})
    assert confirm("E12", tmp_path / "s") == 1


@pytest.mark.parametrize("name", NAMES[1:])
def test_every_refusal_of_a_later_stage(tmp_path, book, images, route, name):
    chips, stage = images[0], ladder.BY_NAME[name]
    base, target = previous(images, name), chips[name]
    last = STAGES[NAMES.index(name) - 1].record

    def refused(match, way, upto=name, extra=(), base=base, chip=None, **kw):
        seen(book, images, upto, extra)
        bridge = Real(chip or base)
        with pytest.raises(flasher.Refused, match=steps.plain(match)):
            engine(bridge, way).apply(target, base, tmp_path / "refused", allow_boot_critical=True, **kw)
        assert not bridge.erased and not bridge.programmed and not (tmp_path / "refused").exists()

    refused("no record of E10|no record", None)  # without the option nothing changes
    for missing in ("E20", *ladder.records_before(stage)):
        refused(f"no record of {missing}", route(name), extra=[(missing, "fail")])
    refused("seen working|no record", route(name), extra=[(last, "aborted")])
    other = STAGES[NAMES.index(name) - 1]
    refused("not the sentence", route(name, noprog.phrase(other)))
    refused("not the sentence", route(name, "yes"))
    refused("EEPROM|eeprom", route(name, eeprom_backup=None))
    if stage.built:
        refused("fwtool-report", route(name, fwtool_report=None))
        refused("another base or target", route(name, fwtool_report=route("clamp").fwtool_report
                                                or _report(tmp_path, images, "clamp")))
    drifted = bytearray(base)
    drifted[0x63000] ^= 1
    refused("differs from --base|seen working|fails the loader|no record", route(name), chip=bytes(drifted))
    write_ledger(book, "E0", e0=chips["stock"])
    with pytest.raises(flasher.Refused, match="records"):
        engine(Real(base), route(name)).apply(target, base, tmp_path / "bare", allow_boot_critical=True)


def _report(tmp_path, images, name):
    path = tmp_path / f"other-{name}.json"
    path.write_text(images[1][name].model_dump_json())
    return path


def test_a_stage_cannot_be_skipped(tmp_path, book, images, route):
    chips = images[0]
    seen(book, images, "copy-b")
    for base, target in (("clamp", "fixes"), ("loader", "manager"), ("fixes", "copy-a"), ("stock", "loader")):
        bridge = Real(chips[base])
        with pytest.raises(flasher.Refused):
            engine(bridge, route(target)).apply(chips[target], chips[base], tmp_path / "x", allow_boot_critical=True)
        assert untouched(bridge) or not (bridge.erased or bridge.programmed)


def test_the_ladder_without_the_fixes(tmp_path, book, images, without_fixes, route):
    """No fixes stage and no E13: each stage from the loader on over the one before it."""
    chips = without_fixes
    write_ledger(book, *BEFORE_FIRST, e0=chips["stock"])
    bridge, before = Real(chips["stock"]), "stock"
    for name in SHORT:
        assert ladder.identify(chips[before], chips[name]) is ladder.BY_NAME[name]
        engine(bridge, route(name)).apply(chips[name], chips[before], tmp_path / name, allow_boot_critical=True)
        assert bytes(bridge.memory) == chips[name]
        assert confirm(ladder.BY_NAME[name].record, tmp_path / name) == 0
        before = name
    assert not [r for r in ledger.load(book).records_for(UNIT) if r["experiment"] in ("E10", "E13")]


def test_the_manager_over_the_loader_needs_the_loader_seen_working(tmp_path, book, images, without_fixes, route):
    chips = without_fixes
    seen(book, images, "loader")  # E11 only
    bridge = Real(chips["loader"])
    with pytest.raises(flasher.Refused, match="no record of loader-works"):
        engine(bridge, route("manager")).apply(chips["manager"], chips["loader"], tmp_path / "s",
                                               allow_boot_critical=True)
    assert not bridge.erased and not bridge.programmed


@pytest.mark.parametrize("name", NAMES)
def test_a_cut_stage_is_finished_or_undone_with_the_flag_alone(tmp_path, book, images, route, name):
    chips = images[0]
    base, target = previous(images, name), chips[name]
    for finish, wanted in (("restore", base), ("resume", target)):
        seen(book, images, name)
        bridge = Real(base, Faults(power_loss_at=3))
        with pytest.raises(PowerLost):
            engine(bridge, route(name)).apply(target, base, tmp_path / finish, allow_boot_critical=True)
        bridge.reconnect()
        getattr(engine(bridge, noprog.Route()), finish)(tmp_path / finish)
        assert bytes(bridge.memory) == wanted


def test_the_copies_need_the_manager_on_the_programmer_route_too(images):
    chips = images[0]
    sectors = builder.changed_sectors(chips["manager"], chips["copy-a"])
    needs = gate.required(sectors, chips["manager"], chips["copy-a"])
    assert {"E10", "E11", "E12"} <= set(needs)
    assert gate.required(sectors, chips["copy-a"], chips["manager"]) == ("E0", "E1", "E2")


# -- over HDMI: from every stage back to stock -------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("cut", [False, True])
def test_recover_ddc_restores_stock_from_every_stage(tmp_path, capsys, images, route, name, cut):
    chips = images[0]
    good = tmp_path / "E0.bin"
    good.write_bytes(chips["stock"])
    chip, extra = bytearray(chips[name]), []
    if cut:  # power lost half way into the last sector of the stage, with fwtool's journal at hand
        last = builder.changed_sectors(previous(images, name), chips[name])[-1]
        chip[last : last + 2048] = b"\xff" * 2048
        journal = tmp_path / "journal.json"
        journal.write_text('{"backup_sha256": "%s", "target_sha256": "%s", "complete": false, "in_progress": %d, '
                           '"unsettled": [], "route": "no-programmer"}'
                           % (sha256(previous(images, name)), sha256(chips[name]), last))
        extra = ["--journal", str(journal)]
    device = held(bytes(chip))
    assert run(good, device, "--write", "--held", *extra) == 0, capsys.readouterr().out[-2000:]
    assert device.memory == chips["stock"] and device.resets == 1
    assert set(erases(device)) <= set(builder.changed_sectors(chips["stock"], bytes(chip))) | (
        {builder.changed_sectors(previous(images, name), chips[name])[-1]} if cut else set())


# -- the copy command and the dry run ----------------------------------------------------------------


def test_the_copy_command(tmp_path, images):
    chips = images[0]
    base, body, facts, out = (tmp_path / n for n in ("base.bin", "menu.body", "menu.json", "out.bin"))
    base.write_bytes(chips["manager"])
    body.write_bytes(BODY)
    facts.write_text(info())
    args = ["copy", "--base", str(base), "--body", str(body), "--info", str(facts), "--sequence", "1", "--out", str(out)]
    assert cli.main([*args, "--copy", "a"]) == 0 and out.read_bytes() == chips["copy-a"]
    without_hooks = json.dumps({k: v for k, v in json.loads(info()).items() if k != "hooks"})
    for bad in (info(body_bytes=1), info(interface=0), info(load=0), "{}", without_hooks):
        facts.write_text(bad)
        assert cli.main([*args[:-1], str(tmp_path / "refused.bin"), "--copy", "a"]) == 1
    assert not (tmp_path / "refused.bin").exists()
    for body_bytes in (b"", bytes(layout.CODE_COPY_BYTES)):
        with pytest.raises(codecopy.CopyError):
            codecopy.install(chips["manager"], body_bytes, info(body_bytes or b"x"), "a", 1)


# -- only linted code is packed, only reviewed code is a stage ---------------------------------------


def test_the_pinned_body_is_the_built_menu(images):
    """The fixture built both copies from it, so the slot lint passed on exactly these bytes."""
    assert ladder.body_digest(BODY, FACTS["entry"]) in ladder.LINTED_BODIES
    block = images[0]["copy-b"][slot.SLOTS[1] : slot.SLOTS[1] + layout.CODE_COPY_BYTES]
    assert ladder.copy_digest(block) == ladder.body_digest(BODY, FACTS["entry"])


@pytest.mark.parametrize("change,why", [
    ({"body": JUNK, "hooks": []}, "slot lint does not pass"),  # not code
    ({"hooks": FACTS["hooks"][:-1]}, "declared"),  # a hook the body writes is not listed
    ({"entry": FACTS["entry"] + 2}, "slot lint"),  # the manager would call into the middle of an instruction
])
def test_copy_refuses_what_the_slot_lint_does_not_pass(images, change, why):
    body = change.get("body", BODY)
    facts = info(body, **{k: v for k, v in change.items() if k != "body"})
    with pytest.raises(codecopy.CopyError, match=why):
        codecopy.install(images[0]["manager"], body, facts, "a", 1)


def test_copy_refuses_the_backlight_build(images):
    if not (MENU / "menu_bl.bin").exists():
        pytest.skip("needs build_custom.py --backlight")
    with pytest.raises(codecopy.CopyError, match="drive"):
        codecopy.install(images[0]["manager"], (MENU / "menu_bl.bin").read_bytes(),
                         (MENU / "menu_bl.json").read_text(), "a", 1)


def test_copy_refuses_when_the_lint_cannot_run(images, tmp_path, monkeypatch):
    from firmware.loader import lint_module

    monkeypatch.setattr(lint_module, "build_tool", lambda: None)
    monkeypatch.setattr(lint_module.binlint, "TOOL", tmp_path / "no-binlint")
    with pytest.raises(codecopy.CopyError, match="could not be run"):
        codecopy.install(images[0]["manager"], BODY, info(), "a", 1)
    monkeypatch.undo()
    monkeypatch.setattr(lint_module.binlint, "STOCK", tmp_path / "no-application.bin")
    with pytest.raises(codecopy.CopyError, match="slot lint"):
        codecopy.install(images[0]["manager"], BODY, info(), "a", 1)
    monkeypatch.undo()
    monkeypatch.setattr(lint_module, "DECLARATIONS", tmp_path / "no-declarations.json")
    with pytest.raises(codecopy.CopyError, match="could not be run"):
        codecopy.install(images[0]["manager"], BODY, info(), "a", 1)


def unlinted(chips, body, entry):
    """A copy the manager would load, put into the image without `fwtool copy`."""
    at = slot.SLOTS[0]
    packed = slot.pack(body, ladder.APP_ID, at, 1, entry=entry, interface=slot.MANAGER_IF)
    out = bytearray(chips["manager"])
    out[at : at + len(packed)] = packed
    assert ladder.copy_problem(bytes(out[at : at + layout.CODE_COPY_BYTES]), at) is None
    return bytes(out)


def test_a_copy_that_is_not_pinned_is_no_stage(tmp_path, book, images, route, monkeypatch):
    chips = images[0]
    changed = bytearray(BODY)
    changed[-1] ^= 1
    for body, entry in ((JUNK, 4), (bytes(changed), FACTS["entry"]), (BODY, FACTS["entry"] + 2)):
        target = unlinted(chips, body, entry)
        assert ladder.identify(chips["manager"], target) is None
        seen(book, images, "copy-a")
        bridge = Real(chips["manager"])
        with pytest.raises(flasher.Refused):
            engine(bridge, route("copy-a")).apply(target, chips["manager"], tmp_path / "x", allow_boot_critical=True)
        assert not bridge.erased and not bridge.programmed
    assert ladder.identify(chips["manager"], unlinted(chips, BODY, FACTS["entry"])) is ladder.BY_NAME["copy-a"]
    monkeypatch.setattr(ladder, "LINTED_BODIES", frozenset())  # the menu itself, once it is no longer listed
    assert ladder.identify(chips["manager"], chips["copy-a"]) is None
    assert ladder.identify(chips["copy-a"], chips["copy-b"]) is None


def test_the_module_command_takes_the_manager_over_the_fixes(tmp_path, images):
    base, out = tmp_path / "base.bin", tmp_path / "out.bin"
    base.write_bytes(images[0]["fixes"])
    assert cli.main(["module", "--base", str(base), "--module", str(MANAGER), "--out", str(out)]) == 0
    assert out.read_bytes() == images[0]["manager"]


def test_the_dry_run_of_a_later_stage(tmp_path, images, route, capsys):
    chips = images[0]
    base, target = tmp_path / "base.bin", tmp_path / "target.bin"
    base.write_bytes(chips["clamp"])
    target.write_bytes(chips["loader"])
    way = route("loader")
    extra = ["--no-programmer", "--eeprom-backup", str(way.eeprom_backup), "--boot-critical"]
    args = ["flash", "--base", str(base), "--target", str(target), *extra]
    assert cli.main([*args, "--fwtool-report", str(way.fwtool_report)]) == 0
    assert "stage 2, the fail-safe loader" in capsys.readouterr().out
    assert cli.main(args) == 1


# -- preflight accepts a code copy, alone in its block -----------------------------------------------


def test_preflight_accepts_a_copy_only_inside_its_block(images):
    from mstarfw.image import flashplan

    view = flashplan.policy_view("dell-up2718q")
    chips = images[0]
    plan = flashplan.usb_plan(chips["manager"], chips["copy-a"], view)
    assert plan["verdict"] == flashplan.V_PARTITION and plan["code_copy"]
    both = flashplan.usb_plan(chips["manager"], chips["copy-b"], view)
    assert both["verdict"] == flashplan.V_PROGRAMMER and not both["code_copy"]
    for at in (slot.SLOTS[0] - 0x1000, slot.SLOTS[1] + 0x10000):
        other = bytearray(chips["manager"])
        other[at] ^= 1
        assert flashplan.usb_plan(chips["manager"], bytes(other), view)["verdict"] == flashplan.V_PROGRAMMER
