"""emergency.py: faults during the repair, a repair cut off and resumed, a link that stays bad, and
what the permission to write refused sectors does not allow."""

import pytest

from fwtool import cli, emergency, flasher, layout
from fwtool.fake import PowerLost
from fwtool.flash import FlashError, Grant
from fwtool.isp import IspFlash
from fwtool.journal import Journal
from repair_faults import APPLICATION, BASE, Bridge, apply, engine, to, top, watched_differs

FIRST = 35  # the erase of the third sector of the write


def commands(tmp_path, wrong) -> int:
    bridge = Bridge(BASE, wrong)
    with pytest.raises(flasher.Repaired):
        apply(bridge, tmp_path / "count")
    return bridge.sent


def finished(bridge, session) -> None:
    assert not watched_differs(bytes(bridge.memory), BASE)
    journal = Journal.load(session)
    assert journal.emergency and journal.complete and journal.restoring
    assert bridge.resets == 0


@pytest.mark.parametrize("second", [top(0x00), top(0x01), top(0x02), to(0x2C2000), to(0x0)])
def test_a_second_fault_during_the_repair(tmp_path, second):
    wrong = {FIRST: top(0x00)}
    total = commands(tmp_path, wrong)
    last = total
    for n in (*range(FIRST + 1, FIRST + 4), (FIRST + total) // 2, total - 17, total - 1):
        bridge = Bridge(BASE, {**wrong, n: second})
        session = tmp_path / f"s{n}"
        with pytest.raises(flasher.Repaired):
            apply(bridge, session)
        finished(bridge, session)
        last = max(last, bridge.sent)
    assert last > total  # at least one second fault cost another pass


@pytest.mark.parametrize("finish", ["resume", "restore"])
def test_a_repair_cut_at_any_point_is_resumed(tmp_path, finish):
    wrong = {FIRST: top(0x00)}
    total = commands(tmp_path, wrong)
    clean = Bridge(BASE, wrong)
    with pytest.raises(flasher.Repaired):
        apply(clean, tmp_path / "ops")
    first, per = FIRST, total - FIRST
    for n in sorted({first + 1, first + 2, first + 3, first + per // 3, first + per // 2, total - 1, total}):
        bridge = Bridge(BASE, wrong)
        bridge.faults.power_loss_at = n  # half done, then the device is gone
        session = tmp_path / f"cut{n}"
        with pytest.raises(PowerLost):
            apply(bridge, session)
        assert Journal.load(session).emergency
        bridge.reconnect()
        if finish == "resume":  # it finishes the repair, and says that the target was not written
            with pytest.raises(flasher.Repaired):
                engine(bridge).resume(session)
        else:
            engine(bridge).restore(session)
        finished(bridge, session)
        with pytest.raises(flasher.Refused, match="not written"):  # never "done" for the target
            engine(bridge).resume(session)
        finished(bridge, session)


def test_a_cut_between_the_stray_and_its_detection(tmp_path):
    """The device goes away right after the faulty erase: the journal knows nothing of a stray."""
    bridge = Bridge(BASE, {1: to(0x0)})
    bridge.faults.power_loss_at = 1
    with pytest.raises(PowerLost):
        apply(bridge, tmp_path / "s")
    assert not Journal.load(tmp_path / "s").emergency and watched_differs(bytes(bridge.memory), BASE)
    bridge.reconnect()
    bridge.wrong = {}
    with pytest.raises(flasher.Repaired):
        engine(bridge).resume(tmp_path / "s")
    finished(bridge, tmp_path / "s")


def test_a_finished_session_does_not_write_refused_sectors(tmp_path):
    bridge = Bridge(BASE)
    apply(bridge, tmp_path / "s")
    bridge.memory[0x1000] ^= 0xFF  # damage that is not this session's
    erased = list(bridge.erased)
    for name in ("resume", "restore"):
        with pytest.raises(flasher.Refused, match="external programmer"):
            getattr(engine(bridge), name)(tmp_path / "s")
    assert bridge.erased == erased


def test_every_command_goes_astray(tmp_path, monkeypatch):
    """A link that stays bad: bounded work, no reset or release, and the instructions."""
    said = []
    monkeypatch.setattr(emergency, "instructions", lambda: said.append(True))
    bridge = Bridge(BASE)
    bridge.always = lambda c: c[:1] + bytes([c[1] ^ 1]) + c[2:]  # nothing lands where it is meant
    with pytest.raises(flasher.WriteFailed, match="DO NOT REMOVE POWER"):
        apply(bridge, tmp_path / "s")
    assert said and bridge.resets == 0
    journal = Journal.load(tmp_path / "s")
    assert journal.emergency and not journal.complete
    assert bridge.sent < 20000
    bridge.always = None
    engine(bridge).restore(tmp_path / "s")  # the link is good again
    assert not watched_differs(bytes(bridge.memory), BASE)


def test_the_status_register_stops_the_repair(tmp_path, monkeypatch):
    bridge = Bridge(BASE, {1: to(0x0)})
    real = bridge._execute

    def execute(command):
        real(command)
        if bridge.sent == 1:
            bridge.status_register = 0x3C

    bridge._execute = execute
    with pytest.raises((flasher.WriteFailed, FlashError)):
        apply(bridge, tmp_path / "s")
    assert bridge.sent == 1


def test_a_damaged_base_session_repairs_the_stray_and_resume_finishes(tmp_path):
    """The session began on a chip that does not start: its backup is not an end state."""
    chip = bytearray(BASE)
    chip[0x33000:0x34000] = bytes(4096)
    bridge = Bridge(bytes(chip), {1: to(0x0)})
    with pytest.raises(flasher.WriteFailed, match="run resume"):
        engine(bridge).apply(APPLICATION, BASE, tmp_path / "s", allow_boot_critical=True)
    assert bytes(bridge.memory[:0x30000]) == BASE[:0x30000]
    engine(bridge).resume(tmp_path / "s")
    assert not watched_differs(bytes(bridge.memory), APPLICATION)


def test_the_command_line(tmp_path, monkeypatch):
    base, target = tmp_path / "base.bin", tmp_path / "target.bin"
    base.write_bytes(BASE)
    target.write_bytes(APPLICATION)
    bridge = Bridge(BASE, {1: to(0x0)})
    monkeypatch.setattr(cli, "_device", lambda args: (IspFlash(bridge, sleep=lambda _s: None), lambda: None))
    command = ["flash", "--base", str(base), "--target", str(target), "--session", str(tmp_path / "s"),
               "--write", "--boot-critical", "--simulate", str(base)]
    assert cli.main(command) == 3
    assert bytes(bridge.memory) == BASE and bridge.resets == 0


def test_the_permission_allows_only_the_backup_bytes_of_damaged_sectors():
    flash = IspFlash(Bridge(BASE), sleep=lambda _s: None)
    for closed in (0x0, 0x12000, 0x15E000, 0x2C2000):
        with pytest.raises(FlashError, match="refusing"):
            flash.erase_sector(closed)
        with pytest.raises(FlashError, match="refusing"):
            flash.program_page(closed, b"\x00")
    flash.grant = Grant(BASE, frozenset({0x0}))
    with pytest.raises(FlashError, match="not a sector under repair"):
        flash.erase_sector(0x12000)
    with pytest.raises(FlashError, match="not the backup"):
        flash.program_page(0x0, bytes([BASE[0] ^ 1]))
    with pytest.raises(FlashError, match="not the backup"):
        flash.program_page(0x40000, BASE[0x40000:0x40100])  # an ordinary sector: not while repairing
    with pytest.raises(FlashError):
        flash.erase_sector(0x100)


def test_a_repair_in_a_bank_that_starts_with_the_erase_opcode_sends_longer_frames():
    """A lost 02 of a one-byte program at 0x20xxxx would be a 4 KB erase somewhere else."""
    sent = []

    class Flash(IspFlash):
        def _program(self, address, data):
            sent.append(len(data))

    backup = bytearray(BASE)
    backup[0x200000:0x200100] = b"\x5a" + b"\xff" * 255
    flash = Flash(Bridge(BASE))
    flash.grant = Grant(bytes(backup), frozenset({0x200000}))
    flash.program_page(0x200000, bytes(backup[0x200000:0x200100]))
    assert sent == [2]


def test_the_order_of_repair():
    planned = {0x33000, 0x1A2000}
    assert emergency.order({0x33000, 0x500000, 0x2C2000, 0x1A2000, 0x22000, 0x0}, planned, BASE) == [
        0x0, 0x22000, 0x2C2000, 0x1A2000, 0x33000, 0x500000]
    assert emergency.unrepairable(0xD80000) and not emergency.unrepairable(layout.MODULE_AREA)
