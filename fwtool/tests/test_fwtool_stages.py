"""The stages of the test ladder: what each record allows, and every refusal. Fake chips only.

The clamp of these tests is a synthetic one with the shape of the real patches (two same-length
changes of the application), put in place of stages.CLAMP_PATCHES."""

import hashlib
import json
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import privatedir
from fwtool import steps
from fwtool import builder, cli, flasher, gate, layout, ledger, module, record, slots, stages
from fwtool.fake import FakeBridge, Faults, PowerLost
from fwtool.firmware import app_stream, sha256
from fwtool.manifest import PatchSet
from test_fwtool import BASE, PREFIX, RESOURCE, patched
from test_fwtool_ledger_gate import JEDEC, UNIT, Real, engine, held, rec, reads, untouched, write_ledger

STAGE1 = ("E0", "E1", "E2", "E10")
STAGE2 = (*STAGE1, "E11")
STAGE3 = (*STAGE2, "E12")
AT = ((100, 5), (5000, 40))  # where the synthetic clamp sits


def _edited(spans, base=BASE, target="app") -> bytes:
    content = app_stream(base).data if target == "app" else base[PREFIX : PREFIX + layout.PREFIX_LENGTH]
    patches = [{"target": target, "offset": at, "expected": content[at : at + n],
                "replacement": bytes(b ^ 0x55 for b in content[at : at + n]), "note": "t"} for at, n in spans]
    return builder.build(base, PatchSet(name="t", description="t", base_sha256=sha256(base), patches=patches))[0]


CLAMP = _edited(AT)
OTHER = patched("app", offset=9000)
CLAMP_AND_OTHER = _edited((*AT, (9000, 4)))
HALF_CLAMP = _edited(AT[:1])
LOADER = _edited(((0x300, 8),), target="prefix")
CLAMP_SECTORS = frozenset(builder.changed_sectors(BASE, CLAMP))


def _module_image(base=BASE, magic=module.MAGIC) -> bytes:
    image = bytearray(base)
    image[layout.MODULE_AREA : layout.MODULE_AREA + 4] = magic
    return bytes(image)


@pytest.fixture(autouse=True)
def book(tmp_path, monkeypatch):
    directory = privatedir.records(tmp_path, monkeypatch, UNIT)
    return directory


@pytest.fixture(autouse=True)
def synthetic_stages(monkeypatch, tmp_path):
    plain, clamped = app_stream(BASE).data, app_stream(CLAMP).data
    digest = lambda data: hashlib.sha256(data).hexdigest()[:16]  # noqa: E731
    monkeypatch.setattr(stages, "CLAMP_PATCHES",
                        tuple((at, n, digest(plain[at : at + n]), digest(clamped[at : at + n])) for at, n in AT))
    monkeypatch.setattr(stages, "CLAMP_SECTORS", CLAMP_SECTORS)
    manifest = tmp_path / "loader.json"
    manifest.write_text(_manifest_json())
    monkeypatch.setattr(stages, "LOADER_MANIFEST", manifest)


def _manifest_json() -> str:
    old, new = BASE[PREFIX + 0x300 : PREFIX + 0x308], LOADER[PREFIX + 0x300 : PREFIX + 0x308]
    return ('{"name": "safe-loader", "description": "t", "base_sha256": "%s", "patches": [{"target": "prefix", '
            '"offset": 768, "expected": "%s", "replacement": "%s", "note": "t"}]}' % (sha256(BASE), old.hex(), new.hex()))


def needs(before, after, **kw):
    return gate.required(builder.changed_sectors(before, after), before, after, **kw)


def refused(tmp_path, held_records, target, missing, base=BASE, **kw):
    """Refused for exactly `missing`, before anything is sent, with no session left."""
    write_ledger(tmp_path / "private" / UNIT / "records", *held_records, **kw)
    bridge = Real(base)
    with pytest.raises(flasher.Refused, match=f"no record of {steps.plain(missing)} for"):
        engine(bridge).apply(target, base, tmp_path / "refused", allow_boot_critical=True)
    assert untouched(bridge) and not (tmp_path / "refused").exists()


