"""The live build's receiver, store and test switches (firmware/livecal), built for this machine, and the Mac's side of the
messages (calibration/liveloop). Nothing is opened or sent."""

import ctypes
import struct

import pytest
from liveloop import fake
from liveloop.compare import CASES, compare, table
from liveloop.controls import Controls
from liveloop.link import (
    ACTIVE,
    BEGIN,
    COMMIT,
    DATA,
    DEFAULTS,
    STAGES,
    SWITCHES,
    TO_STOCK,
    Stop,
    changes,
    ctl,
    format2,
)
from liveloop.loop import Log
from liveloop_support import DEFAULT, entries, link_to, shaped

CRC = struct.Struct(">I")


def crc(block) -> bytes:
    return CRC.pack(format2.crc_of(block))


# ---- the receiver and the store


def test_the_defaults_of_both_sides_are_the_same_block(lib):
    monitor = fake.Monitor(lib).arm()
    link = link_to(monitor)
    assert link.send(DEFAULT) == 2, "a begin and a commit"
    assert monitor.block() == DEFAULT
    assert lib.t_uses()
    assert link.confirm().source == "live"


def test_a_small_change_is_few_messages_and_the_result_is_the_whole_block(lib):
    monitor = fake.Monitor(lib).arm()
    link = link_to(monitor)
    whole = link.send(shaped())
    matrix = link.send(shaped(980))
    curve = Controls.neutral()
    curve = Controls(curve.matrix, curve.curve * 0.97, curve.tables).into(shaped(980), "reference")
    print(f"messages: neutral block {whole}, matrix {matrix}, curve and matrix {link.send(curve)}")
    assert matrix <= 5
    assert monitor.block() == curve == monitor.held
    assert format2.check(monitor.block())


def test_what_is_not_armed_is_not_answered_and_the_loop_says_so(lib):
    monitor = fake.Monitor(lib)
    for command in range(8):
        assert monitor.raw(bytes([ctl.OPCODE, command, 0, 0, 0, 0, 0])) == b""
    with pytest.raises(Stop, match="not armed"):
        link_to(monitor).status()


def test_bad_cut_and_repeated_messages(lib):
    monitor = fake.Monitor(lib).arm()
    link = link_to(monitor)
    good, other = shaped(), shaped(900)
    link.send(good)
    pieces = changes(DEFAULT, other)

    def begin(block, base=DEFAULTS):
        assert link.ask(BEGIN, bytes([base]) + crc(block)).error == 0

    def put(some):
        for at, piece in some:
            assert link.ask(DATA, struct.pack(">H", at) + piece).error == 0

    begin(other)
    put(pieces[:-1])
    assert link.ask(COMMIT, crc(other)).error == 6, "cut"
    assert link.ask(COMMIT, crc(other)).error == 1
    begin(other)
    put(pieces)
    message = ctl.payload(DATA, struct.pack(">H", pieces[0][0]) + bytes(4))
    assert monitor.raw(message, damage=0x20)[1] == 2, "damaged on the wire"
    assert monitor.block() == good, "still the first one"
    put(reversed(pieces))
    assert [link.ask(COMMIT, crc(other)).error for _ in range(2)] == [0, 0], "a repeated commit"
    assert monitor.block() == other
    assert link.status().commits == 2


@pytest.mark.parametrize("at, value", [
    (0, b"HDRP"), (4, b"\1"), (6, b"\0"), (8, b"\0"), (20, b"\1"), (20, b"\5"), (21, b"\2"), (22, b"\1"), (24, b"\1"),
    (28, b"\1"), (32, b"\x10"), (33, b"\1"), (38, b"\1"), (63, b"\1"), (64, b"\4"), (66, b"\x65"), (68, b"\1"), (70, b"\1"), (72, b"\0\x10"),
    (64 + 988, b"\2"), (64 + 990, b"\1\0"), (64 + 994, b"\xff\xff"), (64 + 2 * 1124 + 2, b"\1"), (64 + 2 * 1124 + 990, b"\xff")])
def test_values_out_of_range_are_refused_with_a_good_checksum(lib, at, value):
    monitor = fake.Monitor(lib).arm()
    link = link_to(monitor)
    link.send(shaped())
    bad = bytearray(shaped(900))
    bad[at : at + len(value)] = value
    if at == 64 + 988:
        bad[at] = 2
    bad = format2.seal(bytes(bad))
    link.ask(BEGIN, bytes([DEFAULTS]) + crc(bad))
    for where, piece in changes(DEFAULT, bad):
        link.ask(DATA, struct.pack(">H", where) + piece)
    if at < 12:  # the header the CRC does not cover: written by hand, as `changes` leaves it out
        link.ask(DATA, struct.pack(">H", at) + value)
    assert link.ask(COMMIT, crc(bad)).error == 6
    assert monitor.block() == shaped()


