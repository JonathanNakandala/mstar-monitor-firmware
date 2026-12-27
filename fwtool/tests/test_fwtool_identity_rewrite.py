"""The rehearsal (E1), the identity rewrite of the trailer sector (E5) and the refusal of holed images.

Synthetic images and fake chips only. `Real` is the fake chip behind a transport that does not say it is
simulated, which is how a real monitor looks to the engine."""
# ruff: noqa: F811  (`book` is a fixture imported from the ledger gate tests)

import json
import random
import struct
import sys
from functools import lru_cache
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fwtool import dell_dump
from fwtool import cli, flasher, gate, holes, ledger, layout, private, report
from fwtool.checksums import crc32_boot
from fwtool.fake import Faults, PowerLost
from fwtool.journal import Journal
from mstarfw import synthetic
from mstarfw.image import layout as image_layout
from mstarfw.image import preflight as usb
from test_flash_from_build import preflight, save
from test_fwtool import BASE, RESOURCE
from test_fwtool_ledger_gate import (  # noqa: F401  (book is an autouse fixture)
    JEDEC, UNIT, Real, book, engine, held, rec, reads, untouched, write_ledger)

T = gate.TRAILER_SECTOR
E0_E3 = ("E0", "E1", "E2", "E10", "E3")  # what the rewrite needs


@lru_cache(maxsize=1)
def image() -> bytes:
    """A synthetic image with Dell's anchors, consistent enough for every offline gate of `mstarfw preflight`."""
    parts = {0x820: synthetic.make_strings()}

    def build(filler: int, gap: int) -> bytes:
        return synthetic.build_image(parts, raw_partitions={0x10F: b"\x5a" * filler}, gap=gap, tail=0)

    def address(img: bytes, ident: int) -> int:
        return next(e.address for e in image_layout.scan(img).entries if e.ident == ident)

    gap = 0x15E478 - address(build(16, 0), 0x109)
    filler = layout.TRAILER_CRC_AT - 8 - address(build(16, gap), 0x10F)
    img = bytearray(build(filler, gap))
    prefix, desc = 0x30080, layout.DESCRIPTOR
    img[0x100:0x1000] = random.Random(1).randbytes(0xF00)  # the link check needs varied bytes at the start
    struct.pack_into("<I", img, prefix + layout.SECOND_MAGIC_POINTER_AT, 0x3800)
    end = struct.unpack_from("<I", img, desc + 12)[0]
    struct.pack_into("<I", img, desc + 20, crc32_boot(bytes(img[prefix:end])))
    img[-4:] = crc32_boot(bytes(img[:-4])).to_bytes(4, "big")
    img += b"0" * 264  # a placeholder in the shape of the signature string
    return bytes(img) + bytes(layout.FLASH_SIZE - len(img))


@lru_cache(maxsize=1)
def real_report() -> str:
    return json.dumps(usb.usb_preflight(image(), image(), family="dell-up2718q", ledger={"identity"}))


def rehearsal_report(tmp_path, **over) -> Path:
    return save(tmp_path, "rehearsal.json", {**json.loads(real_report()), **over})


def review(tmp_path, **over) -> report.Review:
    return report.Review.load(rehearsal_report(tmp_path, **over))


def files(tmp_path, base=None) -> Path:
    path = tmp_path / "base.bin"
    path.write_bytes(base or image())
    return path


def monitor(monkeypatch, bridge):
    """The command line's device is `bridge`."""
    monkeypatch.setattr(cli, "_device", lambda args: (engine(bridge).flash, lambda: None))


def rewrite(tmp_path, *extra) -> list[str]:
    return ["identity-rewrite", "--base", str(files(tmp_path)), *extra]


def execute(tmp_path, name="e5") -> list[str]:
    return rewrite(tmp_path, "--session", name, "--unit", UNIT, "--execute",
                   "--preflight-report", str(rehearsal_report(tmp_path)))


# -- the no-change verdict ---------------------------------------------------------------------------


def test_preflight_passes_identical_images_only_as_a_rehearsal():
    doc = json.loads(real_report())
    assert (doc["verdict"], doc["sectors"], doc["write_order"], doc["offline_ok"]) == ("no-change", [], [], True)
    assert doc["gates"][4]["required"] == ["identity"]
    plan = {"verdict": "no-change", "sectors": [], "write_order": []}
    assert usb._g2({**usb.flashplan.usb_plan(image(), image(), usb.flashplan.policy_view("dell-up2718q"))},
                   image(), image() + b"x", False)["status"] == "fail"
    assert usb._requirements(plan, image()) == [] and usb._requirements(plan, image(), True) == ["identity"]