def allowed(tmp_path, held_records, target, base=BASE, name="ok"):
    write_ledger(tmp_path / "private" / UNIT / "records", *held_records)
    bridge = Real(base)
    engine(bridge).apply(target, base, tmp_path / name, allow_boot_critical=True)
    assert bytes(bridge.memory) == target
    return bridge


# -- what the bytes ask for ------------------------------------------------------------------------


def test_the_stage_of_a_change_comes_from_its_bytes():
    assert needs(BASE, CLAMP) == needs(CLAMP, BASE) == STAGE1
    for other in (OTHER, CLAMP_AND_OTHER, HALF_CLAMP, LOADER):
        assert needs(BASE, other) == STAGE2, builder.changed_sectors(BASE, other)
    assert needs(BASE, RESOURCE) == STAGE1  # a data partition: a cut there can stop the boot
    assert needs(BASE, _module_image()) == STAGE3
    assert needs(_module_image(), BASE) == ("E0", "E1", "E2")  # removal
    assert needs(BASE, _module_image(magic=module.MAGIC[:3] + b"@")) == ("E0", "E1", "E2")  # disarmed
    assert gate.required([gate.SCRATCH_SECTOR], BASE, BASE) == ("E0", "E1")
    assert gate.required([gate.TRAILER_SECTOR], BASE, BASE) == gate.ALL_WRITES
    assert gate.required([gate.DESCRIPTOR_SECTOR], BASE, BASE) == gate.ALL_WRITES
    assert gate.required([0x1A2000], BASE, BASE, commit=True) == gate.ALL_WRITES
    assert gate.required([0x33000], BASE[:100], BASE[:100]) == gate.ORDER  # unreadable: everything


def test_every_boot_checked_write_needs_recovery():
    for after in (CLAMP, OTHER, LOADER):
        for rollback in (False, True):
            assert "E10" in needs(BASE, after, rollback=rollback)


def test_an_armed_second_slot_is_boot_checked():
    armed = bytearray(BASE)
    struct.pack_into("<I", armed, layout.DESCRIPTOR + 0x18, slots.SLOT_DESCRIPTOR)
    assert gate.required([0x300000], BASE, BASE) == ("E0", "E1", "E2")
    assert gate.required([0x300000], bytes(armed), bytes(armed)) == STAGE2


def test_stage_1_is_only_the_clamp(monkeypatch):
    sectors = builder.changed_sectors(BASE, CLAMP)
    assert stages.is_clamp_change(BASE, CLAMP, sectors, forward_only=True)
    assert not stages.is_clamp_change(CLAMP, BASE, sectors, forward_only=True)
    assert not stages.is_clamp_change(BASE, CLAMP, [])
    assert not stages.is_clamp_change(BASE, CLAMP, [*sectors, 0x1A2000])
    assert not stages.is_clamp_change(BASE, BASE, sectors)
    assert not stages.is_clamp_change(b"", CLAMP, sectors)
    touched = bytearray(CLAMP)
    touched[PREFIX + 0x200] ^= 1  # the prefix, outside the CRC bytes
    monkeypatch.setattr(stages, "CLAMP_SECTORS", CLAMP_SECTORS | {PREFIX + 0x200 & ~0xFFF})
    assert not stages.is_clamp_change(BASE, bytes(touched), sectors)


def test_the_pinned_clamp_is_the_committed_manifest(monkeypatch):
    monkeypatch.undo()
    patches = PatchSet.load(stages.LOADER_MANIFEST.with_name("clamp_record_select.json")).patches
    assert stages.CLAMP_PATCHES == tuple(
        (p.offset, len(p.replacement), p.expected_sha256_16, hashlib.sha256(p.replacement).hexdigest()[:16])
        for p in patches)
    assert stages.CLAMP_SECTORS == {0x33000, 0x63000, 0xC9000}
    assert gate.PROGRAMMER_PATTERN != bytes(range(256)) * 16


