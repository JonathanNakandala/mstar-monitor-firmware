"""The no-programmer route (fwtool/noprog.py): what it waives, what it asks for, every refusal, and
that a way back is never closed. Fake chips only; the clamp is the synthetic one of
test_fwtool_stages."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import privatedir
from fwtool.eeprom import regions
from fwtool.eeprom.manifest import Entry, Manifest
from fwtool import steps
from fwtool import builder, cli, emergency, flasher, gate, ladder, layout, ledger, noprog, record, stages
from fwtool.fake import FakeBridge, Faults, PowerLost
from fwtool.firmware import sha256
from fwtool.isp import IspFlash
from fwtool.journal import Journal
from fwtool.manifest import BuildReport, Component
from test_fwtool import BASE, PREFIX, RESOURCE
from test_fwtool_ledger_gate import JEDEC, UNIT, Real, untouched
from test_fwtool_stages import (CLAMP, CLAMP_AND_OTHER, CLAMP_SECTORS, HALF_CLAMP, LOADER, OTHER,
                                _module_image, synthetic_stages)  # noqa: F401  (autouse fixture)
from test_recover_ddc import BASE as WHOLE
from test_recover_ddc import erases, held, run

ROUTE_RECORDS = ("E0", "E1", "E2", "E20")
PHRASE = noprog.phrase(ladder.BY_NAME["clamp"])
FIRST = min(CLAMP_SECTORS)


@pytest.fixture(autouse=True)
def book(tmp_path, monkeypatch):
    directory = privatedir.records(tmp_path, monkeypatch, UNIT)
    return directory


def write_ledger(directory, *experiments, e0=BASE, extra=()):
    privatedir.make(directory)
    records = []
    for e, outcome in [(e, "pass") for e in experiments] + list(extra):
        records.append({"experiment": e, "outcome": outcome, "at": "2026-01-01T00:00:00Z",
                        "session_sha256": "1" * 64})
        if e == "E0":
            records[-1]["image_sha256"] = sha256(e0)
    unit = {"label": UNIT, "family": "dell-up2718q", "jedec": JEDEC, "size": layout.FLASH_SIZE,
            "records": records}
    (directory / ledger.FILE_NAME).write_text(json.dumps({"schema": ledger.SCHEMA, "units": [unit]}))


def backup_dir(tmp_path, name="eeprom") -> Path:
    directory = tmp_path / name
    directory.mkdir()
    manifest = Manifest(complete=True)
    for region in regions.REGIONS:
        data = bytes(region.length)
        (directory / f"{region.name}.bin").write_bytes(data)
        manifest.ranges[region.name] = Entry(offset=region.start, length=region.length, verified=True,
                                             sha256=sha256(data))
    (directory / "manifest.json").write_text(manifest.model_dump_json())
    return directory


def report_file(tmp_path, target=CLAMP, base=BASE, compressor="flashfit", name="report.json") -> Path:
    sectors = builder.changed_sectors(base, target)
    report = BuildReport(name="clamp", base_sha256=sha256(base), image_sha256=sha256(target),
                         components=(Component(name="app", stock_stream=1, new_stream=1,
                                               compressor=compressor),),
                         changed_sectors=sectors, boot_critical_sectors=builder.boot_critical(base, sectors))
    path = tmp_path / name
    path.write_text(report.model_dump_json())
    return path


class Typed:
    def __init__(self, answer=PHRASE):
        self.answer, self.asked = answer, 0

    def __call__(self, prompt):
        self.asked += 1
        assert "permanently dead" in prompt
        return self.answer


@pytest.fixture
def route(tmp_path):
    return noprog.Route(backup_dir(tmp_path), report_file(tmp_path), Typed())


def engine(bridge, route, **config):
    config = {"link_frames": 3, "unit": UNIT, **config}
    return flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None), flasher.Config(**config),
                           no_programmer=route)


def records(book, experiment):
    led = ledger.load(book)
    return [r for r in led.records_for(UNIT) if r["experiment"] == experiment]


def apply(bridge, route, tmp_path, target=CLAMP, base=BASE, name="s", **config):
    engine(bridge, route, **config).apply(target, base, tmp_path / name, allow_boot_critical=True)


def refused(tmp_path, book, route, match, target=CLAMP, base=BASE, chip=BASE, held_records=ROUTE_RECORDS,
            read=False, **kw):
    write_ledger(book, *held_records)
    bridge = Real(chip)
    before = records(book, "E21")
    config = {k: kw.pop(k) for k in list(kw) if k in flasher.Config.model_fields}
    with pytest.raises(flasher.Refused, match=steps.plain(match)):
        engine(bridge, route, **config).apply(target, base, tmp_path / "refused",
                                              allow_boot_critical=True, **kw)
    assert not bridge.erased and not bridge.programmed and not (tmp_path / "refused").exists()
    assert read or untouched(bridge)
    assert records(book, "E21") == before


# -- the route writes the clamp, and leaves a trail -------------------------------------------------


def test_the_clamp_is_written_without_e10(tmp_path, book, route):
    write_ledger(book, *ROUTE_RECORDS)
    bridge = Real(BASE)
    apply(bridge, route, tmp_path)
    assert bytes(bridge.memory) == CLAMP and route.ask.asked == 1
    assert [r["outcome"] for r in records(book, "E21")] == ["aborted", "pass"]
    assert records(book, "E21")[-1]["image_sha256"] == sha256(CLAMP)
    assert Journal.load(tmp_path / "s").route == "no-programmer"
    assert not records(book, "E10")


def test_without_the_option_nothing_changes(tmp_path, book):
    refused(tmp_path, book, None, "no record of E10", held_records=ROUTE_RECORDS)


def test_the_trail_never_satisfies_e10(tmp_path, book, route):
    held_records = (*ROUTE_RECORDS, "E21", "E3", "E5", "E11", "E12")
    write_ledger(book, *held_records)
    assert not gate.passed(ledger.load(book).records_for(UNIT), gate.RECOVERY)
    for after in (CLAMP, OTHER, RESOURCE):
        with pytest.raises(flasher.Refused, match="no record of programmer-proven"):
            engine(Real(BASE), None).apply(after, BASE, tmp_path / "x", allow_boot_critical=True)
    assert {"E20", "E21"}.isdisjoint(gate.ORDER)


# -- refusals of a new write, before anything is sent ------------------------------------------------


@pytest.mark.parametrize("target", [OTHER, CLAMP_AND_OTHER, HALF_CLAMP, LOADER, RESOURCE, _module_image()])
@pytest.mark.parametrize("extra", [(), ("E10", "E11", "E12")])
def test_anything_but_the_clamp_is_refused(tmp_path, book, route, target, extra):
    refused(tmp_path, book, route, "no record of E10|writes only the stages", target=target,
            held_records=(*ROUTE_RECORDS, *extra))
    assert route.ask.asked == 0


def test_one_extra_sector_is_refused(tmp_path, book, route):
    extra = bytearray(CLAMP)
    extra[0x300000] ^= 1  # free flash: nothing checks it, only the route's sector list refuses it
    refused(tmp_path, book, route, "no record of E10", target=bytes(extra))
    assert not stages.is_clamp_change(BASE, bytes(extra), builder.changed_sectors(BASE, bytes(extra)))
    assert noprog.judge([*sorted(CLAMP_SECTORS), 0x300000], BASE, CLAMP, None) is None
    assert noprog.judge([0x1A2000], BASE, BASE, sha256(BASE)) is None  # not even back to stock


def test_wrong_bytes_in_a_clamp_sector_are_refused(tmp_path, book, route):
    wrong = bytearray(CLAMP)
    wrong[PREFIX + 0x200] ^= 1
    refused(tmp_path, book, route, "fails the loader|no record of E10", target=bytes(wrong))


@pytest.mark.parametrize("answer", ["", "yes", PHRASE.lower(), PHRASE + "!", "I accept"])
def test_the_wrong_sentence_is_refused(tmp_path, book, route, answer):
    refused(tmp_path, book, noprog.Route(route.eeprom_backup, route.fwtool_report, Typed(answer)),
            "not the sentence")


def test_no_terminal_no_write(tmp_path, book, route, monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False, raising=False)
    refused(tmp_path, book, noprog.Route(route.eeprom_backup, route.fwtool_report), "terminal")


@pytest.mark.parametrize(("held_records", "missing"), [
    (("E1", "E2", "E20"), "E0"), (("E0", "E2", "E20"), "E1"), (("E0", "E1", "E20"), "E2"),
    (("E0", "E1", "E2"), "E20"), (("E0", "E1", "E2", "E21"), "E20"),
])
def test_missing_records_are_refused(tmp_path, book, route, held_records, missing):
    refused(tmp_path, book, route, f"no record of {missing}|records", held_records=held_records)


def test_a_later_failed_startup_catch_revokes(tmp_path, book, route):
    write_ledger(book, *ROUTE_RECORDS, extra=[("E20", "fail")])
    with pytest.raises(flasher.Refused, match="hdmi-answers"):
        apply(Real(BASE), route, tmp_path)


def test_eeprom_backup_must_be_complete(tmp_path, book, route):
    def variant(name, change):
        directory = backup_dir(tmp_path, name)
        change(directory)
        return noprog.Route(directory, route.fwtool_report, route.ask)

    def manifest(edit):
        def change(directory):
            path = directory / "manifest.json"
            doc = json.loads(path.read_text())
            edit(doc)
            path.write_text(json.dumps(doc))
        return change

    first = regions.REGIONS[0].name
    for bad in (noprog.Route(None, route.fwtool_report, route.ask),
                noprog.Route(tmp_path / "nowhere", route.fwtool_report, route.ask),
                variant("incomplete", manifest(lambda d: d.update(complete=False))),
                variant("missing", manifest(lambda d: d["ranges"].pop(first))),
                variant("unverified", manifest(lambda d: d["ranges"][first].update(verified=False))),
                variant("changed", lambda d: (d / f"{first}.bin").write_bytes(b"x")),
                variant("gone", lambda d: (d / f"{first}.bin").rename(d / "elsewhere"))):
        refused(tmp_path, book, bad, "EEPROM backup|eeprom-backup")


def test_the_build_report_must_show_flashfit_and_these_images(tmp_path, book, route):
    for n, path in enumerate((None, tmp_path / "nowhere",
                              report_file(tmp_path, compressor="zlib level=9", name="z.json"),
                              report_file(tmp_path, target=OTHER, name="o.json"),
                              report_file(tmp_path, base=OTHER, name="b.json"))):
        refused(tmp_path, book, noprog.Route(route.eeprom_backup, path, route.ask),
                "build report|fwtool-report")


def test_the_base_must_be_the_e0_read_and_the_chip_must_hold_it(tmp_path, book, route):
    write_ledger(book, *ROUTE_RECORDS, e0=OTHER)
    bridge = Real(BASE)
    with pytest.raises(flasher.Refused, match="latest two reads"):
        apply(bridge, route, tmp_path)
    assert untouched(bridge)
    other_chip = bytearray(BASE)
    other_chip[min(CLAMP_SECTORS) + 0x800] ^= 1
    refused(tmp_path, book, route, "differs from --base", chip=bytes(other_chip), read=True)


def test_the_guard_and_the_checks_cannot_be_turned_off(tmp_path, book, route):
    refused(tmp_path, book, route, "guard cannot", guard=False)
    refused(tmp_path, book, route, "the link check", link_frames=0)
    refused(tmp_path, book, route, "fast-pages", fast_pages=True)
    refused(tmp_path, book, route, "locked-span", locked_span=True)
    refused(tmp_path, book, route, "no second slot", commit_sectors=(0x2D0000,))
    write_ledger(book, *ROUTE_RECORDS)
    bridge = Real(BASE)
    halting = flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None, halt_cores=False),
                              flasher.Config(unit=UNIT, link_frames=3), no_programmer=route)
    with pytest.raises(flasher.Refused, match="halting the cores"):
        halting.apply(CLAMP, BASE, tmp_path / "h", allow_boot_critical=True)
    assert untouched(bridge)


def test_equal_images_do_not_smuggle_the_clamp_on(tmp_path, book, route):
    """base == target == the clamp over a stock chip writes the clamp: not without its checks."""
    refused(tmp_path, book, route, "neither a ladder stage|no record of E10", target=CLAMP, base=CLAMP,
            read=True)
    assert route.ask.asked == 0


# -- the way back is never closed --------------------------------------------------------------------


def cut_clamp(tmp_path, book, route, operation=2):
    write_ledger(book, *ROUTE_RECORDS)
    bridge = Real(BASE, Faults(power_loss_at=operation))
    with pytest.raises(PowerLost):
        apply(bridge, route, tmp_path)
    bridge.reconnect()
    assert bytes(bridge.memory) not in (BASE, CLAMP)
    return bridge


BARE = noprog.Route()  # the flag alone: no backup directory, no report, nobody to type


@pytest.mark.parametrize("operation", [1, 2, 18, 40])
@pytest.mark.parametrize("finish", ["restore", "resume"])
def test_a_cut_clamp_write_is_finished_or_undone_with_the_flag_alone(tmp_path, book, route, operation, finish):
    bridge = cut_clamp(tmp_path, book, route, operation)
    getattr(engine(bridge, BARE), finish)(tmp_path / "s")
    assert bytes(bridge.memory) == (BASE if finish == "restore" else CLAMP)
    assert records(book, "E21")[-1]["outcome"] == ("recovered" if finish == "restore" else "pass")


def test_a_stray_loader_sector_after_a_failed_write_is_put_back(tmp_path, book, route):
    bridge = cut_clamp(tmp_path, book, route)
    bridge.memory[0x30000] ^= 0x55
    engine(bridge, BARE).restore(tmp_path / "s")
    assert bytes(bridge.memory) == BASE


def test_forgetting_the_flag_on_restore_says_so(tmp_path, book, route):
    bridge = cut_clamp(tmp_path, book, route)
    operations = bridge.operations
    with pytest.raises(flasher.Refused, match="programmer-proven.*--no-programmer"):
        engine(bridge, None).restore(tmp_path / "s")
    assert bridge.operations == operations


def test_a_ledger_that_cannot_be_written_does_not_stop_a_restore(tmp_path, book, route, monkeypatch):
    bridge = cut_clamp(tmp_path, book, route)

    def full(*_a, **_k):
        raise OSError("no space")

    monkeypatch.setattr(ledger.Ledger, "append", full)
    engine(bridge, BARE).restore(tmp_path / "s")
    assert bytes(bridge.memory) == BASE
    with pytest.raises(flasher.Refused, match="cannot take"):
        apply(Real(BASE), route, tmp_path, name="new")


def test_a_finished_clamp_is_taken_back_and_written_again_only_with_everything(tmp_path, book, route):
    write_ledger(book, *ROUTE_RECORDS)
    bridge = Real(BASE)
    apply(bridge, route, tmp_path)
    engine(bridge, BARE).restore(tmp_path / "s")
    assert bytes(bridge.memory) == BASE
    apply(bridge, route, tmp_path, name="again")
    bridge.memory[:] = BASE  # the chip is stock again behind the finished session's back
    with pytest.raises(flasher.Refused, match="fwtool-report"):
        engine(bridge, BARE).resume(tmp_path / "again")
    assert bytes(bridge.memory) == BASE
    engine(bridge, route).resume(tmp_path / "again")
    assert bytes(bridge.memory) == CLAMP and route.ask.asked == 3


def test_the_repair_to_the_e0_read_needs_only_the_flag(tmp_path, book, route):
    write_ledger(book, *ROUTE_RECORDS)
    half = bytearray(BASE)
    half[FIRST : FIRST + layout.SECTOR] = b"\xff" * layout.SECTOR
    bridge = Real(bytes(half))
    apply(bridge, BARE, tmp_path, target=BASE, base=BASE)
    assert bytes(bridge.memory) == BASE


def test_repair_of_other_damage_still_needs_e10(tmp_path, book, route):
    write_ledger(book, *ROUTE_RECORDS)
    bad = bytearray(BASE)
    bad[0x1A2000] ^= 0xFF
    bridge = Real(bytes(bad))
    with pytest.raises(flasher.Refused, match="no record of programmer-proven"):
        apply(bridge, BARE, tmp_path, target=BASE, base=BASE)
    assert not bridge.erased


def test_a_restore_that_would_add_the_clamp_needs_e10(tmp_path, book, route):
    write_ledger(book, *ROUTE_RECORDS, "E10", e0=OTHER)
    bridge = Real(CLAMP)
    engine(bridge, None).apply(BASE, CLAMP, tmp_path / "s", allow_boot_critical=True)
    write_ledger(book, *ROUTE_RECORDS, e0=OTHER)
    with pytest.raises(flasher.Refused, match="no record of programmer-proven"):
        engine(bridge, BARE).restore(tmp_path / "s")


# -- simulated and real, the command line, the E20 record --------------------------------------------


def test_a_simulated_chip_asks_for_the_files_and_the_sentence_but_no_ledger(tmp_path, book, route):
    bridge = FakeBridge(BASE)
    apply(bridge, route, tmp_path)
    assert bytes(bridge.memory) == CLAMP and route.ask.asked == 1
    assert not (book / ledger.FILE_NAME).exists()
    with pytest.raises(flasher.Refused, match="writes only the stages"):
        apply(FakeBridge(BASE), route, tmp_path, target=OTHER, name="o")


def test_a_simulated_session_is_not_a_pass_for_the_real_chip(tmp_path, book, route):
    bridge = FakeBridge(BASE, Faults(power_loss_at=2))
    with pytest.raises(PowerLost):
        apply(bridge, route, tmp_path)
    write_ledger(book, *ROUTE_RECORDS)
    with pytest.raises(flasher.Refused, match="belongs to unit|fwtool-report"):
        engine(Real(bytes(bridge.memory)), BARE).resume(tmp_path / "s")


@pytest.mark.parametrize("argv", [
    ["identity-rewrite", "--no-programmer", "--base", "x"],
    ["flash", "--base", "x", "--target", "x", "--eeprom-backup", "d"],
])
def test_the_options_belong_to_the_route(argv):
    with pytest.raises(SystemExit):
        cli.main(argv)


def test_the_dry_run(tmp_path, route, capsys):
    base, target, other = (tmp_path / n for n in ("base.bin", "clamp.bin", "other.bin"))
    base.write_bytes(BASE)
    target.write_bytes(CLAMP)
    other.write_bytes(OTHER)
    extra = ["--no-programmer", "--eeprom-backup", str(route.eeprom_backup), "--fwtool-report",
             str(route.fwtool_report), "--boot-critical"]
    assert cli.main(["flash", "--base", str(base), "--target", str(target), *extra]) == 0
    assert "permanently dead" in capsys.readouterr().out
    assert cli.main(["flash", "--base", str(base), "--target", str(other), *extra]) == 1
    assert cli.main(["flash", "--base", str(base), "--target", str(target), "--no-programmer",
                     "--boot-critical"]) == 1


CATCH = """+    0.00s  asking now. Press Return as you plug in mains
+    0.01s  no answer (No such device or address)
+   12.60s  c2 20 18
+   12.60s  answered. Holding 30 s: watch whether the logo or a picture appears
+   42.70s  again after the hold: c2 20 18
+   42.75s  reset sent and acknowledged
"""


def rec(tmp_path, text, *argv):
    log = tmp_path / "catch.log"
    log.write_text(text)
    return record.run(["E20", "--unit", UNIT, "--log", str(log), "--append", *argv])


def test_record_e20(tmp_path, book):
    write_ledger(book, "E0")
    lines = CATCH.splitlines()
    for bad in (CATCH.replace(lines[1] + "\n", ""), CATCH.replace("again after the hold: c2 20 18", "x"),
                CATCH.replace("reset sent and", "reset not"), CATCH.replace("c2 20 18", "ff ff ff"), ""):
        assert rec(tmp_path, bad, "--outcome", "pass") == 1
    assert not records(book, "E20")
    assert rec(tmp_path, CATCH, "--outcome", "pass") == 0
    assert records(book, "E20")[-1]["outcome"] == "pass"
    assert rec(tmp_path, CATCH, "--outcome", "fail") == 0
    assert records(book, "E20")[-1]["outcome"] == "fail"
    with pytest.raises(SystemExit):
        record.run(["E21", "--unit", UNIT, "--outcome", "pass"])


# -- NO_PROGRAMMER step 3: recover_ddc.py puts back a scratch sector that differs ---------------------


@pytest.mark.parametrize("hint", [False, True])
def test_recover_ddc_restores_the_scratch_sector(tmp_path, capsys, hint):
    good = tmp_path / "good.bin"
    good.write_bytes(WHOLE)
    scratch = bytearray(WHOLE)
    scratch[gate.SCRATCH_SECTOR : gate.SCRATCH_SECTOR + layout.SECTOR] = bytes(range(256)) * 16
    extra = ()
    if hint:
        (tmp_path / "target.bin").write_bytes(bytes(scratch))
        extra = ("--chip-read", str(tmp_path / "target.bin"))
    device = held(bytes(scratch))
    assert run(good, device, "--write", "--held", *extra) == 0
    assert device.memory == WHOLE and erases(device) == [gate.SCRATCH_SECTOR] and device.resets == 1


def test_the_emergency_steps_name_the_option(monkeypatch):
    said = []
    monkeypatch.setattr(emergency.log, "error", lambda _event, **kw: said.append(kw["step"]))
    emergency.instructions("no-programmer")
    assert any("fwtool resume" in step and "--no-programmer --write" in step for step in said)
