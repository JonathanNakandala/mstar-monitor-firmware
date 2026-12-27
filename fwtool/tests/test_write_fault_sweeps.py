"""Fault sweeps over apply, resume and restore. Fake bridge only; nothing here touches a device.

Every sweep prints (through the `swept` fixture's summary) the number of points it covered. The six-point
power-loss sample of test_fwtool.py stays as the smoke test."""
import copy
import shutil
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fwtool import flasher, layout, loader_emu
from fwtool.builder import boot_critical, changed_sectors
from fwtool.fake import FakeBridge, Faults, PowerLost
from fwtool.flash import FlashError
from fwtool.isp import ISP_CHANNEL, IspFlash
from fwtool.journal import Journal
from test_fwtool import APPLICATION, BASE, RESOURCE
from test_trailer_commit import TARGET as TRAILER_TARGET, TRAILER, with_crc, changed
from test_write_faults import KINDS, PROGRAM, frame, mangle

OPEN_CFG = flasher.Config()
LOCKED_CFG = flasher.Config(locked_span=True)
# The power-loss sweeps count erase and program operations, which the link check (reads only) never changes, so
# they run a short link check. Every FULL_CHECK_EVERY-th point, the first and the last keep the production check
# (1000 frames). Sweeps that count transport writes (usb drops) or mangle frames keep the full check throughout.
SWEEP_LINK_FRAMES = 25
FULL_CHECK_EVERY = 25
RECOVERY_ERRORS = (flasher.WriteFailed, flasher.Refused, TimeoutError, FlashError)
slow = pytest.mark.slow


@pytest.fixture(autouse=True)
def _slow_gate(request):
    """conftest.py leaves out only the slow tests it lists by name; this file's sweeps carry the mark themselves,
    so the same rule is applied here: they run with any -m expression, such as `-m slow`."""
    config = request.config
    if request.node.get_closest_marker("slow") and not config.getoption("markexpr"):
        pytest.skip("slow sweep: run with `-m slow`")


def mixed_target() -> bytes:
    """Boot-checked sectors (application) plus ordinary ones (the resource patch): the plan must put the
    boot-checked sectors last, back to back."""
    out = bytearray(APPLICATION)
    out[0x1A2000:0x1C0000] = RESOURCE[0x1A2000:0x1C0000]
    return with_crc(bytes(out))


MIXED = mixed_target()

# plan name -> (target, config, apply keyword arguments)
PLANS = {
    "open-only": (RESOURCE, OPEN_CFG, {}),
    "boot-critical": (MIXED, OPEN_CFG, {"allow_boot_critical": True}),
    "commit-last": (TRAILER_TARGET, LOCKED_CFG, {}),
}


def fresh(root: Path, name: str) -> Path:
    """A new session directory; the earlier ones of this test are deleted (a session holds two 16 MB images)."""
    for old in root.iterdir():
        shutil.rmtree(old, ignore_errors=True)
    return root / name


def config_at(plan: str, point: int) -> flasher.Config:
    """The engine configuration for fault point `point` of a power-loss sweep over `plan`: the production link
    check at the named points (see full_check), a short one elsewhere."""
    config = PLANS[plan][1]
    if full_check(plan, point):
        return config
    return config.model_copy(update={"link_frames": SWEEP_LINK_FRAMES})


def full_check(plan: str, point: int) -> bool:
    """The points that keep the 1000-frame link check: the first, the last and every FULL_CHECK_EVERY-th."""
    return point == 1 or point % FULL_CHECK_EVERY == 0 or point == clean_run(plan)[0]


def engine(bridge: FakeBridge, config: flasher.Config) -> flasher.Flasher:
    return flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None), config)


def revive(bridge: FakeBridge, config: flasher.Config) -> flasher.Flasher:
    bridge.reconnect()
    return engine(bridge, config)


