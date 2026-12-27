"""The stored HDR calibration (fwtool/calstore.py, stages cal-a and cal-b of ladder.py, `fwtool calibration`): built,
written, cut at every step, undone and refused, on the real stock image with the Custom menu, and a fake chip. The monitor's EEPROM backup is invented. Skipped without the dump and the built menus, and
while the layout policy names no calibration copies. Every image copy made here is deleted after its test."""

import json
import os
import random
import struct
import sys
import zlib
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).resolve().parents[2] / "calibration"),
                str(Path(__file__).resolve().parents[2] / "firmware" / "livecal")]

import privatedir
from fwtool import steps
from fwtool import slot

from fwtool import builder, calstore, cli, codecopy, flasher, gate, ladder, layout, ledger, module, noprog
from fwtool.fake import Faults, PowerLost
from fwtool.firmware import app_stream, sha256
from mstarfw.image import calstore as other_check
from mstarfw.image import flashplan
from test_fwtool import REAL_DUMP
from test_fwtool_ladder import BEFORE_FIRST, MANAGER, MENU, STOCK_APP, confirm, engine, images  # noqa: F401 (fixture)
from test_fwtool_ledger_gate import UNIT, Real
from test_fwtool_no_programmer import Typed, backup_dir, write_ledger
from test_recover_ddc import held, run

LIVE = MENU / "menu_live.bin"
DATA = Path(os.environ.get("UP2718Q_CALIBRATION", "calibration-data"))  # all_three.hdr2, reference.table, zoned.table
pytestmark = pytest.mark.skipif(
    not (layout.CALIBRATION_COPIES and REAL_DUMP.exists() and MANAGER.exists() and LIVE.exists() and STOCK_APP.exists()
         and (DATA / "all_three.hdr2").exists()),
    reason="needs the policy's calibration copies, the flash dump, the built menus and the decompressed application")

A, B = 0xA30000, 0xA40000
TABLES_A = [A + 0x4000 + 0x1000 * i for i in range(11)]
F = calstore.format2()
HERE = (DATA / "all_three.hdr2").exists()
BLOCK = (DATA / "all_three.hdr2").read_bytes() if HERE else b""
TABLES = {name: (DATA / f"{name}.table").read_bytes() for name in ("reference", "zoned")} if HERE else {}
try:
    from liveloop import cube, fake  # noqa: E402
except ImportError as e:  # numpy and the like
    pytest.skip(f"the calibration tools cannot be loaded: {e}", allow_module_level=True)
SEEN = {"clamp": "E11", "loader": "E12", "manager": "E14", "copy-a": "E15"}


@pytest.fixture(autouse=True)
def book(tmp_path, monkeypatch):
    directory = privatedir.records(tmp_path, monkeypatch, UNIT)
    yield directory
    for path in tmp_path.rglob("*.bin"):  # copies of a whole chip
        path.unlink()


def eeprom(folder: Path, name: str, seed: int) -> Path:
    """A backup of a monitor that does not exist, with a factory table of its own."""
    directory = backup_dir(folder, name)
    data = random.Random(seed).randbytes(0xF8A)
    (directory / f"{calstore.FACTORY}.bin").write_bytes(data)
    doc = json.loads((directory / "manifest.json").read_text())
    doc["ranges"][calstore.FACTORY]["sha256"] = sha256(data)
    (directory / "manifest.json").write_text(json.dumps(doc))
    return directory


def code(chip, path, name, number):
    facts = json.loads(path.with_suffix(".json").read_text())
    body = path.read_bytes()
    about = codecopy.Info(body_bytes=len(body), entry=facts["entry"], interface=slot.MANAGER_IF, load=slot.FEATURE,
                          hooks=facts["hooks"]).model_dump_json()
    return codecopy.install(chip, body, about, name, number)


@pytest.fixture(scope="module")
def chips(tmp_path_factory, images):  # noqa: F811
    """The chip after each stage up to the installed state ("copy-b": the live menu), and with a calibration."""
    out = {name: images[0][name] for name in ("stock", "clamp", "loader")}
    out["manager"] = module.install(out["loader"], MANAGER.read_bytes())
    out["copy-a"] = code(out["manager"], MENU / "menu.bin", "a", 1)
    out["copy-b"] = code(out["copy-a"], LIVE, "b", 2)
    out["app"] = app_stream(out["copy-b"]).data
    out["eeprom"] = eeprom(tmp_path_factory.mktemp("unit"), "mine", 1)
    out["cal-a"] = build(out, out["copy-b"], "a", 1)
    return out


