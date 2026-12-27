"""Recovery plan step 9: `flash --base D --target D --boot-critical` over a damaged chip repairs it, and only
when D is byte for byte the unit's E0 read. Synthetic image, fake chip only; `Real` looks like a monitor."""
# ruff: noqa: F811  (`book` is a fixture imported from the ledger gate tests)

import json
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fwtool import steps
from fwtool import cli, flasher, gate, holes, layout, loader_emu, private
from fwtool.builder import changed_sectors
from fwtool.fake import FakeBridge, Faults, PowerLost
from fwtool.firmware import sha256
from fwtool.journal import Journal
from test_fwtool_identity_rewrite import image, monitor, rehearsal_report, review
from test_fwtool_ledger_gate import UNIT, Real, book, engine, untouched, write_ledger  # noqa: F401

RECORDS = ("E0", "E1", "E2", "E10")
APP = 0x30080 + 0x3800 + 100  # inside the boot-checked application
APP_SECTOR = layout.sector_of(APP)


def e0(book, records=RECORDS, read=None, extra=()):
    """The ledger of a unit whose E0 read `read`."""
    write_ledger(book, *records, extra=extra)
    path = book / "ledger.json"
    doc = json.loads(path.read_text())
    for r in doc["units"][0]["records"]:
        if r["experiment"] == "E0":
            r["image_sha256"] = sha256(read or image())
    path.write_text(json.dumps(doc))


def damaged(*spots, base=None) -> bytes:
    chip = bytearray(base or image())
    for at in spots:
        chip[at] ^= 1
    return bytes(chip)


def apply(bridge, tmp_path, name="s", **kw):
    kw.setdefault("allow_boot_critical", True)
    kw.setdefault("review", review(tmp_path))
    target = kw.pop("target", image())
    return engine(bridge).apply(target, kw.pop("base", target), tmp_path / name, **kw)


def not_written(bridge) -> bool:
    return not bridge.erased and not bridge.programmed


def test_the_damaged_chip_does_not_boot():
    with pytest.raises(loader_emu.WouldNotBoot):
        loader_emu.boot(damaged(APP))


def command(tmp_path, *extra) -> list[str]:
    base = tmp_path / "D.bin"
    base.write_bytes(image())
    return ["flash", "--base", str(base), "--target", str(base), "--session", "s", "--unit", UNIT,
            "--write", "--preflight-report", str(rehearsal_report(tmp_path)), *extra]


def test_the_command_repairs(tmp_path, book, monkeypatch):
    e0(book)
    bridge = Real(damaged(APP, 0x1A2000))  # a boot-checked sector and a partition one
    monitor(monkeypatch, bridge)
    assert cli.main(command(tmp_path, "--boot-critical")) == 0
    assert bytes(bridge.memory) == image()
    assert sorted(set(bridge.erased)) == [APP_SECTOR, 0x1A2000]
    session = private.of(UNIT).sessions / "s"  # made there and nowhere else
    journal = Journal.load(session)
    assert journal.complete and journal.plan == [0x1A2000, APP_SECTOR]  # boot-checked last
    assert (session / "backup.bin").read_bytes() == damaged(APP, 0x1A2000)


def test_the_command_repairs_without_halting(tmp_path, book, monkeypatch):
    e0(book)
    bridge = Real(damaged(APP))
    monitor(monkeypatch, bridge)
    assert cli.main(command(tmp_path, "--boot-critical", "--no-halt")) == 0
    assert bytes(bridge.memory) == image()


def test_without_boot_critical_nothing_is_written(tmp_path, book, monkeypatch):
    """The rehearsal command (E1) never writes, whatever the chip holds."""
    e0(book)
    for spot in (APP, 0x1A2000):
        bridge = Real(damaged(spot))
        with pytest.raises(flasher.Refused, match="--boot-critical|boot-checked"):
            apply(bridge, tmp_path, f"s{spot}", allow_boot_critical=False)
        assert not_written(bridge)