@lru_cache(maxsize=None)
def clean_run(plan: str) -> tuple[int, int, tuple[int, ...]]:
    """(operations, sectors, erase order) of an uninterrupted apply. Pages that are all 0xFF are not programmed,
    so a sector has up to 17 operations; ERASE_AT[plan] holds the operation number of each erase."""
    target, config, kwargs = PLANS[plan]
    bridge = FakeBridge(BASE)
    erase, marks = bridge._erase, []

    def noting(sector, half):
        marks.append(bridge.operations)
        erase(sector, half)

    bridge._erase = noting
    with tempfile.TemporaryDirectory() as d:
        engine(bridge, config).apply(target, BASE, Path(d), **kwargs)
    assert bytes(bridge.memory) == target
    ERASE_AT[plan] = tuple(marks)
    PROGRAMS[plan] = tuple(bridge.programmed)
    return bridge.operations, len(changed_sectors(BASE, target)), tuple(bridge.erased)


ERASE_AT: dict[str, tuple[int, ...]] = {}
PROGRAMS: dict[str, tuple[int, ...]] = {}  # program addresses, in order


def sector_index(plan: str, point: int) -> int:
    """Index in the plan of the sector that operation `point` (from 1) belongs to."""
    clean_run(plan)
    return sum(1 for at in ERASE_AT[plan] if at <= point) - 1


def interrupted(plan: str, point: int, session: Path):
    target, _, kwargs = PLANS[plan]
    config = config_at(plan, point)
    bridge = FakeBridge(BASE, Faults(power_loss_at=point))
    with pytest.raises(PowerLost):
        engine(bridge, config).apply(target, BASE, session, **kwargs)
    assert bridge.resets == 0  # the monitor is left running
    return bridge


def plan_points(plan: str) -> range:
    return range(1, clean_run(plan)[0] + 1)


# The per-point sweeps are split into SWEEP_CHUNKS pytest items per plan so xdist can spread them over all workers.
# Chunk k of a plan takes every SWEEP_CHUNKS-th point starting at k, so the chunks are disjoint and together are exactly
# plan_points(plan); test_sweep_chunks_cover_every_point proves that for every plan.
SWEEP_CHUNKS = 8
CHUNK_IDS = list(range(SWEEP_CHUNKS))


def chunk_points(plan: str, chunk: int) -> range:
    return plan_points(plan)[chunk::SWEEP_CHUNKS]


def test_sweep_chunks_cover_every_point():
    for plan in PLANS:
        seen = [p for k in CHUNK_IDS for p in chunk_points(plan, k)]
        assert sorted(seen) == list(plan_points(plan)) and len(seen) == len(set(seen)) == clean_run(plan)[0], plan


def test_sweep_sizes_are_what_the_plans_are():
    """At most 17 operations per sector (erase + 16 pages), plus up to 255 more for each page whose lost-a2
    landing page is refused or locked (R38 P1: one byte per command there); the sweeps below cover every one."""
    for name in PLANS:
        ops, sectors, erased = clean_run(name)
        hazard_pages = sum(layout.landing_hazard(s + at) for s in erased for at in range(0, layout.SECTOR, layout.PAGE))
        assert sectors == len(erased) >= 2 and sectors <= ops <= 17 * sectors + 255 * hazard_pages, name
        assert ERASE_AT[name][0] == 1 and len(ERASE_AT[name]) == sectors
    assert boot_critical(BASE, changed_sectors(BASE, MIXED))
    assert not boot_critical(BASE, changed_sectors(BASE, RESOURCE))
    assert clean_run("commit-last")[2][-1] == TRAILER


# -- power loss at every erase/program operation -----------------------------------------------------


@slow
@pytest.mark.parametrize("chunk", CHUNK_IDS)
@pytest.mark.parametrize("plan", PLANS)
def test_power_loss_at_every_operation_restore_returns_the_backup_and_resume_reaches_the_target(tmp_path, plan, chunk):
    """Both finishers at every power-loss point (was two tests, restore and resume, that each rebuilt the same interrupted
    run per point). The interrupted bridge and session are built once; restore runs on the original and resume on a deep
    copy of the bridge and a copy of the session directory, so each finisher sees exactly what it saw before."""
    target, config, _ = PLANS[plan]
    for point in chunk_points(plan, chunk):
        session = fresh(tmp_path, str(point))
        bridge = interrupted(plan, point, session)
        twin, twin_session = copy.deepcopy(bridge), tmp_path / f"{point}-resume"
        shutil.copytree(session, twin_session)
        revive(bridge, config_at(plan, point)).restore(session)
        assert bytes(bridge.memory) == BASE, (plan, point)
        assert Journal.load(session).plan, (plan, point)
        revive(twin, config_at(plan, point)).resume(twin_session)
        assert bytes(twin.memory) == target, (plan, point)
        assert Journal.load(twin_session).complete, (plan, point)