def build(chips, base, name, number, backup=None, block=BLOCK, tables=TABLES, start=None):
    return calstore.install(base, chips["app"], block, tables, name, number, backup or chips["eeprom"], start)


def changed(image, *offsets):
    out = bytearray(image)
    for at in offsets:
        out[at] ^= 1
    return bytes(out)


def route(chips, name="cal-a", answer=None, **change):
    fields = {"eeprom_backup": chips["eeprom"], "fwtool_report": None,
              "ask": Typed(noprog.phrase(ladder.BY_NAME[name]) if answer is None else answer)}
    return noprog.Route(**(fields | change))


def installed(book, chips, extra=()):
    """The ledger of a monitor on which everything up to the live menu was seen working."""
    write_ledger(book, *BEFORE_FIRST, e0=chips["stock"])
    led = ledger.load(book)
    rows = [(r, "pass", chips[n]) for n, r in SEEN.items()] + [("E16", "pass", chips["copy-b"])]
    for experiment, outcome, image in [*rows, *extra]:
        led.append(UNIT, {"experiment": experiment, "outcome": outcome, "at": "2026-01-02T00:00:00Z",
                          "session_sha256": "2" * 64, "image_sha256": sha256(image)})


def copy_of(chip, at=A):
    return bytes(chip[at : at + 0x10000])


def write(bridge, way, target, base, session):
    engine(bridge, way).apply(target, base, session)


# -- the image ---------------------------------------------------------------------------------------------------------


def test_the_image_changes_one_copy_and_nothing_else(chips):
    base, image = chips["copy-b"], chips["cal-a"]
    assert builder.changed_sectors(base, image) == (A, *TABLES_A)
    assert base[A : B + 0x10000] == bytes(0x20000), "free flash is zero-filled there"
    data, tables = F.read_image(copy_of(image))
    assert data[64:] == BLOCK[64:] and set(tables) == set(TABLES)
    assert calstore.problem(copy_of(image), chips["app"]) is other_check.problem(copy_of(image)) is None
    assert calstore.unit_problem(copy_of(image), chips["eeprom"]) is None
    assert (calstore.sequence(copy_of(image)), data[20]) == (1, F.START["stock"])
    second = build(chips, image, "b", 2, start="reference")
    assert builder.changed_sectors(image, second) == tuple(s + 0x10000 for s in (A, *TABLES_A))
    assert copy_of(second, B)[20] == F.START["reference"]


def test_the_builder_refuses(chips, tmp_path):
    base = chips["cal-a"]
    for number in (0, 1):  # not newer than copy A: it would lie there unused
        with pytest.raises(calstore.CalibrationError, match="higher number"):
            build(chips, base, "b", number)
    for bad in ({"block": changed(BLOCK, 900)}, {"block": BLOCK[:-1]}, {"tables": {"reference": TABLES["zoned"][:-2]}},
                {"tables": {"pleasing": TABLES["zoned"]}}, {"tables": {"zoned": bytes(29664)}}, {"start": "vivid"},
                {"backup": tmp_path}):
        with pytest.raises(calstore.CalibrationError):
            build(chips, chips["copy-b"], "a", 1, **bad)
    with pytest.raises(calstore.CalibrationError, match="blank already"):
        calstore.erase(chips["copy-b"], "a")


def test_the_command_builds_it_and_shows_no_number_of_the_unit(chips, tmp_path, capsys):
    base, out, block = tmp_path / "base.bin", tmp_path / "cal.bin", tmp_path / "all.hdr2"
    base.write_bytes(chips["copy-b"])
    block.write_bytes(BLOCK)
    args = ["calibration", "--base", str(base), "--copy", "a"]
    fill = [*args, "--block", str(block), "--sequence", "1", *(w for n in TABLES for w in ("--table", f"{n}={DATA / n}.table"))]
    with pytest.raises(SystemExit):  # the backup is asked for
        cli.main([*fill, "--out", str(out)])
    assert cli.main([*fill, "--eeprom-backup", str(chips["eeprom"]), "--out", str(out)]) == 0
    assert out.read_bytes() == chips["cal-a"]
    shown = "".join(capsys.readouterr()).lower()
    for number in struct.unpack_from("<I", chips["cal-a"], A + 52) + struct.unpack_from("<I", chips["cal-a"], A + 12):
        assert not any(text in shown for text in (str(number), f"{number:x}", number.to_bytes(4, "little").hex()))
    gone = tmp_path / "gone.bin"
    assert cli.main(["calibration", "--erase", "--base", str(out), "--copy", "a", "--out", str(gone)]) == 0
    assert gone.read_bytes() == calstore.erase(chips["cal-a"], "a")
    # The dry run judges the change as the write does.
    mixed = tmp_path / "mixed.bin"
    mixed.write_bytes(changed(chips["cal-a"], 0x63000))
    assert cli.main(["flash", "--base", str(base), "--target", str(out)]) == 0
    assert cli.main(["flash", "--base", str(base), "--target", str(mixed)]) == 1


