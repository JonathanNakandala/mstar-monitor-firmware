"""The 3D table over the live build's channel: the builder, the transfer (the firmware's cube.c built for this machine,
with a made-up identity table) and the commands. Nothing is opened or sent."""

import ctypes
import random
import struct
import zlib

import pytest
from liveloop import __main__ as cli
from liveloop import cube, cube_cli, fake
from liveloop.link import Stop, ctl
from liveloop_support import link_to

STOCK = fake.made_up_identity()
same = lambda rgb: list(rgb)  # noqa: E731
dimmer = lambda rgb: [0.95 * v for v in rgb]  # noqa: E731


@pytest.fixture
def monitor(lib):
    return fake.Monitor(lib, "stock").arm()


def table_of(monitor) -> cube.Words:
    words = (ctypes.c_uint32 * (4944 * 3)).in_dll(monitor.lib, "t_words")
    return [tuple(words[i : i + 3]) for i in range(0, len(words), 3)]


@pytest.mark.parametrize("coding", cube.lut3d.ENCODINGS)
@pytest.mark.parametrize("position", cube.POSITIONS)
def test_a_function_that_changes_nothing_gives_stocks_table(coding, position):
    assert cube.build(same, STOCK, coding, position=position, full_nits=1000) == STOCK


def test_coding_order_and_position_are_the_callers():
    with pytest.raises(TypeError):
        cube.build(dimmer, STOCK)  # no coding: nothing is guessed
    red = lambda rgb: [0.9 * rgb[0], rgb[1], rgb[2]]  # noqa: E731
    straight = cube.build(red, STOCK, "rgb")
    swapped = cube.build(red, STOCK, "rgb", order="210")
    assert all(a[1:] == b[1:] for a, b in zip(straight, STOCK, strict=True))
    assert all(a[:2] == b[:2] for a, b in zip(swapped, STOCK, strict=True)) and swapped != STOCK
    as_video = cube.build(dimmer, STOCK, "ycbcr709")
    assert as_video != cube.build(dimmer, STOCK, "rgb")
    slight = lambda rgb: [0.99 * v for v in rgb]  # noqa: E731
    assert cube.build(slight, STOCK, "rgb", position="linear", full_nits=1000) != cube.build(slight, STOCK, "rgb")
    for bad in ({"coding": "yuv"}, {"coding": "rgb", "order": "001"}, {"coding": "rgb", "position": "linear"}):
        with pytest.raises(Stop):
            cube.build(dimmer, STOCK, **bad)
    with pytest.raises(Stop, match="from identity"):
        cube.build(lambda rgb: [0.5 * v for v in rgb], STOCK, "rgb")


def test_a_cube_file_and_the_table_file(tmp_path):
    path = tmp_path / "a.cube"
    rows = [f"{0.96 * r} {0.96 * g} {0.96 * b}" for b in (0, 1) for g in (0, 1) for r in (0, 1)]
    path.write_text("LUT_3D_SIZE 2\n" + "\n".join(rows) + "\n")
    words = cube.build(cube.from_cube(path), STOCK, "rgb")
    assert words == cube.build(lambda rgb: [0.96 * v for v in rgb], STOCK, "rgb")
    assert cube.from_bytes(cube.to_bytes(words)) == words and len(cube.to_bytes(words)) == 29664


def test_the_packed_form_is_within_a_quarter_of_an_8_bit_step():
    words = cube.build(dimmer, STOCK, "ycbcr2020")
    offsets = struct.unpack(f"<{4944 * 3}b", cube.packed(words, STOCK))
    back = [w + 128 * o for w, o in zip((w for p in STOCK for w in p), offsets, strict=True)]
    assert max(abs(a - b) for a, b in zip(back, (w for p in words for w in p), strict=True)) <= 64


@pytest.mark.parametrize("compact", [False, True])
def test_a_table_is_sent_and_chosen(monitor, compact):
    words = cube.build(dimmer, STOCK, "rgb")
    table = cube.Cube(link_to(monitor))
    messages = table.send(words, STOCK, compact)
    print(f"{'packed' if compact else 'full'}: {messages} messages")
    assert messages <= (622 if compact else 1239)
    assert table.select("sent").chosen == "sent"
    page = table.confirm("sent")
    assert page.taken == "the sent table" and page.sent and page.packed == compact
    worst = max(abs(a - b) for p, q in zip(table_of(monitor), words, strict=True) for a, b in zip(p, q, strict=True))
    assert worst <= (64 if compact else 0)


def test_a_lost_or_damaged_transfer_changes_nothing(monitor):
    table = cube.Cube(link_to(monitor))
    first = cube.build(lambda rgb: [0.99 * v for v in rgb], STOCK, "rgb")
    table.send(first, STOCK)
    crc = table.status().crc
    second = cube.build(dimmer, STOCK, "rgb")
    seen = []

    def lose(message):
        if message[1] == cube.DATA:
            seen.append(message)
            if len(seen) == 7:  # answered, and never stored
                return bytes([ctl.OPCODE, 0, cube.PAGE]) + bytes(13)
        return None

    monitor.before = lose
    with pytest.raises(Stop, match="refused"):
        table.send(second, STOCK)
    monitor.before = lambda message: None
    assert table.status().crc == crc and crc == zlib.crc32(cube.to_bytes(first))