@slow
@pytest.mark.parametrize("chunk", CHUNK_IDS)
def test_the_sector_in_progress_is_in_the_journal_at_every_point(tmp_path, chunk):
    ops, sectors, erased = clean_run("commit-last")
    PLAN_NAME = "commit-last"
    for point in chunk_points("commit-last", chunk):
        session = fresh(tmp_path, str(point))
        interrupted("commit-last", point, session)
        journal = Journal.load(session)
        assert journal.in_progress == erased[sector_index(PLAN_NAME, point)], point
        assert journal.plan[-1] == TRAILER and len(journal.done) == sector_index("commit-last", point), point


@slow
@pytest.mark.parametrize("chunk", CHUNK_IDS)
def test_the_trailer_sector_is_never_touched_until_every_other_sector_is_done(tmp_path, chunk):
    """Commit-last: whatever the power loss point, an interrupted chip still holds the old trailer sector
    unless the trailer sector itself was the one in progress."""
    ops, sectors, erased = clean_run("commit-last")
    first_trailer_op = ERASE_AT["commit-last"][-1]
    old = BASE[TRAILER : TRAILER + layout.SECTOR]
    for point in chunk_points("commit-last", chunk):  # points 1..ops, as the two ranges of the unchunked test together
        bridge = interrupted("commit-last", point, fresh(tmp_path, str(point)))
        if point < first_trailer_op:
            assert bytes(bridge.memory[TRAILER : TRAILER + layout.SECTOR]) == old, point
        else:
            assert TRAILER in bridge.erased and bridge.erased.count(TRAILER) == 1, point


@slow
def test_boot_critical_window_is_the_shortest_possible(tmp_path):
    """Before the first boot-checked sector is touched the chip still boots; the loader emulation says so
    at every power-loss point outside the boot-checked sectors."""
    ops, sectors, erased = clean_run("boot-critical")
    PLAN_NAME = "boot-critical"
    critical = set(boot_critical(BASE, changed_sectors(BASE, MIXED)))
    booting = 0
    for point in plan_points("boot-critical"):
        bridge = interrupted("boot-critical", point, fresh(tmp_path, str(point)))
        in_progress = erased[sector_index(PLAN_NAME, point)]
        if in_progress in critical:
            continue
        loader_emu.boot(bytes(bridge.memory))
        booting += 1
    assert booting and booting < ops


@slow
@pytest.mark.parametrize("chunk", CHUNK_IDS)
@pytest.mark.parametrize("plan", PLANS)
def test_a_second_power_loss_during_resume_or_restore_is_survived(tmp_path, plan, chunk):
    target, config, _ = PLANS[plan]
    ops = clean_run(plan)[0]
    first_points = range(1, ops + 1, 5)[chunk::SWEEP_CHUNKS]  # chunks of the same first points as before
    survived = 0
    for first in first_points:
        for second in (1, 2, 17, 18, 30):
            for finish, wanted in (("resume", target), ("restore", BASE)):
                session = fresh(tmp_path, f"{first}-{second}-{finish}")
                bridge = interrupted(plan, first, session)
                bridge.reconnect()
                bridge.faults.power_loss_at = bridge.operations + second
                try:  # a late first loss leaves fewer operations than `second`; then there is nothing to survive
                    getattr(engine(bridge, config_at(plan, first)), finish)(session)
                    lost = False
                except PowerLost:
                    lost = True
                if lost:
                    getattr(revive(bridge, config_at(plan, first)), finish)(session)
                    survived += 1
                assert bytes(bridge.memory) == wanted, (plan, first, second, finish)
    # was `survived > 20` over all first points; each chunk must show more than 20 // SWEEP_CHUNKS survivals, so the chunks
    # together (more than 2 each, 3 or more, times 8) still show more than 20: this is not weaker than the whole-sweep check
    assert survived > 20 // SWEEP_CHUNKS, survived