@pytest.mark.parametrize("read", [damaged(0x1A2000), damaged(APP)])
def test_an_image_that_is_not_the_e0_read_is_refused_whatever_its_name(tmp_path, book, read):
    e0(book, read=read)
    bridge = Real(damaged(APP))
    with pytest.raises(flasher.Refused, match="clamp-works"):  # no rollback: it counts as any boot-checked write
        apply(bridge, tmp_path)
    e0(book, records=(*RECORDS, "E11"), read=read)  # and with every record the report still refuses it
    with pytest.raises(flasher.Refused, match="latest two reads"):
        apply(bridge, tmp_path, "s2")
    assert not_written(bridge)


def test_only_the_latest_e0_counts(tmp_path, book):
    e0(book, records=(*RECORDS, "E11", "E0"), read=damaged(0x1A2000))  # both E0 records now name another read
    bridge = Real(damaged(APP))
    with pytest.raises(flasher.Refused, match="latest two reads"):
        apply(bridge, tmp_path)
    assert not_written(bridge)


def test_an_e0_record_without_a_hash_or_that_failed_is_refused(tmp_path, book):
    write_ledger(book, *RECORDS, "E11")  # no image_sha256 of this image
    bridge = Real(damaged(APP))
    with pytest.raises(flasher.Refused, match="latest two reads"):
        apply(bridge, tmp_path)
    e0(book, records=(*RECORDS, "E11"), extra=[("E0", "fail")])
    with pytest.raises(flasher.Refused, match="two-reads"):
        apply(bridge, tmp_path, "s2")
    assert not_written(bridge)


@pytest.mark.parametrize("missing", RECORDS)
def test_the_repair_needs_its_ladder_records(tmp_path, book, missing):
    e0(book, records=tuple(r for r in RECORDS if r != missing))
    bridge = Real(damaged(APP))
    with pytest.raises(flasher.Refused, match=steps.plain(missing)):
        apply(bridge, tmp_path)
    assert not_written(bridge) and not (tmp_path / "s").exists()


def test_slot_commit_and_a_missing_unit_refuse(tmp_path, book):
    e0(book)
    bridge = Real(damaged(APP))
    with pytest.raises(flasher.Refused):
        apply(bridge, tmp_path, commit_sectors=(0x2D2000,))
    with pytest.raises(flasher.Refused, match="--unit"):
        engine(bridge, None).apply(image(), image(), tmp_path / "s2", allow_boot_critical=True, review=review(tmp_path))
    assert not_written(bridge)


def test_a_report_of_other_images_is_still_refused(tmp_path, book):
    e0(book)
    bridge = Real(damaged(APP))
    with pytest.raises(flasher.Refused, match="different base image"):
        apply(bridge, tmp_path, review=review(tmp_path, inputs={"base": {"sha256": "0" * 64},
                                                               "target": {"sha256": "0" * 64}}))
    assert untouched(bridge)


@pytest.mark.parametrize(("start", "end"), holes.BLANKED)
def test_a_blank_image_is_refused_before_the_chip_is_touched(tmp_path, book, start, end):
    holed = image()[:start] + b"\xff" * (end - start) + image()[end:]
    e0(book, read=holed)
    bridge = Real(damaged(APP))
    with pytest.raises(flasher.Refused, match="holed"):
        apply(bridge, tmp_path, target=holed)
    assert untouched(bridge) and not (tmp_path / "s").exists()


# Boot code, descriptor, both PM banks, Secure R2 (first sector: it also holds the application's end on the
# Dell; an inner one), partition 0109's end, the trailer.
FORBIDDEN = [0x0, 0x10000, 0x12000, 0x22000, 0x15E000, 0x160000, 0x17E000, 0x2C2000, 0x2C3000]


@pytest.mark.parametrize("sector", FORBIDDEN)
def test_damage_in_a_forbidden_sector_refuses_the_whole_repair(tmp_path, book, sector):
    e0(book, records=(*RECORDS, "E3", "E5"))
    chip = damaged(APP, sector + 0x600)
    bridge = Real(chip)
    with pytest.raises(flasher.Refused):
        apply(bridge, tmp_path)
    assert not_written(bridge) and bytes(bridge.memory) == chip and not (tmp_path / "s").exists()