def test_a_no_change_report_is_accepted_for_identical_images(tmp_path):
    assert review(tmp_path).check_images(image(), image()) == []
    assert review(tmp_path).check_plan([], {}, set()) == []


@pytest.mark.parametrize("over", [{"sectors": [{"address": T, "class": "open"}]}, {"write_order": [T]}])
def test_no_change_with_a_plan_is_refused(tmp_path, over):
    assert any("no-change" in r for r in review(tmp_path, **over).check_images(image(), image()))


def test_no_change_for_different_images_is_refused(tmp_path):
    doc = {**preflight(BASE, RESOURCE), "verdict": "no-change", "sectors": [], "write_order": []}
    bad = report.Review.load(save(tmp_path, "p.json", doc)).check_images(BASE, RESOURCE)
    assert any("no-change" in r for r in bad)


def test_no_change_over_a_chip_that_differs_writes_nothing(tmp_path, book):
    write_ledger(book, *E0_E3, "E5")
    chip = bytearray(image())
    chip[0x1A2000] ^= 1
    bridge = Real(bytes(chip))
    with pytest.raises(flasher.Refused, match="no-change"):
        engine(bridge).apply(image(), image(), tmp_path / "s", review=review(tmp_path))
    assert not bridge.erased and not bridge.programmed


def test_e1_runs_and_is_recorded_with_only_e0(tmp_path, book, monkeypatch):
    write_ledger(book, "E0")
    bridge = Real(image())
    monitor(monkeypatch, bridge)
    base = str(files(tmp_path))
    assert cli.main(["flash", "--base", base, "--target", base, "--session", "e1", "--unit", UNIT,
                     "--write", "--preflight-report", str(rehearsal_report(tmp_path))]) == 0
    assert not bridge.erased and not bridge.programmed
    assert rec("E1", "--session", private.of(UNIT).sessions / "e1", "--outcome", "pass", "--append") == 0
    assert held(book)[-1] == ("E1", "pass")


def test_a_new_session_goes_into_the_private_folder_only(tmp_path, book, monkeypatch):
    write_ledger(book, "E0")
    base = str(files(tmp_path))
    for place in (str(tmp_path / "e1"), "../e1", "a/b"):
        assert cli.main(["flash", "--base", base, "--target", base, "--session", place, "--unit", UNIT, "--write",
                         "--preflight-report", str(rehearsal_report(tmp_path))]) == 1
    assert not list(tmp_path.rglob("e1")) and not list(tmp_path.rglob("journal.json"))


# -- the identity rewrite ------------------------------------------------------------------------------


def test_the_rewrite_erases_one_sector_and_changes_nothing_then_counts_as_e5(tmp_path, book, monkeypatch):
    write_ledger(book, *E0_E3)
    bridge = Real(image())
    monitor(monkeypatch, bridge)
    assert cli.main(execute(tmp_path)) == 0
    assert bridge.erased == [T] and bridge.programmed and all(T <= a < T + layout.SECTOR for a in bridge.programmed)
    assert bytes(bridge.memory) == image()
    journal = Journal.load(private.of(UNIT).sessions / "e5")
    assert (journal.plan, journal.done, journal.rewrite, journal.complete) == ([T], [T], [T], True)
    assert journal.plan_id and journal.classes == {hex(T): "commit-last"}
    assert rec("E5", "--session", private.of(UNIT).sessions / "e5", "--outcome", "pass", "--append") == 0
    assert held(book)[-1] == ("E5", "pass")


def test_the_rewrite_is_a_dry_run_without_execute(tmp_path):
    """conftest makes any HID access fail the test."""
    assert cli.main(rewrite(tmp_path)) == 0
    assert cli.main(rewrite(tmp_path, "--preflight-report", str(rehearsal_report(tmp_path)),
                            "--session", str(tmp_path / "s"), "--unit", UNIT)) == 0
    assert not (tmp_path / "s").exists()
    for argv in (rewrite(tmp_path, "--write"), ["resume", "--session", str(tmp_path / "s"), "--execute"]):
        with pytest.raises(SystemExit):
            cli.main(argv)