# -- what each set of records allows, on a fake chip ------------------------------------------------


@pytest.mark.parametrize(("records", "target", "missing"), [
    (("E0", "E1", "E2"), CLAMP, "E10"),
    (("E0", "E1", "E2", "E3", "E5"), CLAMP, "E10"),
    (("E0", "E1", "E2"), RESOURCE, "E10"),
    (STAGE1, OTHER, "E11"),
    (STAGE1, CLAMP_AND_OTHER, "E11"),
    (STAGE1, HALF_CLAMP, "E11"),
    (STAGE1, LOADER, "E11"),
    ((*STAGE1, "E3", "E5"), LOADER, "E11"),
    (("E0", "E1", "E2"), _module_image(), "E10, E11, E12"),
    (STAGE2, _module_image(), "E12"),
])
def test_refusals(tmp_path, records, target, missing):
    refused(tmp_path, records, target, missing)


@pytest.mark.parametrize(("records", "target"), [(STAGE1, CLAMP), (STAGE2, LOADER), (STAGE2, OTHER),
                                                 (STAGE3, _module_image())])
def test_with_the_records_of_its_stage_a_write_goes_through(tmp_path, records, target):
    allowed(tmp_path, records, target)


def test_a_failed_recovery_record_closes_everything_again(tmp_path):
    refused(tmp_path, STAGE1, CLAMP, "E10", extra=[("E10", "fail")])


def test_the_chip_not_the_images_given_decides(tmp_path):
    """The images say clamp; the chip differs from them elsewhere, so the plan is more than the clamp."""
    write_ledger(tmp_path / "private" / UNIT / "records", *STAGE1)
    bridge = Real(OTHER)
    with pytest.raises(flasher.Refused, match="no record of clamp-works"):
        engine(bridge).apply(CLAMP, BASE, tmp_path / "s", allow_boot_critical=True)
    assert not bridge.erased and not bridge.programmed and not (tmp_path / "s").exists()


def test_the_clamp_can_be_taken_back_by_flash_and_by_restore(tmp_path):
    allowed(tmp_path, STAGE1, BASE, base=CLAMP, name="back")
    bridge = allowed(tmp_path, STAGE1, CLAMP, name="on")
    engine(bridge).restore(tmp_path / "on")
    assert bytes(bridge.memory) == BASE


def test_restore_does_not_wait_for_a_confirmation(tmp_path):
    bridge = allowed(tmp_path, STAGE2, OTHER)
    write_ledger(tmp_path / "private" / UNIT / "records", *STAGE1)  # as if E11 had been withdrawn
    engine(bridge).restore(tmp_path / "ok")
    assert bytes(bridge.memory) == BASE


def test_restore_still_needs_recovery(tmp_path):
    bridge = allowed(tmp_path, STAGE1, CLAMP)
    write_ledger(tmp_path / "private" / UNIT / "records", "E0", "E1", "E2")
    operations = bridge.operations
    with pytest.raises(flasher.Refused, match="no record of programmer-proven"):
        engine(bridge).restore(tmp_path / "ok")
    assert bridge.operations == operations


@pytest.mark.parametrize("finish", ["resume", "restore"])
def test_an_interrupted_clamp_write_is_finished_with_the_stage_1_records(tmp_path, finish):
    write_ledger(tmp_path / "private" / UNIT / "records", *STAGE1)
    bridge = Real(BASE, Faults(power_loss_at=2))
    with pytest.raises(PowerLost):
        engine(bridge).apply(CLAMP, BASE, tmp_path / "s", allow_boot_critical=True)
    bridge.reconnect()
    getattr(engine(bridge), finish)(tmp_path / "s")
    assert bytes(bridge.memory) == (CLAMP if finish == "resume" else BASE)