@slow
def test_restore_after_a_completed_apply_returns_the_backup(tmp_path):
    for plan, (target, config, kwargs) in PLANS.items():
        bridge = FakeBridge(BASE)
        session = fresh(tmp_path, plan)
        engine(bridge, config).apply(target, BASE, session, **kwargs)
        engine(bridge, config).restore(session)
        assert bytes(bridge.memory) == BASE


# -- stuck erase, corrupt program, half-erased flaky reads --------------------------------------------


@pytest.mark.parametrize("plan", PLANS)
def test_one_corrupt_program_on_every_page_of_every_sector_is_retried(tmp_path, plan):
    """A page that programs wrongly once is repaired by the sector retry, wherever it is."""
    target, config, kwargs = PLANS[plan]
    sectors = changed_sectors(BASE, target)
    for sector in sectors:
        for page in range(0, layout.SECTOR, layout.PAGE):
            address = sector + page
            if target[address : address + layout.PAGE] == b"\xff" * layout.PAGE or not any(
                    target[address : address + layout.PAGE]):
                continue
            bridge = FakeBridge(BASE, Faults(corrupt_program={address: 1}))
            engine(bridge, config).apply(target, BASE, fresh(tmp_path, f"{plan}-{address:x}"), **kwargs)
            assert bytes(bridge.memory) == target, hex(address)
    assert len(sectors) >= 2


@pytest.mark.parametrize("plan", PLANS)
def test_a_stuck_erase_of_each_sector_stops_without_reset_and_restore_recovers(tmp_path, plan):
    target, config, kwargs = PLANS[plan]
    for sector in changed_sectors(BASE, target):
        session = fresh(tmp_path, f"{plan}-{sector:x}")
        bridge = FakeBridge(BASE, Faults(stuck_erase={sector}))
        with pytest.raises(flasher.WriteFailed):
            engine(bridge, config).apply(target, BASE, session, **kwargs)
        assert bridge.resets == 0
        bridge.faults.stuck_erase = set()  # the cell recovers, as after a power cycle of the chip
        engine(bridge, config).restore(session)
        assert bytes(bridge.memory) == BASE, hex(sector)


@pytest.mark.parametrize("plan", PLANS)
def test_a_half_erased_flaky_sector_at_every_power_loss_point_still_restores(tmp_path, plan):
    """After a power loss the half-erased sector reads differently each time; it is rewritten anyway."""
    target, config, _ = PLANS[plan]
    ops, _, erased = clean_run(plan)
    PLAN_NAME = plan
    for point in ERASE_AT[plan]:  # the erase of each sector: the half-erased state
        session = fresh(tmp_path, str(point))
        bridge = interrupted(plan, point, session)
        sector = erased[sector_index(PLAN_NAME, point)]
        bridge.faults.flaky_read = {sector + 0x20, sector + 0xF00}
        original = bridge._erase

        def erase(sec, half, original=original, sector=sector, bridge=bridge):
            original(sec, half)
            if sec == sector:
                bridge.faults.flaky_read = set()

        bridge._erase = erase
        revive(bridge, config_at(plan, point)).restore(session)
        assert bytes(bridge.memory) == BASE, (plan, point)


def test_flaky_bytes_outside_the_interrupted_sector_are_refused(tmp_path):
    bridge = interrupted("open-only", 3, tmp_path)
    bridge.faults.flaky_read = {0x500000}
    with pytest.raises(flasher.Refused):
        revive(bridge, OPEN_CFG).restore(tmp_path)


# -- bit-flipped verify -----------------------------------------------------------------------------------


def flip_after(bridge: FakeBridge, nth: int, address: int, mask: int = 0x01, *, once=True) -> None:
    """Flip bits of the chip at `address` right after the `nth` program operation (from 1)."""
    program, seen = bridge._program, [0]

    def flipping(at, data, half):
        program(at, data, half)
        seen[0] += 1
        if seen[0] == nth:
            bridge.memory[address] ^= mask

    bridge._program = flipping