@pytest.mark.parametrize("held_records", [(), ("E0",), ("E0", "E1", "E2"), ("E0", "E1", "E2", "E3")])
def test_the_rewrite_needs_e0_to_e3(tmp_path, book, held_records):
    write_ledger(book, *held_records)
    assert cli.main(execute(tmp_path)) == 1  # before a device is opened
    bridge = Real(image())
    with pytest.raises(flasher.Refused, match="no record"):
        engine(bridge).rewrite_trailer(image(), tmp_path / "s")
    assert untouched(bridge) and not (tmp_path / "s").exists()


def test_the_rewrite_needs_a_unit_and_a_report_on_a_real_monitor(tmp_path, book):
    write_ledger(book, *E0_E3)
    bridge = Real(image())
    with pytest.raises(flasher.Refused, match="--unit"):
        engine(bridge, None).rewrite_trailer(image(), tmp_path / "s")
    argv = rewrite(tmp_path, "--session", str(tmp_path / "s"), "--unit", UNIT, "--execute")
    assert cli.main(argv) == 1 and untouched(bridge) and not (tmp_path / "s").exists()


def test_the_rewrite_refuses_a_report_for_other_images(tmp_path, book):
    write_ledger(book, *E0_E3)
    bridge = Real(image())
    other = report.Review.load(save(tmp_path, "p.json", preflight(BASE, RESOURCE)))
    with pytest.raises(flasher.Refused, match="reviewed report"):
        engine(bridge).rewrite_trailer(image(), tmp_path / "s", review=other)
    assert untouched(bridge)


@pytest.mark.parametrize("at", [T, T + 0x300, 0x1A2000])
def test_the_rewrite_refuses_a_chip_that_differs_from_the_base(tmp_path, book, at):
    write_ledger(book, *E0_E3)
    chip = bytearray(image())
    chip[at] ^= 1
    bridge = Real(bytes(chip))
    with pytest.raises(flasher.Refused, match="differs from the base"):
        engine(bridge).rewrite_trailer(image(), tmp_path / "s")
    assert not bridge.erased and not bridge.programmed and not (tmp_path / "s").exists()


def test_the_rewrite_leaves_locked_spans_off_afterwards(tmp_path, book):
    write_ledger(book, *E0_E3)
    flashing = engine(Real(image()))
    flashing.rewrite_trailer(image(), tmp_path / "s")
    assert not flashing.config.locked_span and not flashing.flash.locked_span


@pytest.mark.parametrize("cut", [1, 2, 4])
@pytest.mark.parametrize("finish", ["resume", "restore"])
def test_a_cut_rewrite_is_repaired_with_the_same_records_and_is_not_e5(tmp_path, book, cut, finish):
    write_ledger(book, *E0_E3)
    bridge = Real(image(), Faults(power_loss_at=cut))
    with pytest.raises(PowerLost):
        engine(bridge).rewrite_trailer(image(), tmp_path / "s")
    bridge.reconnect()
    getattr(engine(bridge), finish)(tmp_path / "s")
    assert bytes(bridge.memory) == image() and set(bridge.erased) == {T}
    assert rec("E5", "--session", tmp_path / "s", "--outcome", "pass", "--append") == 1
    assert rec("E1", "--session", tmp_path / "s", "--outcome", "pass", "--append") == 1
    assert rec("E5", "--session", tmp_path / "s", "--outcome", "recovered", "--append") == 0


def test_a_journal_cannot_claim_a_rewrite_it_is_not(tmp_path, book):
    write_ledger(book, *E0_E3, "E5")
    bridge = Real(BASE)
    engine(bridge).apply(RESOURCE, BASE, tmp_path / "s")
    journal = Journal.load(tmp_path / "s")
    journal.rewrite = [T]
    journal.save(tmp_path / "s")
    operations = bridge.operations
    with pytest.raises(flasher.Refused, match="claims an identity rewrite"):
        engine(bridge).restore(tmp_path / "s")
    assert bridge.operations == operations


def test_the_rewrite_runs_on_a_simulated_chip_but_is_no_evidence(tmp_path, book):
    write_ledger(book, *E0_E3)
    chip = tmp_path / "chip.bin"
    chip.write_bytes(image())
    assert cli.main(rewrite(tmp_path, "--session", str(tmp_path / "s"), "--execute", "--simulate", str(chip),
                            "--unit", UNIT)) == 0
    assert chip.read_bytes() == image()
    assert rec("E5", "--session", tmp_path / "s", "--outcome", "pass", "--append") == 1


# -- holed images --------------------------------------------------------------------------------------


def holed(img: bytes, which: int) -> bytes:
    start, end = holes.BLANKED[which]
    return img[:start] + b"\xff" * (end - start) + img[end:]