@pytest.mark.parametrize("end", ["drop", "stock", "time-out"])
def test_the_end_of_a_session_forgets_it(monitor, end):
    link = link_to(monitor)
    table = cube.Cube(link)
    table.send(cube.build(dimmer, STOCK, "rgb"), STOCK, compact=True)
    table.select("sent")
    if end == "time-out":
        monitor.later(1_800_001)
        monitor.arm()
    else:
        link.drop() if end == "drop" else link.order(5)
    page = table.status()
    assert not page.sent and page.chosen == "stock"
    with pytest.raises(Stop, match="refused"):
        table.select("sent")


def test_the_tests_and_the_download_bits(monitor):
    table = cube.Cube(link_to(monitor))
    for what, taken in (("t1", "test T1"), ("t2a", "test T2, second axis"), ("t2b", "test T2, third axis"), ("t4", "test T4")):
        table.select(what)
        page = table.status()
        assert (page.chosen, page.taken, page.by_message) == (what, taken, True) and page.registers is not None
    assert table.select("off").chosen == "stock"
    text = table.status().text()
    assert "7A:04" in text and "3D table on" in text


def test_the_commands(monitor, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(cube_cli, "stock_of", lambda args: STOCK)
    out = tmp_path / "t.table"
    assert cli.main(["cube", "build", str(out), "--coding", "rgb", "--position", "signal", "--identity"]) == 0
    assert out.read_bytes() == cube.to_bytes(STOCK)
    for argv in (["test", "t1"], ["send", str(out)], ["status"], ["use"]):
        assert cli.main(["cube", *argv]) == 0
        assert "DRY RUN" in capsys.readouterr().out
    assert monitor.log == []
    run = lambda *argv, ask=lambda q: cli.CONFIRM: cli.main([*argv, "--execute"], lambda: monitor, ask=ask)  # noqa: E731
    assert run("cube", "send", str(out), ask=lambda q: "no") == 2 and monitor.log == []
    monkeypatch.setattr(cli.Link, "__init__", lambda self, t, sleep=None, _i=cli.Link.__init__: _i(self, t, lambda s: None))
    assert run("cube", "send", str(out)) == 0
    assert "messages" in capsys.readouterr().out
    assert run("cube", "test", "t1") == 0 and run("cube", "status") == 0 and run("cube", "use", "--with-mode") == 0
    assert run("cube", "test", "off") == 0
    with pytest.raises(SystemExit):
        cli.main(["cube", "build", str(out), "--identity"])  # coding and position are not guessed


def highlights(rgb):
    """The strongest channel held at 330 cd/m2, hue kept."""
    top = max(rgb)
    return rgb if top <= 0.62 else [0.62 * v / top for v in rgb]


@pytest.mark.parametrize("coding", ["ycbcr601", "ycbcr2020"])
def test_highlights_may_come_down_further_than_the_20_percent(monitor, coding):
    words = cube.build(highlights, STOCK, coding)
    assert sum(old[0] - new[0] > cube.LIMIT for new, old in zip(words, STOCK, strict=True)) > 300
    table = cube.Cube(link_to(monitor))
    table.send(words, STOCK)
    assert table.status().crc == zlib.crc32(cube.to_bytes(words))
    with pytest.raises(Stop, match="without --compact"):
        table.send(words, STOCK, compact=True)


def test_the_monitor_and_the_mac_judge_a_point_alike(monitor):
    """The firmware's rule and the Mac's, which is a little stricter, over many changed points."""
    judge = monitor.lib.cube_point_good
    rng = random.Random(5)
    seen = {True: 0, False: 0}
    for _ in range(40_000):
        old = rng.choice(STOCK)
        share = rng.random()
        new = [round(w + share * (c - w) + rng.gauss(0, 1500)) for w, c in zip(old, (0x1000, 0x8000, 0x8000), strict=True)]
        if rng.random() < 0.3:
            new[rng.randrange(3)] = rng.randrange(-100, 0x10100)
        ours = cube.point_good(new, old) and all(0 <= n <= 0xFFFF and (o or not n) for n, o in zip(new, old, strict=True))
        theirs = bool(judge((ctypes.c_int32 * 3)(*new), (ctypes.c_uint32 * 3)(*old)))
        assert theirs or not ours
        if ours != theirs:  # only at the edge
            near = [cube.point_good([new[0] + 80, new[1] + a, new[2] + b], old) for a in (-8, 0, 8) for b in (-8, 0, 8)]
            assert any(near), (new, old)
        seen[ours] += 1
    assert min(seen.values()) > 5_000


@pytest.mark.parametrize("point, change, good", [
    ((60160, 0x8000, 0x8000), (-0x5000, 0, 0), True),  # white
    ((60160, 0x8000, 0x8000), (-0x7F00, 0, 0), False),  # ... below PQ 0.5
    ((32128, 0x8000, 0x8000), (-0x3200, 0, 0), True),
    ((32128, 0x8000, 0x8000), (-0x3210, 0, 0), False),  # a middle grey
    ((32128, 0x8000, 0x8000), (0x3210, 0, 0), False),  # brighter
    ((46144, 0x8000, 57856), (-0x1000, 0, -0x3800), True),  # less red
    ((46144, 0x8000, 57856), (0, 0, -0x6300), False),  # past neutral
    ((46144, 0x8000, 0x8000), (0, 0, 0x3210), False),  # more red
])
def test_what_a_point_may_do(monitor, point, change, good):
    new = [a + b for a, b in zip(point, change, strict=True)]
    assert cube.point_good(new, point) is good
    assert bool(monitor.lib.cube_point_good((ctypes.c_int32 * 3)(*new), (ctypes.c_uint32 * 3)(*point))) is good
