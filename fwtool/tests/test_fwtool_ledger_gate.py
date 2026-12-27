"""The default ledger gate of every real write, and `fwtool record`. Fake chips only.

`Real` is the fake chip behind a transport that does not say it is simulated, which is how a real
monitor looks to the engine. The ledger is always a temporary directory."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import privatedir
from fwtool import steps
from fwtool import private
from fwtool import cli, disarm, flasher, gate, layout, ledger, module, record
from fwtool.fake import FakeBridge, Faults, PowerLost
from fwtool.isp import IspFlash
from fwtool.journal import Journal
from fwtool.hdmi.ddc_isp import DdcFlash
from test_flash_from_build import preflight, save
from test_fwtool import BASE, RESOURCE, patched

UNIT, JEDEC = "desk-monitor", layout.JEDEC_ID.hex()
SCRATCH = bytearray(BASE)
SCRATCH[gate.SCRATCH_SECTOR : gate.SCRATCH_SECTOR + layout.SECTOR] = bytes(range(256)) * 16
SCRATCH = bytes(SCRATCH)


class Real(FakeBridge):
    simulated = False


@pytest.fixture(autouse=True)
def book(tmp_path, monkeypatch):
    directory = privatedir.records(tmp_path, monkeypatch, UNIT)
    return directory


def write_ledger(directory, *experiments, label=UNIT, family="dell-up2718q", jedec=JEDEC, extra=()):
    privatedir.make(directory)
    records = [{"experiment": e, "outcome": o, "at": "2026-01-01T00:00:00Z", "session_sha256": "1" * 64}
               for e, o in [(e, "pass") for e in experiments] + list(extra)]
    doc = {"schema": ledger.SCHEMA, "units": [{"label": label, "family": family, "jedec": jedec,
                                               "size": layout.FLASH_SIZE, "records": records}]}
    (directory / ledger.FILE_NAME).write_text(json.dumps(doc))


def engine(bridge, unit=UNIT):
    return flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None), flasher.Config(link_frames=0, unit=unit))


def untouched(bridge) -> bool:
    return bridge.writes == 0 and not bridge.erased and not bridge.programmed


def refused(tmp_path, match, target=RESOURCE, unit=UNIT):
    bridge = Real(BASE)
    with pytest.raises(flasher.Refused, match=steps.plain(match)):
        engine(bridge, unit).apply(target, BASE, tmp_path / "refused", allow_boot_critical=True)
    assert untouched(bridge) and not (tmp_path / "refused").exists()


# -- what is needed ------------------------------------------------------------------------------


def test_the_requirements_grow_with_what_a_write_touches():
    def needs(sectors, **kw):
        return gate.required(sectors, BASE, BASE, **kw)

    assert needs([]) == ("E0",)
    assert needs([gate.SCRATCH_SECTOR]) == ("E0", "E1")
    assert needs([0x300000]) == ("E0", "E1", "E2")
    assert needs([0x1A2000]) == ("E0", "E1", "E2", "E10")
    assert needs([0x33000]) == ("E0", "E1", "E2", "E10", "E11")
    for sensitive in ([gate.DESCRIPTOR_SECTOR], [0x2C2000]):
        assert set(gate.ALL_WRITES) <= set(needs(sensitive)), sensitive
    assert needs([0x1A2000], commit=True) == gate.ALL_WRITES


# -- refusals, all before the first chip command ---------------------------------------------------


def test_no_unit_no_ledger_and_an_unknown_unit_refuse(tmp_path, book):
    refused(tmp_path, "--unit", unit=None)
    refused(tmp_path, "nothing is recorded for unit 'desk-monitor'")
    write_ledger(book, "E0", "E1", "E2", label="other")
    refused(tmp_path, "nothing is recorded for unit 'desk-monitor'")


@pytest.mark.parametrize("content", [b"{not json", b"[]", b'{"schema": "mstarfw.ledger/2", "units": []}', b"\xff\xfe"])
def test_a_damaged_ledger_refuses(tmp_path, book, content):
    privatedir.make(book)
    (book / ledger.FILE_NAME).write_bytes(content)
    refused(tmp_path, "record file is refused")


def test_an_unreadable_ledger_refuses(tmp_path, book):
    (book / ledger.FILE_NAME).mkdir(parents=True)  # a directory where the file should be
    refused(tmp_path, "records:")


def test_the_default_path_under_pytest_refuses(tmp_path, monkeypatch):
    monkeypatch.delenv(private.ENV)
    refused(tmp_path, "records:")


@pytest.mark.parametrize("change", [{"family": "ktc-h27e6"}, {"jedec": "c22016"}])
def test_a_unit_recorded_as_something_else_refuses(tmp_path, book, change):
    write_ledger(book, "E0", "E1", "E2", **change)
    refused(tmp_path, "is recorded as")


@pytest.mark.parametrize(("held", "target", "missing"), [
    ((), BASE, "E0"),
    (("E0",), SCRATCH, "E1"),
    (("E0", "E1"), RESOURCE, "E2, E10"),
    (("E0", "E1", "E2", "E10"), patched("app"), "E11"),
])
def test_each_class_of_write_needs_its_records(tmp_path, book, held, target, missing):
    write_ledger(book, *held)
    refused(tmp_path, f"no record of {missing}", target=target)


def test_a_later_failure_revokes_a_pass(tmp_path, book):
    write_ledger(book, "E0", "E1", "E2", extra=[("E2", "recovered")])
    refused(tmp_path, "no record of E2")


def test_the_plan_computed_from_the_chip_is_judged_too(tmp_path, book):
    """The images ask for nothing, but the chip differs from them: the plan is a real write."""
    write_ledger(book, "E0")
    bridge = Real(RESOURCE)
    with pytest.raises(flasher.Refused, match="no record of rehearsal, test-sector, programmer-proven"):
        engine(bridge).apply(BASE, BASE, tmp_path / "s")
    assert not bridge.erased and not bridge.programmed and not (tmp_path / "s").exists()


def test_with_the_records_a_write_goes_through_and_the_ledger_is_not_touched(tmp_path, book):
    write_ledger(book, "E0", "E1", "E2", "E10")
    before = (book / ledger.FILE_NAME).read_bytes()
    bridge = Real(BASE)
    assert engine(bridge).apply(RESOURCE, BASE, tmp_path / "s") > 0
    assert bytes(bridge.memory) == RESOURCE and (book / ledger.FILE_NAME).read_bytes() == before
    journal = Journal.load(tmp_path / "s")
    assert (journal.unit, journal.simulated, journal.family) == (UNIT, False, "dell-up2718q")


def test_a_simulated_chip_needs_no_ledger(tmp_path):
    assert engine(FakeBridge(BASE), None).apply(RESOURCE, BASE, tmp_path / "s") > 0
    assert Journal.load(tmp_path / "s").simulated is True


# -- resume and restore -----------------------------------------------------------------------------


def interrupted(tmp_path, book):
    write_ledger(book, "E0", "E1", "E2", "E10")
    bridge = Real(BASE, Faults(power_loss_at=2))
    with pytest.raises(PowerLost):
        engine(bridge).apply(RESOURCE, BASE, tmp_path / "s")
    bridge.reconnect()
    return bridge


@pytest.mark.parametrize("finish", ["resume", "restore"])
def test_resume_and_restore_are_gated(tmp_path, book, finish):
    bridge = interrupted(tmp_path, book)
    operations = bridge.operations
    for unit, match in ((None, "belongs to unit"), ("other", "belongs to unit")):
        with pytest.raises(flasher.Refused, match=steps.plain(match)):
            getattr(engine(bridge, unit), finish)(tmp_path / "s")
    (book / ledger.FILE_NAME).write_text("{")
    with pytest.raises(flasher.Refused, match="record file is refused"):
        getattr(engine(bridge), finish)(tmp_path / "s")
    (book / ledger.FILE_NAME).unlink()
    with pytest.raises(flasher.Refused, match="nothing is recorded"):
        getattr(engine(bridge), finish)(tmp_path / "s")
    assert bridge.operations == operations
    write_ledger(book, "E0", "E1", "E2", "E10")
    getattr(engine(bridge), finish)(tmp_path / "s")
    assert bytes(bridge.memory) == (RESOURCE if finish == "resume" else BASE)


def test_repairing_a_stray_sector_of_an_interrupted_write_asks_for_nothing_more(tmp_path, book):
    bridge = interrupted(tmp_path, book)
    bridge.memory[0x33000] ^= 0x55  # a boot-checked sector, which would ask for E11 as a new write
    engine(bridge).restore(tmp_path / "s")
    assert bytes(bridge.memory) == BASE


def test_restoring_a_finished_session_over_later_changes_is_a_new_write(tmp_path, book):
    write_ledger(book, "E0", "E1", "E2", "E10")
    bridge = Real(BASE)
    engine(bridge).apply(RESOURCE, BASE, tmp_path / "s")
    write_ledger(book, "E0", "E1", "E2")
    bridge.memory[0x33000] ^= 0x55
    operations = bridge.operations
    with pytest.raises(flasher.Refused, match="no record of programmer-proven"):
        engine(bridge).restore(tmp_path / "s")
    assert bridge.operations == operations


# -- the other ways in ---------------------------------------------------------------------------


def test_the_ddc_route_is_gated_by_the_engine(tmp_path):
    class NoBus:
        def write(self, *_a, **_k):
            raise AssertionError("the bus was used")

        read = write

    route = flasher.Flasher(DdcFlash(NoBus(), sleep=lambda _s: None), flasher.Config(unit=UNIT))
    with pytest.raises(flasher.Refused, match="records"):
        route.apply(RESOURCE, BASE, tmp_path / "s")


def test_quick_disarm_needs_the_records_before_anything_is_sent(book):
    armed = bytearray(BASE)
    armed[layout.MODULE_AREA : layout.MODULE_AREA + 4] = module.MAGIC
    for held, unit in ((("E0", "E1", "E2"), None), (("E0", "E1"), UNIT)):
        write_ledger(book, *held)
        bridge = Real(bytes(armed))
        with pytest.raises(disarm.DisarmError, match="records"):
            disarm.run(lambda: (IspFlash(bridge, sleep=lambda _s: None), lambda: None), write=True, unit=unit, wait=0)
        assert untouched(bridge)
    write_ledger(book, "E0", "E1", "E2")
    bridge = Real(bytes(armed))

    def opener():
        return IspFlash(bridge, sleep=lambda _s: None), lambda: None

    assert disarm.run(opener, write=True, unit=UNIT, reset=False, wait=0) is disarm.Outcome.DISARMED


@pytest.mark.parametrize("unit", [[], ["--unit", UNIT]])
def test_command_line_refuses_before_opening_a_device(tmp_path, unit):
    """conftest makes any HID access fail the test."""
    for name, data in (("base", BASE), ("target", RESOURCE)):
        (tmp_path / name).write_bytes(data)
    session = ["--session", str(tmp_path / "s"), "--write", *unit]
    flash = ["flash", "--base", str(tmp_path / "base"), "--target", str(tmp_path / "target"),
             "--preflight-report", str(save(tmp_path, "pre.json", preflight(BASE, RESOURCE)))]
    for argv in (flash, ["resume"], ["restore"]):
        assert cli.main(argv + session) == 1
    assert cli.main(["quick-disarm", "--write", *unit]) == 2
    assert not (tmp_path / "s").exists()


# -- fwtool record ------------------------------------------------------------------------------------


def rec(*argv) -> int:
    return cli.main(["record", *[str(a) for a in argv], "--unit", UNIT])


def reads(tmp_path, data=BASE):
    for name in ("one.bin", "two.bin"):
        (tmp_path / name).write_bytes(data)
    return ["--dump", tmp_path / "one.bin", "--dump", tmp_path / "two.bin"]


def session(tmp_path, name, target, *, bridge=None, unit=UNIT, restore=False):
    bridge = bridge or Real(BASE)
    engine(bridge, unit).apply(target, BASE, tmp_path / name)
    if restore:
        engine(bridge, unit).restore(tmp_path / name)
    return ["--session", tmp_path / name]


def held(book):
    return [(r["experiment"], r["outcome"]) for r in ledger.load(book).records_for(UNIT)]


def test_the_ladder_from_an_empty_ledger_to_a_first_patch(tmp_path, book):
    e0 = ["E0", "--jedec", JEDEC, *reads(tmp_path), "--outcome", "pass"]
    assert rec(*e0) == 0 and not (book / ledger.FILE_NAME).exists()  # a dry run adds nothing
    assert rec(*e0, "--append") == 0
    assert rec("E1", *session(tmp_path, "e1", BASE), "--outcome", "pass", "--append") == 0
    assert rec("E2", *session(tmp_path, "e2", SCRATCH, restore=True), "--outcome", "pass", "--append") == 0
    proven = bytearray(BASE)
    proven[gate.SCRATCH_SECTOR : gate.SCRATCH_SECTOR + layout.SECTOR] = gate.PROGRAMMER_PATTERN
    dumps = []
    for name, data in (("p1", BASE), ("p2", BASE), ("written", proven), ("restored", BASE)):
        (tmp_path / name).write_bytes(data)
        dumps += ["--dump", tmp_path / name]
    assert rec("E10", *dumps, "--outcome", "pass", "--append") == 0
    assert rec("E3", *session(tmp_path, "e3", RESOURCE), "--outcome", "pass", "--append") == 0
    assert held(book) == [(e, "pass") for e in ("E0", "E1", "E2", "E10", "E3")]
    assert rec("E2", "--session", tmp_path / "e2", "--outcome", "fail", "--append") == 0
    refused(tmp_path, "no record of E2")


@pytest.mark.parametrize("argv", [
    ["E0", "--jedec", "c22016", "--outcome", "pass"],
    ["E0", "--outcome", "pass"],
    ["E1", "--outcome", "pass"],
])
def test_record_refuses_bad_identity_evidence(tmp_path, book, argv):
    assert rec(*argv, *reads(tmp_path), "--append") == 1
    assert not (book / ledger.FILE_NAME).exists()


def test_record_needs_two_equal_whole_reads(tmp_path, book):
    (tmp_path / "a").write_bytes(BASE)
    (tmp_path / "b").write_bytes(RESOURCE)
    (tmp_path / "short").write_bytes(BASE[:0x10000])
    e0 = ["E0", "--jedec", JEDEC, "--outcome", "pass", "--append"]
    for dumps in (["a"], ["a", "a"], ["a", "b"], ["short", "short"]):
        assert rec(*e0, *[x for d in dumps for x in ("--dump", tmp_path / d)]) == 1, dumps
    assert not (book / ledger.FILE_NAME).exists()


def test_record_refuses_sessions_that_are_not_evidence(tmp_path, book):
    write_ledger(book, "E0", "E1", "E2", "E10")
    cases = {
        "simulated": ("E1", session(tmp_path, "sim", BASE, bridge=FakeBridge(BASE))),
        "not restored": ("E2", session(tmp_path, "nr", SCRATCH)),
        "wrote something": ("E1", session(tmp_path, "w", RESOURCE)),
        "wrong sectors": ("E2", session(tmp_path, "ws", RESOURCE, restore=True)),
        "nothing changed": ("E3", session(tmp_path, "nc", BASE)),
        "not a rewrite": ("E5", session(tmp_path, "e5", BASE)),
    }
    before = (book / ledger.FILE_NAME).read_bytes()
    for name, (experiment, evidence) in cases.items():
        assert rec(experiment, *evidence, "--outcome", "pass", "--append") == 1, name
    journal = Journal.load(tmp_path / "w")
    journal.unit = "another"
    journal.save(tmp_path / "w")
    assert rec("E3", "--session", tmp_path / "w", "--outcome", "pass", "--append") == 1
    (tmp_path / "nc" / "target.bin").write_bytes(RESOURCE)  # does not match its journal
    assert rec("E1", "--session", tmp_path / "nc", "--outcome", "pass", "--append") == 1
    assert (book / ledger.FILE_NAME).read_bytes() == before


def test_record_keeps_the_ladder_order_and_a_damaged_ledger(tmp_path, book):
    write_ledger(book, "E0", "E1")
    evidence = session(tmp_path, "r", SCRATCH, restore=True)
    write_ledger(book, "E0")
    args = record.parser().parse_args(["E2", "--unit", UNIT, "--outcome", "pass", *map(str, evidence), "--append"])
    with pytest.raises(record.RecordError, match="record rehearsal first"):
        record.add(args)
    (book / ledger.FILE_NAME).write_text("{damaged")
    assert rec("E0", "--jedec", JEDEC, *reads(tmp_path), "--outcome", "pass", "--append") == 1
    assert (book / ledger.FILE_NAME).read_text() == "{damaged"