# -- what is a stage ---------------------------------------------------------------------------------------------------


def test_only_a_whole_calibration_alone_is_a_stage(chips):
    base, good = chips["copy-b"], chips["cal-a"]
    view = flashplan.policy_view("dell-up2718q")
    both = bytearray(good)
    both[B : B + 0x10000] = copy_of(build(chips, base, "b", 2), B)
    junk = bytearray(base)
    junk[A : A + 0x1000] = random.Random(3).randbytes(0x1000)
    resealed = bytearray(good)
    resealed[A + 56] = 1  # a reserved byte nothing reads, with a right CRC
    resealed[A + 12 : A + 16] = zlib.crc32(resealed[A + 16 : A + F.LENGTH]).to_bytes(4, "little")
    cases = {"both copies": both, "junk": junk, "a reserved byte": resealed,
             "the block's sector left out": base[:A] + b"\0" * 0x1000 + good[A + 0x1000 :]}
    for name, at in (("the byte before", A - 1), ("the byte after", B), ("a partition", 0x63000), ("boot code", 0x20000),
                     ("the application", 0x1A2000), ("code copy B", 0xA20040), ("the module", layout.MODULE_AREA),
                     ("the block", A + 200), ("its CRC", A + 12), ("the unit", A + 52), ("a table", A + 0x4100),
                     ("the last byte of a table", A + 0x9800 + 22247), ("padding after the block", A + 0xE80),
                     ("padding between the tables", A + 0x9700), ("padding after the tables", A + 0xEF00),
                     ("the place kept for SDR", A + 0x2000), ("the end of the copy", B - 1)):
        cases[name] = changed(good, at)
    for name, image in cases.items():
        image = bytes(image)
        assert ladder.identify(base, image) is None, name
        assert ladder.calibration_problem(base, image), name
        plan = flashplan.usb_plan(base, image, view)
        assert plan["verdict"] == flashplan.V_PROGRAMMER and not plan["calibration"], name
    assert ladder.identify(base, good) is ladder.BY_NAME["cal-a"]
    plan = flashplan.usb_plan(base, good, view)
    assert plan["verdict"] == flashplan.V_PARTITION and plan["calibration"] and plan["write_order"] == [*TABLES_A, A]
    assert not flashplan.usb_plan(base, good[: A + 0x20000], view)["calibration"]


def test_the_order_and_the_menu_under_it(chips):
    good = chips["cal-a"]
    wrong_app = bytearray(good)
    wrong_app[A + 48] ^= 1
    wrong_app[A + 12 : A + 16] = zlib.crc32(wrong_app[A + 16 : A + F.LENGTH]).to_bytes(4, "little")
    assert "another application" in ladder.calibration_problem(chips["copy-b"], bytes(wrong_app))
    for under in ("stock", "clamp", "loader", "manager", "copy-a"):  # no menu there that reads it
        target = bytearray(chips[under])
        target[A:B] = copy_of(good)
        assert ladder.identify(chips[under], bytes(target)) is None, under
        assert ladder.calibration_problem(chips[under], bytes(target)), under
    second = build(chips, good, "b", 2)
    assert ladder.identify(good, second) is ladder.BY_NAME["cal-b"]
    third = build(chips, second, "a", 3)
    assert ladder.identify(second, third) is ladder.BY_NAME["cal-a"]
    lower = bytearray(second)
    lower[B:] = good[B:]
    lower[B : B + 0x10000] = copy_of(good)  # the same sequence as copy A
    assert "higher number" in ladder.calibration_problem(good, bytes(lower))
    zeros = good[:A] + bytes(0x10000) + good[B:]
    assert "erasing it" in ladder.calibration_problem(good, zeros)
    assert ladder.identify(good, calstore.erase(good, "a")) is ladder.BY_NAME["cal-a"]


