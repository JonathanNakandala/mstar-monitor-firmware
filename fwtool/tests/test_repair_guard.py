"""guard.py: a wrong address or opcode at every erase is seen at once and at every program by the end of
that sector, no other sector is touched, and the chip ends on the session backup."""

import shutil

import pytest

from fwtool import flasher, guard, layout, loader_emu
from fwtool.builder import changed_sectors
from repair_faults import (APPLICATION, BASE, Bridge, apply, engine, lost_a2, middle, opcode, to, top,
                           watched_differs)

PLAN = changed_sectors(BASE, APPLICATION)


@pytest.fixture(scope="module")
def clean(tmp_path_factory):
    bridge = Bridge(BASE)
    apply(bridge, tmp_path_factory.mktemp("clean") / "s")
    assert bytes(bridge.memory) == APPLICATION
    return bridge.ops


def erases(ops) -> list[int]:
    """Command numbers of the erases, and of a first, middle and last program of each sector."""
    starts = [n for n, at in enumerate(ops, 1) if at % layout.SECTOR == 0 and (n == 1 or ops[n - 2] != at)]
    ends = [*starts[1:], len(ops) + 1]
    return sorted({k for a, b in zip(starts, ends) for k in (a, a + 1, (a + b) // 2, b - 1)})


def outcome(bridge, session) -> str:
    """Run once and check what must hold however it ends."""
    try:
        apply(bridge, session)
        result = "written"
        assert not watched_differs(bytes(bridge.memory), APPLICATION)
    except flasher.Repaired:
        result = "repaired"
        assert not watched_differs(bytes(bridge.memory), BASE)
    except flasher.WriteFailed:
        result = "stopped"
    assert bridge.resets == 0
    shutil.rmtree(session, ignore_errors=True)
    return result


def check_stopped_at_once(bridge, n) -> None:
    """Nothing but the repair follows the faulty command, except that the page checks run once per
    sector: after a faulty page program the other pages of that sector still go out. The first erase
    after it is the repair's: a sector the fault changed, or one already written, which is put back."""
    if not bridge.hit.get(n):
        return
    k = n
    if bridge.codes[n - 1] == 0x02:
        writing = layout.sector_of([a for a, c in zip(bridge.ops[: n - 1], bridge.codes) if c != 0x02][-1])
        while k < len(bridge.ops) and bridge.codes[k] == 0x02 and layout.sector_of(bridge.ops[k]) == writing:
            k += 1
        assert k - n < layout.SECTOR // layout.PAGE, n
    if len(bridge.ops) > k:
        put_back = {layout.sector_of(a) for a in bridge.ops[:k]}
        assert bridge.codes[k] in (0x20, 0x52, 0xD8), n
        assert layout.sector_of(bridge.ops[k]) in {*bridge.hit[n], *put_back}, n


FAULTS = {
    "a2 to stage 1": top(0x00),
    "a2 to the descriptor bank": top(0x01),
    "a2 to PM code": top(0x02),
    "a2 to the application": top(0x0A),
    "a2 to partition 0109": top(0x16),
    "a2 to a data partition": top(0x1A),
    "a2 to the trailer bank": top(0x2C),
    "a1": middle(0x10),
    "erase becomes 52": opcode(0x52),
    "erase becomes D8": opcode(0xD8),
    "lost a2": lost_a2,
    "to sector 0": to(0),
}


@pytest.mark.parametrize("name", FAULTS)
def test_a_wrong_byte_at_every_erase_and_at_programs(tmp_path, clean, name):
    seen = set()
    for n in erases(clean):
        bridge = Bridge(BASE, {n: FAULTS[name]})
        result = outcome(bridge, tmp_path / "s")
        seen.add(result)
        if bridge.hit.get(n):
            assert result == "repaired", (n, result, [hex(s) for s in bridge.hit[n]])
            if name != "to sector 0":  # two wrong bytes: seen when the sector fails, not at once
                check_stopped_at_once(bridge, n)
    if name in ("a2 to stage 1", "to sector 0", "a2 to the application"):
        assert "repaired" in seen


def test_every_single_command(tmp_path, clean):
    """Every erase and every page program of the run, sent to stage 1."""
    for n in range(1, len(clean) + 1):
        bridge = Bridge(BASE, {n: top(0x00)})
        result = outcome(bridge, tmp_path / "s")
        assert result == ("repaired" if bridge.hit.get(n) else "written"), n
        check_stopped_at_once(bridge, n)


@pytest.mark.parametrize("address", [0x0, 0x10000, 0x12000, 0x22000, 0x15E000, 0x160000, 0x17E000,
                                     0x1A2000, 0x2C2000, 0x2C3000, 0x2CF000])
def test_a_stray_erase_of_any_refused_kind_is_written_back(tmp_path, address):
    bridge = Bridge(BASE, {1: to(address)})
    result = outcome(bridge, tmp_path / "s")
    empty = BASE[address : address + layout.SECTOR] == b"\xff" * layout.SECTOR
    assert result == ("written" if empty else "repaired")


def test_a_stray_program_into_boot_code_is_written_back(tmp_path, clean):
    second = 2  # the first page program
    bridge = Bridge(BASE, {second: to(0x100)})
    before = BASE[0x100:0x200]
    result = outcome(bridge, tmp_path / "s")
    assert result == ("repaired" if any(before) else "written")


def test_without_the_guard_the_write_goes_on(tmp_path):
    """What the guard changes: without it every other sector is still written after the stray."""
    bridge = Bridge(BASE, {1: to(0x2C2000)})
    with pytest.raises(flasher.Repaired):  # the final compare still finds it, too late
        apply(bridge, tmp_path / "s", guard=False)
    assert {layout.sector_of(a) for a in bridge.ops} >= set(PLAN)


def repeated_a2(c):
    return c[:2] + c[1:2] + c[2:]


def lost_a1(c):
    return c[:2] + c[3:]


@pytest.mark.parametrize("sector", [0x33000, 0x63000, 0xC9000])
def test_every_lost_or_repeated_address_byte_of_the_clamp_sectors_is_noted_for_the_look(sector):
    """Review R7: a lost a1 in a page program lands at 0x030000, 0x060000 or 0x0c0000."""
    for page in range(sector, sector + layout.SECTOR, layout.PAGE):
        watch = guard.Guard(lambda a, n: b"", b"")
        watch.programming(page)
        a2, a1 = page >> 16, page >> 8 & 0xFF
        landings = [a1 << 16, a2 << 16, a2 << 16 | a2 << 8, 0x020000 | a2 << 8 | a1]  # lost a2, lost a1, a2 and 02 twice
        for at in landings:
            seen = any(start <= at < start + length for start, length in watch.pending)
            assert seen or layout.sector_of(at) == sector or at >= guard.END, (hex(page), hex(at))


def ones(image: bytes) -> bytes:
    """0x030000-0x03007f (before the prefix, outside the CRC) erased, so a stray program there shows."""
    return image[:0x30000] + b"\xff" * 0x80 + image[0x30080:]


@pytest.mark.parametrize("change", [lost_a1, repeated_a2, lost_a2])
def test_a_lost_or_repeated_address_byte_in_a_program_stops_at_that_sector(tmp_path, clean, change, monkeypatch):
    monkeypatch.setattr(loader_emu, "check_resources", lambda _image: None)  # the edit breaks the trailer CRC
    base, target, caught = ones(BASE), ones(APPLICATION), 0
    for n in erases(clean):
        bridge = Bridge(base, {n: lambda c: change(c) if c[0] == 0x02 else c})
        try:
            engine(bridge).apply(target, base, tmp_path / f"s{n}", allow_boot_critical=True)
        except flasher.WriteFailed:
            pass
        if bridge.hit.get(n):
            assert not watched_differs(bytes(bridge.memory), base), n
            check_stopped_at_once(bridge, n)
            caught += 1
    assert caught or change is not lost_a1