def test_the_command_line_refuses_before_opening_a_device(tmp_path):
    """conftest makes any HID access fail the test."""
    write_ledger(tmp_path / "private" / UNIT / "records", "E0", "E1", "E2")
    for name, data in (("base", BASE), ("target", CLAMP)):
        (tmp_path / name).write_bytes(data)
    argv = ["flash", "--base", str(tmp_path / "base"), "--target", str(tmp_path / "target")]
    assert cli.main(argv) == 0  # the dry run says what is needed and opens nothing
    assert cli.main(["scratch", "--base", str(tmp_path / "base"), "--out", str(tmp_path / "p"), "--programmer"]) == 0
    assert (tmp_path / "p").read_bytes()[gate.SCRATCH_SECTOR :][: layout.SECTOR] == gate.PROGRAMMER_PATTERN
    with pytest.raises(SystemExit):
        cli.main([*argv, "--programmer"])


def _records_with_e0_of(tmp_path, original, *experiments):
    write_ledger(tmp_path / "private" / UNIT / "records", *experiments)
    path = tmp_path / "private" / UNIT / "records" / ledger.FILE_NAME
    doc = json.loads(path.read_text())
    next(r for r in doc["units"][0]["records"] if r["experiment"] == "E0")["image_sha256"] = sha256(original)
    path.write_text(json.dumps(doc))


@pytest.mark.parametrize("broken", [OTHER, LOADER, CLAMP_AND_OTHER])
def test_the_chip_of_e0_can_be_put_back_without_a_confirmation(tmp_path, broken):
    """A repair, or a lost session: `flash` towards what E0 read. Recovery is still needed."""
    _records_with_e0_of(tmp_path, BASE, "E0", "E1", "E2")
    bridge = Real(broken)
    with pytest.raises(flasher.Refused, match="no record of programmer-proven for"):
        engine(bridge).apply(BASE, BASE, tmp_path / "no", allow_boot_critical=True)
    assert not bridge.erased and not bridge.programmed
    _records_with_e0_of(tmp_path, BASE, *STAGE1)
    engine(bridge).apply(BASE, BASE, tmp_path / "s", allow_boot_critical=True)
    assert bytes(bridge.memory) == BASE


def test_another_image_is_not_a_way_back(tmp_path):
    _records_with_e0_of(tmp_path, BASE, *STAGE1)
    bridge = Real(BASE)
    with pytest.raises(flasher.Refused, match="no record of clamp-works for"):
        engine(bridge).apply(OTHER, BASE, tmp_path / "s", allow_boot_critical=True)
    assert untouched(bridge)


# -- recording E10, E11, E12 ------------------------------------------------------------------------


def programmer_reads(tmp_path, first=BASE, second=None, written=None, restored=None, pattern=gate.PROGRAMMER_PATTERN):
    if written is None:
        written = bytearray(first)
        written[gate.SCRATCH_SECTOR : gate.SCRATCH_SECTOR + layout.SECTOR] = pattern
    out = []
    for name, data in (("p1", first), ("p2", second or first), ("w", written), ("r", restored or first)):
        (tmp_path / name).write_bytes(data)
        out += ["--dump", tmp_path / name]
    return out


def e0(tmp_path):
    assert rec("E0", "--jedec", JEDEC, *reads(tmp_path), "--outcome", "pass", "--append") == 0


E10 = ["E10", "--outcome", "pass", "--append"]


def test_recovery_is_recorded_from_programmer_reads(tmp_path, book):
    e0(tmp_path)
    assert rec(*E10, *programmer_reads(tmp_path)) == 0
    assert held(book)[-1] == ("E10", "pass")