def test_without_the_policy_entry_nothing_may_be_written_there(tmp_path, book, chips, monkeypatch):
    monkeypatch.setattr(layout, "CALIBRATION_COPIES", ())
    with pytest.raises(calstore.CalibrationError, match="policy"):
        build(chips, chips["copy-b"], "a", 1)
    assert ladder.identify(chips["copy-b"], chips["cal-a"]) is None
    refused(tmp_path, book, chips, "calibration area: the layout policy")
    policy = json.loads(layout.POLICY_FILE.read_text())
    del policy["calibration-copies"]
    view = flashplan.view_of(policy, layout.FLASH_SIZE)
    assert flashplan.usb_plan(chips["copy-b"], chips["cal-a"], view)["verdict"] == flashplan.V_PROGRAMMER


@pytest.mark.parametrize("copies", [
    [("0xA30000", "0xA40000")], [("0xA30000", "0xA50000")], [("0xA40000", "0xA50000"), ("0xA30000", "0xA40000")],
    [("0xA30000", "0xA40000"), ("0xA50000", "0xA60000")]])
def test_the_policy_can_name_exactly_these_two_blocks(copies):
    with pytest.raises(ValueError, match="calibration copies"):
        layout.calibration_copies({"calibration-copies": [{"start": a, "end": b} for a, b in copies]})


# -- written -----------------------------------------------------------------------------------------------------------


