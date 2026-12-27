"""What was being written when a run stopped is erased and written again even if it reads right:
`resume` / `restore` (journal). Also the stray check once per sector. Fake chips only.
recover_ddc.py's part: test_recover_ddc_rewrite.py."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from fwtool import flasher, layout  # noqa: E402
from fwtool.builder import changed_sectors  # noqa: E402
from fwtool.fake import Faults, PowerLost  # noqa: E402
from fwtool.journal import Journal  # noqa: E402
from repair_faults import APPLICATION, BASE as PLAIN, Bridge, apply, engine, to, watched_differs  # noqa: E402
from test_recover_ddc import SECTOR  # noqa: E402

PLAN = list(changed_sectors(PLAIN, APPLICATION))
LOADER = 0x0


class Cut(Exception):
    pass


def erased(bridge, since: int = 0) -> list[int]:
    return [layout.sector_of(a) for a, c in zip(bridge.ops[since:], bridge.codes[since:]) if c == 0x20]


def cut_after_writing(tmp_path, sector: int) -> Bridge:
    """A run that stops after `sector` was programmed and before it was read back: it reads right."""
    bridge = Bridge(PLAIN)
    one = engine(bridge)
    read, done = one._read, []

    def stop(address, length):
        if address == sector and length == layout.SECTOR and done:
            raise Cut
        if address == sector and length == layout.SECTOR:
            done.append(True)  # the blank check after the erase
        return read(address, length)

    one._read = stop
    one.config = one.config.model_copy(update={"guard": False})
    with pytest.raises(Cut):
        one.apply(APPLICATION, PLAIN, tmp_path / "s", allow_boot_critical=True)
    assert bridge.memory[sector : sector + SECTOR] == APPLICATION[sector : sector + SECTOR]
    assert Journal.load(tmp_path / "s").in_progress == sector
    bridge.reconnect()
    return bridge


@pytest.mark.parametrize("sector", PLAN)
def test_resume_writes_the_interrupted_sector_again(tmp_path, sector):
    bridge = cut_after_writing(tmp_path, sector)
    before = len(bridge.ops)
    engine(bridge).resume(tmp_path / "s")
    assert erased(bridge, before) == [sector, *PLAN[PLAN.index(sector) + 1 :]]
    assert bytes(bridge.memory) == APPLICATION
    journal = Journal.load(tmp_path / "s")
    assert journal.complete and not journal.unsettled
    assert '"unsettled"' not in (tmp_path / "s/journal.json").read_text()
    before = len(bridge.ops)
    assert engine(bridge).resume(tmp_path / "s") == 0 and len(bridge.ops) == before  # once only


@pytest.mark.parametrize("operation", [1, 2, 9, 17])
def test_power_lost_during_the_extra_rewrite_is_owed_again(tmp_path, operation):
    sector = PLAN[-1]
    bridge = cut_after_writing(tmp_path, sector)
    bridge.faults.power_loss_at = bridge.operations + operation
    with pytest.raises(PowerLost):
        engine(bridge).resume(tmp_path / "s")
    assert sector in Journal.load(tmp_path / "s").unsettled
    bridge.reconnect()
    bridge.faults = Faults()
    before = len(bridge.ops)
    engine(bridge).resume(tmp_path / "s")
    assert erased(bridge, before) == [sector]
    assert bytes(bridge.memory) == APPLICATION


def test_the_debt_outlives_a_resume_stopped_before_it_writes_anything(tmp_path):
    bridge = cut_after_writing(tmp_path, PLAN[0])

    def refused(*_a, **_k):
        raise flasher.Refused("link check failed")

    one = engine(bridge)
    one.check_link = refused
    with pytest.raises(flasher.Refused):
        one.resume(tmp_path / "s")
    journal = Journal.load(tmp_path / "s")
    assert journal.in_progress is None and journal.unsettled == [PLAN[0]]
    before = len(bridge.ops)
    engine(bridge).resume(tmp_path / "s")
    assert erased(bridge, before)[0] == PLAN[0]


def test_the_debt_outlives_a_cut_in_an_earlier_sector_of_the_next_run(tmp_path):
    """The owed sector is written last; the run is cut in a sector before it."""
    owed, other = PLAN[-1], PLAN[0]
    bridge = cut_after_writing(tmp_path, owed)
    bridge.memory[other : other + SECTOR] = PLAIN[other : other + SECTOR]
    bridge.faults.power_loss_at = bridge.operations + 3  # inside `other`
    with pytest.raises(PowerLost):
        engine(bridge).resume(tmp_path / "s")
    journal = Journal.load(tmp_path / "s")
    assert journal.in_progress == other and journal.unsettled == [owed]
    bridge.reconnect()
    bridge.faults = Faults()
    before = len(bridge.ops)
    engine(bridge).resume(tmp_path / "s")
    assert erased(bridge, before) == [other, owed]


def test_restore_writes_it_again_even_when_the_erase_never_happened(tmp_path):
    """The trade-off: the journal cannot tell this from a half-done erase that reads right."""
    bridge = Bridge(PLAIN)
    one = engine(bridge)

    def stop(_sector):
        raise Cut

    one._erase = stop
    with pytest.raises(Cut):
        one.apply(APPLICATION, PLAIN, tmp_path / "s", allow_boot_critical=True)
    assert bytes(bridge.memory) == PLAIN and not bridge.ops
    bridge.reconnect()
    engine(bridge).restore(tmp_path / "s")
    assert erased(bridge) == [PLAN[0]] and bytes(bridge.memory) == PLAIN


def test_a_cut_between_sectors_owes_nothing(tmp_path):
    bridge = Bridge(PLAIN)
    one = engine(bridge)
    write = one._write_sector

    def stop(sector, wanted, current=None):
        if sector == PLAN[1]:
            raise Cut
        write(sector, wanted, current)

    one._write_sector = stop
    with pytest.raises(Cut):
        one.apply(APPLICATION, PLAIN, tmp_path / "s", allow_boot_critical=True)
    journal = Journal.load(tmp_path / "s")
    journal.in_progress = None  # as saved after the "done" of the first sector
    journal.save(tmp_path / "s")
    bridge.reconnect()
    before = len(bridge.ops)
    engine(bridge).resume(tmp_path / "s")
    assert PLAN[0] not in erased(bridge, before)


def test_a_stray_found_by_resume_does_not_lose_the_interrupted_sector(tmp_path):
    """The repair goes back to the backup; the interrupted sector reads right for the target, not for
    the backup, and one that did read as the backup is written anyway."""
    sector = PLAN[0]
    bridge = cut_after_writing(tmp_path, sector)
    bridge.memory[sector : sector + SECTOR] = PLAIN[sector : sector + SECTOR]  # reads as the backup
    bridge.memory[0x100] ^= 0xFF  # and the loader is damaged
    before = len(bridge.ops)
    with pytest.raises(flasher.Repaired):
        engine(bridge).resume(tmp_path / "s")
    assert sector in erased(bridge, before) and LOADER in erased(bridge, before)
    assert not watched_differs(bytes(bridge.memory), PLAIN)
    assert not Journal.load(tmp_path / "s").unsettled


@pytest.mark.parametrize("operation", [1, 5, 20])
def test_a_repair_cut_again_still_owes_it(tmp_path, operation):
    sector = PLAN[-1]
    bridge = cut_after_writing(tmp_path, sector)
    bridge.memory[sector : sector + SECTOR] = PLAIN[sector : sector + SECTOR]
    bridge.memory[0x100] ^= 0xFF
    bridge.faults.power_loss_at = bridge.operations + operation
    with pytest.raises(PowerLost):
        engine(bridge).resume(tmp_path / "s")
    assert sector in Journal.load(tmp_path / "s").unsettled
    bridge.reconnect()
    bridge.faults = Faults()
    before = len(bridge.ops)
    with pytest.raises(flasher.Repaired):
        engine(bridge).resume(tmp_path / "s")
    assert sector in erased(bridge, before)
    assert not watched_differs(bytes(bridge.memory), PLAIN) and not Journal.load(tmp_path / "s").unsettled


# -- the page checks once per sector ------------------------------------------------------------


def test_the_places_noted_page_by_page_are_all_read_after_the_last_page(tmp_path, monkeypatch):
    from fwtool import guard

    noted, seen = set(), set()
    note, check = guard.Guard._note, guard.Guard.check

    def record(self, address, length):
        before = set(self.pending)
        note(self, address, length)
        noted.update(self.pending - before)

    def reading(self):
        read = self.read
        self.read = lambda a, n: (seen.update(range(a, a + n, layout.PAGE)), read(a, n))[1]
        try:
            check(self)
        finally:
            self.read = read

    monkeypatch.setattr(guard.Guard, "_note", record)
    monkeypatch.setattr(guard.Guard, "check", reading)
    bridge = Bridge(PLAIN)
    apply(bridge, tmp_path / "s")
    wanted = {at for start, n in noted for at in range(start, start + n, layout.PAGE)}
    assert wanted and wanted <= seen


def programs_of(tmp_path, sector: int) -> list[int]:
    bridge = Bridge(PLAIN)
    apply(bridge, tmp_path / "count")
    return [n for n, (a, c) in enumerate(zip(bridge.ops, bridge.codes), 1)
            if c == 0x02 and layout.sector_of(a) == sector]


def test_a_stray_at_the_first_page_is_repaired_after_the_rest_of_the_sector(tmp_path):
    pages = programs_of(tmp_path, PLAN[0])
    bridge = Bridge(PLAIN, {pages[0]: to(0x100)})
    with pytest.raises(flasher.Repaired):
        apply(bridge, tmp_path / "s")
    assert bridge.hit[pages[0]] == [LOADER]
    after = list(zip(bridge.ops, bridge.codes))[pages[0] :]
    rest = after[: len(pages) - 1]
    assert all(c == 0x02 and layout.sector_of(a) == PLAN[0] for a, c in rest)  # the weakening
    assert after[len(rest)][1] == 0x20  # then only the repair
    assert not watched_differs(bytes(bridge.memory), PLAIN)


def test_two_strays_in_one_sector_are_both_repaired(tmp_path):
    pages = programs_of(tmp_path, PLAN[0])
    bridge = Bridge(PLAIN, {pages[0]: to(0x100), pages[-1]: to(0x2C3000)})
    with pytest.raises(flasher.Repaired):
        apply(bridge, tmp_path / "s")
    assert bridge.hit[pages[0]] and bridge.hit[pages[-1]]
    assert not watched_differs(bytes(bridge.memory), PLAIN)


@pytest.mark.parametrize("finish", ["resume", "restore"])
def test_power_lost_after_the_stray_and_before_the_sector_check(tmp_path, finish):
    pages = programs_of(tmp_path, PLAN[0])
    bridge = Bridge(PLAIN, {pages[0]: to(0x100)})
    bridge.faults.power_loss_at = pages[2]
    with pytest.raises(PowerLost):
        apply(bridge, tmp_path / "s")
    assert not Journal.load(tmp_path / "s").emergency
    assert watched_differs(bytes(bridge.memory), PLAIN)
    bridge.reconnect()
    bridge.wrong, bridge.faults = {}, Faults()
    one = engine(bridge)
    if finish == "resume":
        with pytest.raises(flasher.Repaired):
            one.resume(tmp_path / "s")
    else:
        one.restore(tmp_path / "s")
    assert not watched_differs(bytes(bridge.memory), PLAIN)