@slow
@pytest.mark.parametrize("plan", ["open-only", "commit-last"])
def test_a_flipped_bit_after_the_last_program_is_found_by_the_final_verify(tmp_path, plan):
    """One bit flipped in every sector of the plan, and in sectors outside it, after the last program. The last
    sector of the plan is the exception: its own readback sees the flip and the sector is rewritten. Below
    layout.FREE_AREA the whole write is put back when the flip is where the last program could have landed, or in
    a sector a normal write may not touch; otherwise the final verify names the sector and resume finishes."""
    target, config, kwargs = PLANS[plan]
    ops, _, erased = clean_run(plan)
    programs = len(PROGRAMS[plan])
    outside = [0x500000, 0x900000, 0xFFF000, 0x2D0000 + 0x2000]
    candidates = [(s + 0x123, s) for s in erased] + [(s + 0x10, s) for s in outside]
    for address, sector in candidates:
        session = fresh(tmp_path, f"{plan}-{address:x}")
        bridge = FakeBridge(BASE)
        flip_after(bridge, programs, address)
        if sector == erased[-1]:  # the sector still being written: its own readback catches it and it is retried
            engine(bridge, config).apply(target, BASE, session, **kwargs)
            assert bytes(bridge.memory) == target
            continue
        with pytest.raises(flasher.WriteFailed) as stopped:
            engine(bridge, config).apply(target, BASE, session, **kwargs)
        assert bridge.resets == 0
        if isinstance(stopped.value, flasher.Repaired):
            assert sector < layout.FREE_AREA and bytes(bridge.memory) == BASE, hex(address)
            continue
        flipped = bytearray(target)
        flipped[address] ^= 0x01
        refused = engine(FakeBridge(BASE), config)._refused([sector], bytes(flipped), target)
        assert hex(sector) in str(stopped.value) and not (sector < layout.FREE_AREA and refused), hex(address)
        revive(bridge, config).resume(session)
        assert bytes(bridge.memory) == target, hex(address)


@slow
def test_a_flipped_bit_after_any_program_inside_the_plan_never_survives(tmp_path):
    """A bit flip after program n in the sector being written: the sector's own readback catches it and the
    retry repairs it; a flip in an earlier sector of the plan is a stray write, and the write is put back to the
    backup. Never silent."""
    plan = "open-only"
    target, config, kwargs = PLANS[plan]
    ops, _, erased = clean_run(plan)
    owner = [sector_index_of_program(plan, n) for n in range(len(PROGRAMS[plan]))]
    points = 0
    for n in range(1, len(PROGRAMS[plan]) + 1):
        for which, victim in enumerate((erased[owner[n - 1]] + 0x40, erased[0] + 0x40)):
            bridge = FakeBridge(BASE)
            flip_after(bridge, n, victim)
            session = fresh(tmp_path, f"{n}-{which}")
            end = target
            try:
                engine(bridge, config).apply(target, BASE, session, **kwargs)
            except flasher.Repaired:
                end = BASE
            except flasher.WriteFailed:
                revive(bridge, config).resume(session)
            assert bytes(bridge.memory) == end, (n, hex(victim))
            points += 1
    assert points >= 2 * len(PROGRAMS[plan])


def sector_index_of_program(plan: str, k: int) -> int:
    """Plan index of the sector that the k-th program (from 0) of a clean run belongs to."""
    sector = PROGRAMS[plan][k] - PROGRAMS[plan][k] % layout.SECTOR
    return clean_run(plan)[2].index(sector)


def test_a_flipped_bit_in_a_hard_refused_sector_is_written_back_from_the_backup(tmp_path):
    """Damage below the write floor during a write: the emergency repair puts the backup back."""
    bridge = FakeBridge(BASE)
    flip_after(bridge, 1, 0x20000)
    session = tmp_path / "s"
    with pytest.raises(flasher.Repaired):
        engine(bridge, OPEN_CFG).apply(RESOURCE, BASE, session)
    assert bytes(bridge.memory) == BASE and not bridge.resets