def test_it_is_written_tables_first_and_block_last_and_recorded(tmp_path, book, chips):
    installed(book, chips)
    bridge = Real(chips["copy-b"])
    write(bridge, route(chips), chips["cal-a"], chips["copy-b"], tmp_path / "one")
    assert bytes(bridge.memory) == chips["cal-a"]
    assert bridge.erased == [*TABLES_A, A] and not bridge.hazards
    first = [next(i for i, at in enumerate(bridge.programmed) if at // 4096 == s // 4096) for s in (*TABLES_A, A)]
    assert first == sorted(first) and all(A <= at < B for at in bridge.programmed)
    second = build(chips, chips["cal-a"], "b", 2)
    # Not yet recorded as seen working: the next copy waits.
    with pytest.raises(flasher.Refused, match="seen working"):
        write(Real(chips["cal-a"]), route(chips, "cal-b"), second, chips["cal-a"], tmp_path / "early")
    assert confirm("E18", tmp_path / "one") == 1 and confirm("E17", tmp_path / "one") == 0
    write(bridge, route(chips, "cal-b"), second, chips["cal-a"], tmp_path / "two")
    assert bytes(bridge.memory) == second and confirm("E18", tmp_path / "two") == 0
    # New data over a copy in use: its block goes first, so the other copy counts meanwhile.
    bridge.erased.clear()
    third = build(chips, second, "a", 3, start="reference")
    write(bridge, route(chips), third, second, tmp_path / "three")
    assert bytes(bridge.memory) == third
    assert bridge.erased[0] == A == bridge.erased[-1]


def test_it_can_be_erased_before_it_was_seen_working_and_put_back(tmp_path, book, chips):
    installed(book, chips)
    bridge = Real(chips["copy-b"])
    write(bridge, route(chips), chips["cal-a"], chips["copy-b"], tmp_path / "one")
    gone = calstore.erase(chips["cal-a"], "a")
    bridge.erased.clear()
    bridge.programmed.clear()
    write(bridge, route(chips), gone, chips["cal-a"], tmp_path / "erase")
    assert bytes(bridge.memory) == gone and bridge.erased[0] == A and not bridge.programmed
    # The session of the first write brings its own backup back, as every session does.
    bridge = Real(chips["cal-a"])
    engine(bridge, noprog.Route()).restore(tmp_path / "one")
    assert bytes(bridge.memory) == chips["copy-b"] and bridge.erased[0] == A


def refused(tmp_path, book, chips, match, target=None, base=None, way=None, extra=(), chip=None):
    base = chips["copy-b"] if base is None else base
    installed(book, chips, extra)
    bridge = Real(chip or base)
    with pytest.raises(flasher.Refused, match=steps.plain(match)):
        write(bridge, way or route(chips), target or chips["cal-a"], base, tmp_path / "refused")
    assert not bridge.erased and not bridge.programmed and not (tmp_path / "refused").exists()


def test_refusals_before_anything_is_written(tmp_path, book, chips):
    other = eeprom(tmp_path, "other", 2)
    refused(tmp_path, book, chips, "another monitor", way=route(chips, eeprom_backup=other))
    refused(tmp_path, book, chips, "EEPROM|eeprom", way=route(chips, eeprom_backup=None))
    refused(tmp_path, book, chips, "not the sentence", way=route(chips, answer=noprog.phrase(ladder.BY_NAME["copy-b"])))
    refused(tmp_path, book, chips, "not the sentence", way=route(chips, answer="yes"))
    for missing in ("E20", "E11", "E12", "E14", "E15", "E16"):
        refused(tmp_path, book, chips, f"no record of {missing}|seen working",
                extra=[(missing, "fail", chips["copy-b"])])
    refused(tmp_path, book, chips, "seen working", base=changed(chips["copy-b"], 0x300000),
            target=changed(chips["cal-a"], 0x300000))
    refused(tmp_path, book, chips, "differs from --base", chip=changed(chips["copy-b"], 0x63000))
    for at in (0x300000, A + 0x4100, B):
        refused(tmp_path, book, chips, "calibration area", target=changed(chips["cal-a"], at))
    refused(tmp_path, book, chips, "cannot be read", target=changed(chips["cal-a"], 0x63000))  # an earlier guard
    # Not on the programmer route either: without the option E10 is asked for, and the content is judged all the same.
    installed(book, chips)
    with pytest.raises(flasher.Refused, match="no record of programmer-proven"):
        write(Real(chips["copy-b"]), None, chips["cal-a"], chips["copy-b"], tmp_path / "x")
    with pytest.raises(flasher.Refused, match="calibration area"):
        write(Real(chips["copy-b"]), None, changed(chips["cal-a"], A + 200), chips["copy-b"], tmp_path / "x")
    needs = gate.required((A, *TABLES_A), chips["copy-b"], chips["cal-a"])
    assert {"E10", "E11", "E12"} <= set(needs)


# -- stopped -----------------------------------------------------------------------------------------------------------


def operations(chips, tmp_path, book, base, target, name):
    """Where the erases of a whole write come in the count of erases and programs."""
    installed(book, chips, [("E17", "pass", base)])
    bridge = Real(base)
    write(bridge, route(chips), target, base, tmp_path / name)
    return [i + 1 for i, (kind, _, _) in enumerate(bridge.op_times) if kind == "erase"], bridge.operations


def cuts(erases, last):
    """In every erase, at the first and a middle byte after it, at the last byte before the next one, and the very last."""
    spots = set()
    for at, end in zip(erases, [*erases[1:], last + 1], strict=True):
        spots |= {at, min(at + 1, end - 1), (at + end) // 2, end - 1}
    return sorted(spots)


@pytest.mark.parametrize("over", ["zeros", "an older one"])
def test_a_cut_at_any_step_never_leaves_a_copy_that_counts_and_is_not_whole(tmp_path, book, chips, over):
    base, target = chips["copy-b"], chips["cal-a"]
    if over != "zeros":  # copy B stays in use while copy A is written again with other tables
        base = build(chips, build(chips, base, "a", 1, tables={"reference": TABLES["zoned"]}), "b", 2)
        target = build(chips, base, "a", 3)
    erases, last = operations(chips, tmp_path, book, base, target, "whole")
    assert len(erases) >= 12
    for n, at in enumerate(cuts(erases, last)):
        installed(book, chips, [("E17", "pass", base)])
        bridge = Real(base, Faults(power_loss_at=at))
        session = tmp_path / f"cut{n}"
        with pytest.raises(PowerLost):
            write(bridge, route(chips), target, base, session)
        held = copy_of(bridge.memory)
        # Old and whole (nothing began), new and whole (only the check was missing), or no calibration at all.
        whole = held in (copy_of(base), copy_of(target))
        assert whole or calstore.sequence(held) is None, f"operation {at}"
        assert bytes(bridge.memory[:A]) == base[:A] and bytes(bridge.memory[B:]) == base[B:], f"operation {at}"
        bridge.reconnect()
        finish, wanted = (("resume", target), ("restore", base))[n % 2]
        getattr(engine(bridge, noprog.Route()), finish)(session)
        assert bytes(bridge.memory) == wanted, f"{finish} after operation {at}"
        for path in session.glob("*.bin"):
            path.unlink()


def test_a_wrong_read_back_is_not_taken_for_good(tmp_path, book, chips):
    base, target = chips["copy-b"], chips["cal-a"]
    installed(book, chips)
    once = Real(base, Faults(corrupt_program={TABLES_A[2] + 5: 1}))
    write(once, route(chips), target, base, tmp_path / "once")
    assert bytes(once.memory) == target, "written again after the comparison failed"
    installed(book, chips)
    always = Real(base, Faults(corrupt_program={TABLES_A[2] + 5: 1000}))
    with pytest.raises(flasher.WriteFailed, match="failed 3 times"):
        write(always, route(chips), target, base, tmp_path / "always")
    assert calstore.sequence(copy_of(always.memory)) is None, "the block was never written"
    assert A not in always.erased


def test_the_hdmi_writer_goes_back_to_stock_from_a_stored_calibration(tmp_path, chips, capsys):
    good = tmp_path / "E0.bin"
    good.write_bytes(chips["stock"])
    half = bytearray(chips["cal-a"])
    half[A : A + 0x1000] = b"\xff" * 0x1000  # stopped before the block, in the middle of a table
    half[A + 0x9000 : A + 0xF000] = b"\xff" * 0x800 + bytes(0x5800)
    for chip in (chips["cal-a"], bytes(half)):
        device = held(chip)
        assert run(good, device, "--write", "--held") == 0, capsys.readouterr().out[-2000:]
        assert device.memory == chips["stock"] and device.resets == 1


def test_a_later_menu_can_be_written_over_it(book, chips):
    """The image with the calibration, once seen working, is a base for the next menu build in copy A."""
    target = code(chips["cal-a"], LIVE, "a", 3)
    stage = ladder.identify(chips["cal-a"], target)
    assert stage is ladder.BY_NAME["copy-a"]
    installed(book, chips)
    assert noprog.ledger_problems(UNIT, chips["cal-a"], target, stage)
    installed(book, chips, [("E17", "pass", chips["cal-a"])])
    assert not noprog.ledger_problems(UNIT, chips["cal-a"], target, stage)


# -- the same rules as the monitor's own code --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    try:
        return fake.build(tmp_path_factory.mktemp("store"))
    except FileNotFoundError as e:  # the menu's C files
        pytest.skip(str(e))


def test_the_checks_agree_with_the_firmwares_own(lib):
    """keep.c and store.c built for this machine, whose made-up stock table stands in for the application's."""
    from liveloop.link import Link

    stock = fake.made_up_identity()
    unit = zlib.crc32(b"\xff" * 0xF8A)
    lift = {"small": 0x400, "at the limit": 0x3200, "one step past it": 0x3210, "far": 0x5000}
    for name, by in lift.items():
        words = [[min(0xFFF0, y + by) if y and i == 2000 else y, cb, cr] for i, (y, cb, cr) in enumerate(stock)]
        packed = F.pack_table(cube.to_bytes(words), stock) if name in ("small", "at the limit") else raw_pack(words, stock)
        tables = {"reference": packed}
        copy = F.image(F.with_tables(F.with_sequence(F.block({}), 1), tables, unit), tables)
        link = Link(fake.Monitor(lib, flash=(copy, b"")).arm(), sleep=lambda s: None)
        taken = cube.Cube(link).stored().state.startswith("held")
        assert F.table_good(packed, stock) == taken == (name in ("small", "at the limit")), name
    good = F.image(F.with_tables(F.with_sequence(F.block({}), 1), tables, unit), tables)
    for at in (0, 4, 12, 100, F.LENGTH - 1):
        bad = changed(good, at)
        assert calstore.sequence(bad) is None and fake.Monitor(lib, flash=(bad, b"")).block() == b""
    for a, b in ((1, 2), (2, 1), (0xFFFFFFFF, 0), (0, 0xFFFFFFFF), (5, 5)):
        one, two = (F.image(F.with_sequence(F.block({}), n), {}) for n in (a, b))
        used = fake.Monitor(lib, flash=(one, two)).block()
        assert used == (two if calstore.newer(b, a) else one)[: F.LENGTH]


def raw_pack(words, stock) -> bytes:
    """The packing without the packer's own refusal."""
    steps = [(w - s) >> 4 & 0xFFF for new, old in zip(words, stock, strict=True) for w, s in zip(new, old, strict=True)]
    return b"".join(bytes([a & 255, a >> 8 | (b & 15) << 4, b >> 4]) for a, b in zip(steps[::2], steps[1::2], strict=True))


def test_the_records_of_the_two_copies():
    assert ladder.BY_NAME["cal-a"].record == "E17"
    assert ladder.records_before(ladder.BY_NAME["cal-a"])[-1] == "E16"
    assert "E17" not in ladder.records_before(ladder.BY_NAME["cal-b"])  # either copy can be the first
    assert {"E17", "E18"}.isdisjoint(gate.ORDER)