def test_the_flash_ranges_of_the_hdcp_data_are_all_closed_to_the_repair():
    doc = json.loads((Path(__file__).parents[2] / "mstarfw/src/mstarfw/data/protected_domains/dell-up2718q.json")
                     .read_text())
    ranges = [r for im in doc["images"] for r in im.get("ranges", []) if r["domain"] == "hdcp" and r["space"] == "flash"]
    assert ranges
    for r in ranges:
        for sector in range(layout.sector_of(int(r["start"], 16)), int(r["end"], 16), layout.SECTOR):
            assert layout.protected_reason(sector), hex(sector)


# -- power cuts ----------------------------------------------------------------------------------------

SPOTS = (APP, APP + layout.SECTOR, 0x1A2000)


@lru_cache(maxsize=1)
def operations() -> int:
    bridge = FakeBridge(damaged(*SPOTS))
    with tempfile.TemporaryDirectory() as tmp:
        engine(bridge).apply(image(), image(), Path(tmp) / "s", allow_boot_critical=True)
    return bridge.operations


# Every erase, and the first, a middle and the last program of each sector.
def cut_points() -> list[int]:
    per = operations() // len(SPOTS)
    return sorted({i * per + k for i in range(len(SPOTS)) for k in (1, 2, per // 2, per)})


@pytest.mark.parametrize("finish", ["resume", "flash again"])
def test_a_power_cut_at_any_point_of_the_repair_is_repaired(tmp_path, book, finish):
    e0(book)
    assert len(changed_sectors(image(), damaged(*SPOTS))) == len(SPOTS)
    for at in cut_points():
        bridge = Real(damaged(*SPOTS), Faults(power_loss_at=at))
        with pytest.raises(PowerLost):
            apply(bridge, tmp_path, f"cut{at}")
        assert bytes(bridge.memory) != image()
        bridge.reconnect()
        if finish == "resume":
            engine(bridge).resume(tmp_path / f"cut{at}")
        else:
            apply(bridge, tmp_path, f"again{at}")
        assert bytes(bridge.memory) == image(), at


def test_a_second_cut_during_resume_and_an_unstable_sector(tmp_path, book):
    e0(book)
    bridge = Real(damaged(APP), Faults(power_loss_at=3))
    with pytest.raises(PowerLost):
        apply(bridge, tmp_path)
    bridge.reconnect()
    bridge.faults.flaky_read = {APP_SECTOR + 8}  # half-erased cells may read differently each time
    with pytest.raises(flasher.Refused, match="two reads"):
        apply(bridge, tmp_path, "new")  # a new session cannot tell an interrupted sector: use resume
    bridge.faults.power_loss_at = bridge.operations + 2
    with pytest.raises(PowerLost):
        engine(bridge).resume(tmp_path / "s")
    bridge.reconnect()
    bridge.faults.flaky_read = set()
    engine(bridge).resume(tmp_path / "s")
    assert bytes(bridge.memory) == image()


def test_a_module_left_by_a_lost_session_is_removed(tmp_path, book):
    e0(book, records=("E0", "E1", "E2"))  # free flash only: no recovery route needed
    chip = bytearray(image())
    chip[layout.MODULE_AREA : layout.MODULE_AREA + 64] = b"\x5a" * 64
    bridge = Real(bytes(chip))
    apply(bridge, tmp_path)
    assert bytes(bridge.memory) == image() and set(bridge.erased) == {layout.MODULE_AREA}


def test_the_repair_session_cannot_be_restored_to_the_damage(tmp_path, book):
    e0(book)
    bridge = Real(damaged(APP))
    apply(bridge, tmp_path)
    before = list(bridge.erased)
    with pytest.raises(flasher.Refused, match="would not boot"):
        engine(bridge).restore(tmp_path / "s")
    assert bridge.erased == before and bytes(bridge.memory) == image()


def test_the_gate_of_the_repair_is_the_rollback_one():
    assert gate.required([APP_SECTOR], damaged(APP), image(), rollback=True) == RECORDS