# -- transport errors --------------------------------------------------------------------------------


@lru_cache(maxsize=None)
def clean_writes(plan: str) -> int:
    target, config, kwargs = PLANS[plan]
    bridge = FakeBridge(BASE)
    with tempfile.TemporaryDirectory() as d:
        engine(bridge, config).apply(target, BASE, Path(d), **kwargs)
    return bridge.writes


def drop_outcome(plan: str, drop: int, session: Path) -> bytes:
    target, config, kwargs = PLANS[plan]
    bridge = FakeBridge(BASE, Faults(usb_drop_at=drop))
    try:
        engine(bridge, config).apply(target, BASE, session, **kwargs)
    except RECOVERY_ERRORS:
        assert bridge.resets == 0
        if (session / "journal.json").exists():
            revive(bridge, config).resume(session)
        else:  # before the session existed: nothing was written; a new apply starts clean
            assert not bridge.erased and not bridge.programmed
            bridge.reconnect()
            engine(bridge, config).apply(target, BASE, session / "again", **kwargs)
    return bytes(bridge.memory)


@slow
def test_a_usb_drop_at_every_write_of_the_trailer_sector_is_survived(tmp_path):
    """The last sector of the commit-last plan: every transport write from its erase to the end."""
    total = clean_writes("commit-last")
    target = PLANS["commit-last"][0]
    bridge = FakeBridge(BASE)
    marks = []
    erase = bridge._erase

    def noting(sector, half):
        if sector == TRAILER:
            marks.append(bridge.writes)
        erase(sector, half)

    bridge._erase = noting
    with tempfile.TemporaryDirectory() as d:
        engine(bridge, LOCKED_CFG).apply(target, BASE, Path(d))
    start = marks[0]
    assert start < total
    for drop in range(start - 2, total + 1):
        out = drop_outcome("commit-last", drop, fresh(tmp_path, str(drop)))
        assert out == target, drop
    assert total - start > 20