def test_recovery_refusals(tmp_path, book):
    assert rec(*E10, *programmer_reads(tmp_path)) == 1  # no E0, so no unit
    e0(tmp_path)
    stray = bytearray(BASE)
    stray[gate.SCRATCH_SECTOR : gate.SCRATCH_SECTOR + layout.SECTOR] = gate.PROGRAMMER_PATTERN
    stray[0x33000] ^= 1
    cases = {
        "reads differ": {"second": RESOURCE},
        "not restored": {"restored": RESOURCE},
        "nothing written": {"written": BASE},
        "erased only": {"pattern": b"\xff" * layout.SECTOR},
        "the USB scratch content": {"pattern": bytes(range(256)) * 16},
        "another sector too": {"written": bytes(stray)},
        "not the chip of E0": {"first": RESOURCE},
        "short": {"first": BASE[:0x20000], "written": BASE[:0x20000]},
    }
    before = (book / ledger.FILE_NAME).read_bytes()
    for name, kw in cases.items():
        assert rec(*E10, *programmer_reads(tmp_path, **kw)) == 1, name
    good = programmer_reads(tmp_path)
    assert rec(*E10, *good[:4]) == 1  # two files
    assert rec(*E10, *good[:6], "--dump", tmp_path / "p1") == 1  # the same file twice
    assert rec(*E10, *good, "--session", tmp_path) == 1
    assert (book / ledger.FILE_NAME).read_bytes() == before


def test_recovery_refuses_holed_reads(tmp_path, book):
    from fwtool.dell_dump import HOLES

    holed = bytearray(BASE)
    start, end = HOLES[0]
    holed[start:end] = b"\xff" * (end - start)
    write_ledger(book, "E0")
    assert rec(*E10, *programmer_reads(tmp_path, first=bytes(holed))) == 1


def test_the_stages_recorded_in_order(tmp_path, book):
    write_ledger(book, *STAGE1)
    engine(Real(BASE)).apply(CLAMP, BASE, tmp_path / "c", allow_boot_critical=True)
    write_ledger(book, "E0", "E1", "E2")
    assert rec("E11", "--session", tmp_path / "c", "--outcome", "pass", "--append") == 1  # E10 first
    write_ledger(book, *STAGE1)
    assert rec("E12", "--session", tmp_path / "c", "--outcome", "pass", "--append") == 1  # E11 first
    assert rec("E11", "--session", tmp_path / "c", "--outcome", "pass", "--append") == 0
    engine(Real(BASE)).apply(LOADER, BASE, tmp_path / "l", allow_boot_critical=True)
    assert rec("E11", "--session", tmp_path / "l", "--outcome", "pass", "--append") == 1
    assert rec("E12", "--session", tmp_path / "l", "--outcome", "pass", "--append") == 0
    assert held(book)[-2:] == [("E11", "pass"), ("E12", "pass")]
    allowed(tmp_path, STAGE3, _module_image())


@pytest.mark.parametrize(("experiment", "target"), [("E11", OTHER), ("E11", HALF_CLAMP), ("E11", RESOURCE),
                                                    ("E12", CLAMP), ("E12", OTHER)])
def test_a_session_of_something_else_confirms_nothing(tmp_path, book, experiment, target):
    allowed(tmp_path, STAGE2, target, name="s")
    before = (book / ledger.FILE_NAME).read_bytes()
    assert rec(experiment, "--session", tmp_path / "s", "--outcome", "pass", "--append") == 1
    assert (book / ledger.FILE_NAME).read_bytes() == before


def test_a_restored_cut_or_simulated_session_confirms_nothing(tmp_path, book):
    bridge = allowed(tmp_path, STAGE1, CLAMP, name="restored")
    engine(bridge).restore(tmp_path / "restored")
    engine(FakeBridge(BASE)).apply(CLAMP, BASE, tmp_path / "sim", allow_boot_critical=True)
    cut = Real(BASE, Faults(power_loss_at=2))
    with pytest.raises(PowerLost):
        engine(cut).apply(CLAMP, BASE, tmp_path / "cut", allow_boot_critical=True)
    engine(Real(CLAMP)).apply(BASE, CLAMP, tmp_path / "removal", allow_boot_critical=True)
    for name in ("restored", "sim", "cut", "removal"):
        assert rec("E11", "--session", tmp_path / name, "--outcome", "pass", "--append") == 1, name
    assert not any(e == "E11" for e, _ in held(book))
    args = record.parser().parse_args(["E11", "--unit", UNIT, "--outcome", "fail", "--session",
                                       str(tmp_path / "cut"), "--append"])
    record.add(args)  # a failure can always be recorded
