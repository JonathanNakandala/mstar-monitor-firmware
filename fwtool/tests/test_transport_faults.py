"""fwtool under one link fault at a time, the monitor powered throughout. Fake chips only.

A sample of linksweep.py, which can run the whole sweep.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import linkfaults as lf
import linksweep as ls
from fwtool import builder, cli, disarm, isp, module, slots
from fwtool.fake import FakeBridge
from fwtool.flash import FlashError, id_problem
from test_fwtool import APPLICATION, BASE, RESOURCE  # noqa: E402

MODULE = module.install(BASE, module.pack(bytes(range(1, 101)), 0x1234))


@pytest.fixture(scope="module")
def runner(tmp_path_factory) -> ls.Runner:
    return ls.Runner(tmp_path_factory.mktemp("link"))


def cases() -> dict[str, ls.Case]:
    slot = slots.add_second_slot(BASE, APPLICATION)
    return {
        "module": ls.Case("module", BASE, MODULE),
        "disarm": ls.Case("disarm", MODULE, module.install(MODULE, None)),
        "resource": ls.Case("resource", BASE, RESOURCE),
        "boot-critical": ls.Case("boot-critical", BASE, APPLICATION, ("--boot-critical",)),
        "slot-install": ls.Case("slot-install", BASE, slot, ("--slot-b",)),
    }


CASES = cases()


@pytest.mark.slow
@pytest.mark.parametrize("name", CASES)
def test_one_step_of_each_kind(runner, name):
    case = CASES[name]
    trace, operations = runner.trace(case)
    faults = ls.faults_for(trace, operations, per_group=1, bulk=1, seed=2)
    step = max(1, len(faults) // 60)
    bad = {}
    for fault in faults[::step]:
        verdict = runner.run(case, fault, restore=True)
        if verdict.findings:
            bad[fault] = verdict.findings
    assert not bad


@pytest.mark.slow
def test_quick_disarm_under_every_kind():
    bridge = lf.FaultyBridge(MODULE)
    bridge.trace = []
    assert ls.run_disarm(MODULE, None, bridge).code == 0
    bad = {}
    for fault in ls.faults_for(bridge.trace, bridge.operations, per_group=1, bulk=1, seed=2):
        for replug in {False, fault.kind == "disconnect"}:
            verdict = ls.run_disarm(MODULE, fault, replug=replug)
            if verdict.findings:
                bad[fault] = verdict.findings
    assert not bad


@pytest.mark.parametrize("kind", lf.WRITE_KINDS + lf.ANY_KINDS)
def test_a_fault_in_the_first_program(runner, kind):
    case = CASES["module"]
    trace, _ = runner.trace(case)
    program = next(i for i, (way, _, data) in enumerate(trace, 1) if way == "w" and data[:2] == b"\x10\x02")
    verdict = runner.run(case, lf.Fault(kind, program, 3))
    assert verdict.fired and not verdict.findings


def test_a_dry_run_sends_nothing(runner, monkeypatch):
    monkeypatch.setattr(cli, "_device", lambda _args: pytest.fail("a dry run opened the device"))
    base, target = runner.images(CASES["module"])
    with ls.structlog.testing.capture_logs():
        monkeypatch.setattr(cli, "configure", lambda: None)
        assert cli.main(["flash", "--base", str(base), "--target", str(target)]) == 0


def test_a_register_read_with_no_byte_is_a_flash_error():
    class Silent:
        def write(self, _channel, _data):
            pass

        def read(self, _channel, _length):
            return b""

    with pytest.raises(FlashError, match="register read"):
        isp.IspFlash(Silent()).prepare_write()


def test_a_failed_release_is_not_reported_as_released(runner, tmp_path):
    bridge = lf.FaultyBridge(BASE)
    bridge.trace = []
    case = CASES["module"]
    assert runner.cli(bridge, "flash", case, tmp_path / "clean")[0] == 0
    last_read = max(i for i, call in enumerate(bridge.trace, 1) if call[0] == "r")
    code, logs = runner.cli(lf.FaultyBridge(BASE, lf.Fault("disconnect", last_read)), "flash", case, tmp_path / "cut")
    said = [e["event"] for e in logs]
    assert code == 0 and "Could not release the 8051" in said
    assert any("could NOT be released" in e for e in said)
    assert not any("and the 8051 released" in e for e in said)


# -- the monitor restarts between the halt and ISP entry ----------------------------------------------------


class Restarts(FakeBridge):
    """Restarts its own firmware just before (or right after) the `at`th "MSTAR": both processors run."""

    def __init__(self, image, at, after=()):
        super().__init__(image)
        self.entries, self.at, self.after = 0, at, set(after) or {0x100FD7, 0x42A}

    def write(self, channel, data):
        if data == b"MSTAR":
            self.entries += 1
            if self.entries == self.at:
                for register in self.after:
                    self.registers.pop(register, None)
        super().write(channel, data)


@pytest.mark.parametrize("lost", [(), (0x100FD7,), (0x42A,)])
@pytest.mark.parametrize("at", [1, 2])
def test_a_restart_before_isp_entry_is_refused_with_nothing_written(at, lost):
    bridge = Restarts(BASE, at, lost)
    flash = isp.IspFlash(bridge, sleep=lambda _s: None)
    with pytest.raises(FlashError, match="reports running.*Nothing was erased"):
        flash.prepare_write()
    assert bridge.operations == 0 and bytes(bridge.memory) == BASE


@pytest.mark.parametrize(("value", "match"), [(0x00, "reports running"), (0xFF, "does not answer")])
def test_a_debug_channel_that_is_silent_in_isp_is_refused(value, match):
    class Silent(FakeBridge):
        def read(self, channel, length):
            out = super().read(channel, length)
            return bytes([value]) * length if self.in_isp and channel == 0x01 else out

    bridge = Silent(BASE)
    with pytest.raises(FlashError, match=match):
        isp.IspFlash(bridge, sleep=lambda _s: None).prepare_write()
    assert bridge.operations == 0


@pytest.mark.parametrize("name", ["module", "resource", "boot-critical"])
def test_no_flash_operation_runs_with_a_processor_running_wherever_the_monitor_restarts(runner, name):
    """A restart at every transport step of the halt, the ISP entry and the read-back, and just after."""
    case = CASES[name]
    trace, _ = runner.trace(case)
    # the first ISP command (WRITE on 0x49) comes after prepare_write; the debug port is 0x59
    first = next(i for i, (way, ch, data) in enumerate(trace) if way == "w" and ch == 0x49 and data[:1] == b"\x10")
    bad = {}
    for step in range(1, first + 3):
        for kind in ("leave_isp", "leave_isp_reads_00", "leave_isp_reads_ff"):
            verdict = runner.run(case, lf.Fault(kind, step, 1))
            if verdict.findings:
                bad[kind, step] = verdict.findings
    assert not bad


@pytest.mark.parametrize("identity", [b"\0\0\0", b"\xff\xff\xff"])
def test_a_silent_flash_id_is_reported_as_busy_or_not_answering(identity):
    assert "busy or not answering" in id_problem(identity)
    with pytest.raises(FlashError, match="busy or not answering"):
        disarm._check_chip(type("Chip", (), {"identify": lambda _self: identity})())


def test_a_half_written_data_partition_is_not_called_loader_passes():
    base, target = BASE, RESOURCE
    sectors = builder.changed_sectors(base, target)
    torn = bytearray(base)
    torn[sectors[0] : sectors[0] + 0x1000] = b"\xff" * 0x1000
    torn = bytes(torn)
    assert ls.classify(torn, base, target) == "app-unchecked"
    assert ls.classify(torn, base, target, app_boots=lambda _chip: False) == "app-stops"
    assert ls.classify(torn, base, target, app_boots=lambda _chip: True) == "loader-passes"