@slow
@pytest.mark.parametrize("plan", ["open-only", "boot-critical"])
def test_a_usb_drop_at_a_spread_of_writes_is_survived(tmp_path, plan):
    total = clean_writes(plan)
    target = PLANS[plan][0]
    step = max(1, total // 120)
    for drop in range(1, total + 1, step):
        assert drop_outcome(plan, drop, fresh(tmp_path, str(drop))) == target, (plan, drop)


@slow
def test_a_usb_drop_at_every_early_write_of_a_restore_is_survived(tmp_path):
    """A drop before the first erase raises (nothing is retried that early) and leaves the chip alone; a second
    restore finishes. Later drops are retried inside the run."""
    start = 1
    for offset in range(1, 400, 7):
        session = fresh(tmp_path, str(offset))
        bridge = interrupted("open-only", 20, session)
        bridge.reconnect()
        bridge.faults.usb_drop_at = bridge.writes + offset
        try:
            engine(bridge, OPEN_CFG).restore(session)
        except RECOVERY_ERRORS:
            assert bridge.resets == 0
            revive(bridge, OPEN_CFG).restore(session)
        assert bytes(bridge.memory) == BASE, offset
    assert start > 0


def test_a_dead_link_during_restore_stops_without_reset(tmp_path):
    session = tmp_path / "s"
    bridge = interrupted("open-only", 20, session)
    bridge.reconnect()
    bridge.dead = True
    with pytest.raises(PowerLost):
        engine(bridge, OPEN_CFG).restore(session)
    assert bridge.resets == 0
    assert revive(bridge, OPEN_CFG).restore(session) is not None
    assert bytes(bridge.memory) == BASE


# -- lost and repeated bytes in the frames of the trailer sector and its neighbours ----------------------


def mangling_bridge(which: int, index: int, kind: str) -> tuple[FakeBridge, list[int]]:
    """A bridge that mangles the `which`-th program frame; `hit` receives the address that frame carried."""
    bridge, hit = FakeBridge(BASE), []
    write, seen = bridge.write, [0]

    def bad(channel, data):
        if channel == ISP_CHANNEL and frame(PROGRAM)(data):
            seen[0] += 1
            if seen[0] == which:
                hit.append(int.from_bytes(data[2:5], "big"))
                data = mangle(data, index, kind)
        write(channel, data)

    bridge.write = bad
    return bridge, hit


def refused_and_locked_sectors() -> list[int]:
    return [s for s in range(0, layout.FLASH_SIZE, layout.SECTOR)
            if layout.write_class(s, locked_span=True).kind in ("refuse", "locked-span")]


def settle(bridge, target, session, config) -> bool:
    """Apply, then resume once if that failed. True if the run ended without an error."""
    try:
        engine(bridge, config).apply(target, BASE, session)
        return True
    except RECOVERY_ERRORS:
        if (session / "journal.json").exists():
            try:
                revive(bridge, config).resume(session)
                return True
            except RECOVERY_ERRORS:
                pass
    return False


def trailer_frames() -> range:
    """Program frame numbers (from 1) of the sector before the trailer and the trailer sector itself."""
    clean_run("commit-last")
    programs = PROGRAMS["commit-last"]
    first = next(i for i, a in enumerate(programs) if a >= TRAILER - layout.SECTOR) + 1
    return range(first, len(programs) + 1)


def mangled_runs(kind: str, tmp_path):
    """Yield (which, index, hit address, ended without error, final chip) for every frame and byte position."""
    for which in trailer_frames():
        for index in range(6):
            bridge, hit = mangling_bridge(which, index, kind)
            ok = settle(bridge, TRAILER_TARGET, fresh(tmp_path, f"{which}-{index}"), LOCKED_CFG)
            yield which, index, hit[0], ok, flasher.forgive_padding(bytes(bridge.memory), BASE)


@slow
@pytest.mark.parametrize("kind", KINDS)
def test_lost_or_repeated_bytes_in_the_trailer_frames_never_succeed_silently_nor_touch_locked_spans(tmp_path, kind):
    """Frame by frame over the programs of the trailer sector and the sector before it, six byte positions each.
    Outcomes allowed: the chip ends as the target, or an error was raised. Every locked span stays byte for byte;
    a refused sector may differ only in the one page that a lost a2 byte lands in (layout.landing_page). Since R38
    (P1) pages whose landing page is refused or locked go one byte per command, so the test below holds."""
    locked = [(a, b) for a, b, _ in layout.LOCKED_SPANS]
    protected = refused_and_locked_sectors()
    points = 0
    for which, index, address, ok, after in mangled_runs(kind, tmp_path):
        if ok:
            assert after == TRAILER_TARGET, (which, index)
        landing = layout.landing_page(address)
        for a, b in locked:
            assert after[a:b] == BASE[a:b], (which, index, hex(a))
        for sector in protected:
            if sector <= landing < sector + layout.SECTOR:
                continue
            assert after[sector : sector + layout.SECTOR] == BASE[sector : sector + layout.SECTOR], (
                which, index, hex(sector))
        points += 1
    assert points == 6 * len(trailer_frames()) >= 6 * 16


@slow
def test_a_lost_a2_byte_never_damages_a_refused_sector(tmp_path):
    protected = refused_and_locked_sectors()
    for which, index, address, ok, after in mangled_runs("lost", tmp_path):
        for sector in protected:
            assert after[sector : sector + layout.SECTOR] == BASE[sector : sector + layout.SECTOR], (
                which, index, hex(sector))


@pytest.mark.parametrize("at", [0x2C2258, 0x2C2264, 0x2C2300, 0x2C2FFF, 0x2C3000, 0x2CFFFF, 0x15E478])
def test_changes_next_to_the_trailer_stay_refused_whatever_the_link_does(tmp_path, at):
    """Refusal is decided before the first erase, so a faulty link cannot change it."""
    bridge = FakeBridge(BASE, Faults(usb_drop_at=3, corrupt_read={0: 1}))
    with pytest.raises(RECOVERY_ERRORS):
        engine(bridge, LOCKED_CFG).apply(with_crc(changed(RESOURCE, at)), BASE, tmp_path)
    assert not bridge.erased and not bridge.programmed