def test_the_rule_recognises_what_the_dump_loader_returns(tmp_path):
    path = tmp_path / "synthetic.bin"
    path.write_bytes(bytes(layout.FLASH_SIZE))  # no 0xFF anywhere
    assert holes.blank_ranges(path.read_bytes()) == []
    assert holes.blank_ranges(dell_dump.read_holed(path)) == list(holes.BLANKED)
    assert len(holes.BLANKED) == len(dell_dump.HOLES) == 3


@pytest.mark.parametrize("which", range(3))
def test_a_holed_image_is_never_written_to_a_real_chip(tmp_path, book, which):
    write_ledger(book, *E0_E3, "E5")
    bad = holed(image(), which)
    for target, base in ((bad, bad), (bad, image()), (image(), bad)):
        bridge = Real(image())
        with pytest.raises(flasher.Refused, match="holed"):
            engine(bridge).apply(target, base, tmp_path / "s", allow_boot_critical=True)
        assert untouched(bridge)
    bridge = Real(image())
    with pytest.raises(flasher.Refused, match="holed"):
        engine(bridge).rewrite_trailer(bad, tmp_path / "s")
    assert untouched(bridge) and not (tmp_path / "s").exists()


@pytest.mark.parametrize("which", range(3))
def test_the_command_line_refuses_holed_images(tmp_path, book, which):
    """conftest makes any HID access fail the test."""
    write_ledger(book, *E0_E3, "E5")
    bad = str(files(tmp_path, holed(image(), which)))
    write = ["--session", str(tmp_path / "s"), "--unit", UNIT, "--preflight-report", str(rehearsal_report(tmp_path))]
    flash = ["flash", "--base", bad, "--target", bad]
    for argv in (flash, [*flash, "--write", *write], ["identity-rewrite", "--base", bad],
                 ["identity-rewrite", "--base", bad, "--execute", *write],
                 ["slot-b", "--current", bad, "--image", bad, "--out", str(tmp_path / "out")]):
        assert cli.main(argv) == 1, argv
    assert not (tmp_path / "s").exists() and not (tmp_path / "out").exists()


@pytest.mark.parametrize("finish", ["resume", "restore"])
def test_a_session_with_holed_files_is_refused(tmp_path, book, finish):
    write_ledger(book, *E0_E3, "E5")
    bridge = Real(image(), Faults(power_loss_at=2))
    with pytest.raises(PowerLost):
        engine(bridge).rewrite_trailer(image(), tmp_path / "s")
    bridge.reconnect()
    bad = holed(image(), 2)
    for name in ("backup.bin", "target.bin"):
        (tmp_path / "s" / name).write_bytes(bad)
    journal = Journal.load(tmp_path / "s")
    journal.backup_sha256 = journal.target_sha256 = flasher.sha256(bad)
    journal.save(tmp_path / "s")
    operations = bridge.operations
    with pytest.raises(flasher.Refused, match="holed"):
        getattr(engine(bridge), finish)(tmp_path / "s")
    assert bridge.operations == operations


@pytest.mark.parametrize("which", range(3))
def test_e0_does_not_accept_a_holed_dump(tmp_path, book, which):
    bad = holed(image(), which)
    assert rec("E0", "--jedec", JEDEC, *reads(tmp_path, bad), "--outcome", "pass", "--append") == 1
    assert not (book / ledger.FILE_NAME).exists()


def hole_sectors() -> list[int]:
    return sorted({s for a, b in dell_dump.HOLES for s in range(layout.sector_of(a), b, layout.SECTOR)})


def test_no_sector_of_a_hole_is_ever_planned_or_written_whatever_the_policy_says(tmp_path, monkeypatch):
    monkeypatch.setattr(layout, "PROTECTED", ())
    monkeypatch.setattr(layout, "LOCKED_SPANS", ())
    for sector in hole_sectors():
        assert holes.sector_refusal([sector])
        wanted = bytearray(image())
        wanted[sector + 0x800] ^= 1
        with pytest.raises(flasher.Refused, match="do not|does not|dumps do"):
            flasher.Flasher._plan(image(), bytes(wanted), True, ())
        journal = Journal(backup_sha256="0" * 64, target_sha256="0" * 64, plan=[sector])
        flashing = engine(Real(image()))
        with pytest.raises(flasher.Refused, match="Secure R2"):
            flashing._converge(image(), image(), journal, tmp_path, ())
        assert not flashing.flash.transport.erased
    assert holes.sector_refusal([min(hole_sectors()) - layout.SECTOR, 0x1A2000, T]) is None