def test_the_flash_copies(lib):
    old, new = shaped(900, 0xFFFFFFFF), shaped(950, 0)  # the sequence wraps
    broken = new[:-1] + b"\7"
    for flash, wanted, source in [((old, new), new, "stored, copy B"), ((new, old), new, "stored, copy A"),
                                  ((old, broken), old, "stored, copy A"), ((broken, broken), b"", "none"),
                                  ((b"HDRP" + new[4:], b""), b"", "none")]:
        monitor = fake.Monitor(lib, flash=flash).arm()
        status = link_to(monitor).status()
        assert (monitor.block(), status.source) == (wanted, source)
        assert status.applied == bool(wanted)


def test_a_time_out_and_every_drop_give_the_stored_data_back(lib):
    stored = shaped(900, 4, start="reference")
    monitor = fake.Monitor(lib, flash=(b"", stored)).arm()
    link = link_to(monitor)
    link.send(shaped(1000))
    assert link.drop().source == "stored, copy B" and monitor.held == stored
    link.send(shaped(1000))
    assert link.switch(SWITCHES["six"]).switches == 1
    status = link.order(TO_STOCK)
    assert (status.mode, status.source, status.switches, status.start_mode) == ("stock", "stored, copy B", 0, "reference")
    assert link.ask(STAGES, b"\1\0").error == 1, "no picture of ours"
    link.current = None
    link.send(shaped(1000))
    monitor.later(29 * 60_000)
    assert link.status().source == "live"
    monitor.later(30 * 60_000)
    assert monitor.block() == stored
    with pytest.raises(Stop):
        link.status()


def test_a_lost_reply_is_asked_for_again(lib):
    monitor = fake.Monitor(lib).arm()
    seen = []

    def drop_every_fifth(message):
        seen.append(message)
        if len(seen) % 5 == 0:
            monitor.raw(message)  # it arrived; the answer did not
            raise TimeoutError

    monitor.before = drop_every_fifth
    link_to(monitor).send(shaped())
    assert monitor.block() == shaped()


def test_active_base_is_checked_before_it_is_used(lib):
    """Someone dropped the data between two updates: the whole block goes out instead of a change on the wrong base."""
    monitor = fake.Monitor(lib).arm()
    link = link_to(monitor)
    link.send(shaped())
    monitor.raw(ctl.payload(4))
    assert link.send(shaped(900)) > 5 and monitor.block() == shaped(900)
    assert ACTIVE == 1


# ---- the test switches


def test_a_load_ends_the_switches_and_their_values_are_checked(lib):
    monitor = fake.Monitor(lib).arm()
    link = link_to(monitor)
    registers = lambda: bytes((ctypes.c_uint8 * 65536).in_dll(lib, "t_reg"))  # noqa: E731
    before = registers()
    status = link.switch(15, 44)
    assert (status.switches, status.strength, status.neutral, status.replaced) == (15, 44, True, False)
    assert registers() != before
    assert link.switch(0).switches == 0 and registers() == before
    link.switch(15)
    monitor.reload()
    assert link.status().switches == 0 and registers() == before
    for which, strength in ((16, 40), (8, 34), (8, 51)):
        assert link.ask(STAGES, bytes([which, strength])).error == 1


def test_the_comparison_finds_the_stage_and_survives_a_load(lib, tmp_path):
    monitor = fake.Monitor(lib, mixing=0.6).arm()
    meter, log = fake.Meter(monitor), Log(tmp_path / "log.jsonl")
    meter.then = lambda n: monitor.reload() if n == 30 else None  # a load in the middle of the third case
    result = compare(link_to(monitor), meter, log)
    log.close()
    print(table(result))
    added = {case: row["(R+G+B)/W 100"] for case, row in result.items()}
    assert added["all off"] > added["six only"] > added["curve only"] > added["matched only"] > added["all on"]
    assert added["all on"] == pytest.approx(1, abs=0.06)
    assert set(result) == set(CASES) and "mix/(G+R)" in table(result)
    assert len(entries(tmp_path, "reading")) == 12 * 7 and len(entries(tmp_path, "switches lost")) == 1
    assert link_to(monitor).status().switches == 0


def test_the_comparison_stops_cleanly(lib, tmp_path):
    monitor = fake.Monitor(lib, "stock").arm()
    log = Log(tmp_path / "log.jsonl")
    with pytest.raises(Stop, match="arm the monitor"):
        compare(link_to(monitor), None, log)
    monitor = fake.Monitor(lib).arm()

    def broken(patch):
        raise RuntimeError("no light")

    with pytest.raises(Stop, match="failed twice"):
        compare(link_to(monitor), broken, log)
    assert link_to(monitor).status().switches == 0
    log.close()
