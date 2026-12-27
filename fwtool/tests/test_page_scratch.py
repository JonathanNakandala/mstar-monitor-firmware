"""The page-write practice sector 0xa03000 of the Dell UP2718Q.

`fwtool scratch --page` puts 16 full pages of mixed bytes there; `fwtool flash --fast-pages` sends each as ONE program
command (261 bytes on the bridge, the size of the clamp's page commands), and `restore --fast-pages` puts the zeros
back the same way. `mstarfw preflight --target usb` accepts a plan whose ONLY changed sector is that one. Nothing else
became writable. Fake chips only.
"""
import dataclasses
import json
from pathlib import Path

import pytest


import privatedir
from fwtool.hdmi import recover as recover_ddc  # noqa: E402
from fwtool import chipcmds, cli, firmware, flasher, gate, guard, ladder, layout, ledger, report  # noqa: E402
from fwtool.fake import FakeBridge, Faults  # noqa: E402
from fwtool.isp import ISP_CHANNEL, WRITE, IspFlash  # noqa: E402
from fwtool.journal import Journal  # noqa: E402
from mstarfw.image import flashplan  # noqa: E402
from test_fast_pages import faults, harm  # noqa: E402
from test_preflight_usb import FAMILY, _check, _dump, _gate, _usb  # noqa: E402
from test_recover_ddc import BASE as HDMI_BASE  # noqa: E402
from test_recover_ddc import erases, held  # noqa: E402
from test_slot_write_faults import chip_command  # noqa: E402

PAGE_SECTOR, SCRATCH, SECTOR, PAGE = gate.PAGE_SCRATCH_SECTOR, gate.SCRATCH_SECTOR, layout.SECTOR, layout.PAGE
PAGES = range(PAGE_SECTOR, PAGE_SECTOR + SECTOR, PAGE)
UNIT = "desk-monitor"
FRAME = 2 + 3 + PAGE  # 10 02 a2 a1 a0 and 256 data bytes
# One changed byte somewhere else: boot code, a partition sector, the module sector, free flash, both neighbours, the
# block 0x9f, the rest of block 0xa0, a code copy, the scratch sector, the last sector.
OTHERS = (0x0, 0x1A0010, 0x374000, 0x3B3000, 0x400000, 0x9F3000, 0xA00000, 0xA02000, 0xA02FFF, 0xA04000, 0xA10000,
          0xFF0000, 0xFFF000)


@pytest.fixture(scope="module")
def dell() -> bytes:
    return _dump()


def practice(image: bytes) -> bytes:
    """What `fwtool scratch --page` makes."""
    return image[:PAGE_SECTOR] + gate.PAGE_PATTERN + image[PAGE_SECTOR + SECTOR:]


def flip(image: bytes, at: int) -> bytes:
    return image[:at] + bytes([image[at] ^ 1]) + image[at + 1:]


def before_view() -> flashplan.PolicyView:
    """The policy without the practice sector."""
    return dataclasses.replace(flashplan.policy_view(FAMILY), page_scratch=None)


# -- the image ---------------------------------------------------------------------------------------------------

def test_the_pattern_is_sixteen_full_pages_of_mixed_bytes():
    pattern = gate.PAGE_PATTERN
    pages = [pattern[at:at + PAGE] for at in range(0, SECTOR, PAGE)]
    assert len(pattern) == SECTOR and 0xFF not in pattern
    assert len(set(pages)) == 16 and all(len(set(p)) > 200 for p in pages)
    assert all(len(p.rstrip(b"\xff")) == PAGE for p in pages)  # nothing is cut off the end of a page command


def test_scratch_page_builds_the_image(dell, tmp_path):
    (tmp_path / "base").write_bytes(dell)
    assert cli.main(["scratch", "--page", "--base", str(tmp_path / "base"), "--out", str(tmp_path / "out")]) == 0
    image = (tmp_path / "out").read_bytes()
    assert image == practice(dell) and list(flasher.changed_sectors(dell, image)) == [PAGE_SECTOR]
    with pytest.raises(SystemExit):
        cli.main(["scratch", "--page", "--programmer", "--base", str(tmp_path / "base"), "--out", str(tmp_path / "x")])
    with pytest.raises(SystemExit):
        cli.main(["flash", "--page", "--base", str(tmp_path / "base"), "--target", str(tmp_path / "out")])
    assert not (tmp_path / "x").exists()
    # the plain scratch image is what it was
    assert cli.main(["scratch", "--base", str(tmp_path / "base"), "--out", str(tmp_path / "plain")]) == 0
    assert list(flasher.changed_sectors(dell, (tmp_path / "plain").read_bytes())) == [SCRATCH]


# -- the sector: unused, and where a lost or repeated byte lands ---------------------------------------------------

def test_the_sector_is_unused_and_outside_the_planned_stack(dell):
    assert PAGE_SECTOR == 0xA03000 and PAGE_SECTOR >= layout.SAFE_FROM > layout.APP_READ_LIMIT
    assert dell[0xA00000:0xA10000] == bytes(0x10000)  # the whole block is zero in the dump
    assert all(p.address + p.length <= layout.FREE_AREA for p in firmware.partitions(dell).values())
    assert not flasher.boot_critical(dell, [PAGE_SECTOR])
    used = {layout.MODULE_AREA, SCRATCH, 0xA30000, *ladder.all_sectors()}
    assert PAGE_SECTOR not in used and not any(s >> 16 == PAGE_SECTOR >> 16 for s in used)
    assert PAGE_SECTOR >> 16 not in layout.OPCODE_BLOCKS and layout.write_class(PAGE_SECTOR).kind == "open"


def test_where_one_lost_or_repeated_byte_lands_is_blank(dell):
    a2 = PAGE_SECTOR >> 16
    zero, erased = bytes(PAGE), b"\xff" * PAGE
    for page in PAGES:
        a1 = page >> 8 & 0xFF
        assert 0x30 <= a1 <= 0x3F
        assert dell[a1 << 16:(a1 << 16) + PAGE] == zero  # a2 lost: page 0 of block a1, free flash
        assert layout.landing_page(page) == a1 << 16 >= layout.FREE_AREA and not layout.landing_hazard(page)
        assert flasher.fast_page_ok(page, gate.PAGE_PATTERN[:PAGE], dell, practice(dell))
    assert dell[a2 << 16:(a2 << 16) + PAGE] == zero  # a1 lost: page 0 of the block being written
    assert dell[a2 << 16 | a2 << 8:(a2 << 16 | a2 << 8) + PAGE] == zero  # a2 repeated: page a0 of that block
    padding = layout.padding_page_of(PAGE_SECTOR)  # 02 repeated: the erased padding, forgiven, never repaired
    assert padding == 0x02A000 and dell[padding:padding + PAGE] == erased
    # the whole sector around it is erased padding, so the guard forgives cleared bits there and starts no repair
    # (for block 0x9f the page would share sector 0x29000 with PM code, and a stray there is an emergency rewrite)
    assert layout.PADDING_START <= layout.sector_of(padding) and dell[0x02A000:0x02B000] == b"\xff" * SECTOR
    assert guard.same(0x02A000, bytes(PAGE) + b"\xff" * (SECTOR - PAGE), b"\xff" * SECTOR)
    assert not guard.same(0x029000, bytes(SECTOR), b"\xff" * SECTOR)
    # 02 lost: the chip is sent A0 ..., which the datasheet does not list (its note 1: unknown), nor is it an erase
    # alias of another part. The code copies at 0xa1/0xa2 are in the same position.
    assert a2 not in chipcmds.COMMANDS and a2 not in chipcmds.UNLISTED_ERASE_ALIASES and a2 not in layout.OPCODE_BLOCKS


def frames_of(action) -> list[bytes]:
    class Script:
        def __init__(self):
            self.frames, self.wel = [], False

        def write(self, channel, data):
            self.frames.append(bytes(data))
            self.wel = data[:2] == bytes([WRITE, 0x06]) or (self.wel and data[:2] != bytes([WRITE, 0x04]))

        def read(self, channel, length):
            return bytes([0x02 if self.wel else 0x00]) * length

    script = Script()
    action(IspFlash(script, sleep=lambda _s: None, halt_cores=False))
    return script.frames


def test_no_single_lost_or_repeated_byte_of_a_page_or_erase_frame_does_harm(dell):
    """Each of the 32 page commands (write and undo) with each sampled byte lost or repeated once, judged against the
    dump and the target as test_fast_pages.py judges every block; and nothing it turns into is an erase."""
    target = practice(dell)
    for wanted in (target, dell):
        for page in PAGES:
            sent = frames_of(lambda flash: flash.program_page(page, wanted[page:page + PAGE], full=True))
            (original,) = [f for f in sent if f[:2] == bytes([WRITE, 0x02])]
            assert len(original) == FRAME
            for damaged in faults(original):
                command = chip_command(damaged)
                assert harm(command, (dell, target), page) is None
                assert harm(command, (dell, target), page, lax=True) is None
                assert not command or command[0] not in (0x20, 0x52, 0xD8, 0x60, 0xC7)
    (erase,) = [f for f in frames_of(lambda flash: flash.erase_sector(PAGE_SECTOR)) if f[:2] == bytes([WRITE, 0x20])]
    for index in range(len(erase)):
        for kind in (0, 2):
            command = chip_command(erase[:index] + erase[index:index + 1] * kind + erase[index + 1:])
            # an erase runs at exactly four bytes (assumption A1 of test_slot_write_faults); none is left at four
            assert not command or len(command) != 4 or command[0] not in (0x20, 0x52, 0xD8)


# -- the policy and preflight --------------------------------------------------------------------------------------

def test_the_policy_names_exactly_that_sector_with_a_reason():
    pol = flashplan.load_policy(FAMILY)
    assert (int(pol["page-scratch"]["start"], 16), int(pol["page-scratch"]["end"], 16)) == (PAGE_SECTOR, PAGE_SECTOR + SECTOR)
    assert "unused flash" in pol["page-scratch"]["reason"]
    view = flashplan.policy_view(FAMILY)
    assert view.page_scratch[:2] == (PAGE_SECTOR, PAGE_SECTOR + SECTOR) and view.scratch[:2] == (SCRATCH, SCRATCH + SECTOR)
    assert all(int(r["end"], 16) <= 0x400000 for k in ("refuse", "locked-span", "commit-last", "open") for r in pol[k])
    files = sorted(Path(flashplan.__file__).resolve().parents[1].joinpath("data/layout_policy").glob("*.json"))
    assert [f.name for f in files if "page-scratch" in json.loads(f.read_text(encoding="utf-8"))] == ["dell-up2718q.json"]
    assert all(flashplan.policy_view(f).page_scratch is None for f in flashplan.FAMILIES if f != FAMILY)


@pytest.mark.parametrize("entry", [
    {"start": "0xA03000", "end": "0xA05000", "label": "x", "reason": "two sectors"},
    {"start": "0xA03100", "end": "0xA04100", "label": "x", "reason": "not aligned"},
    {"start": "0x3B3000", "end": "0x3B4000", "label": "x", "reason": "inside an open range"},
    {"start": "0x500000", "end": "0x501000", "label": "x", "reason": "below the single-byte limit"},
    {"start": "0xFF0000", "end": "0xFF1000", "label": "x", "reason": "the scratch sector"},
    {"start": "0xA13000", "end": "0xA14000", "label": "x", "reason": "inside a code copy"},
    {"start": "0x1000000", "end": "0x1001000", "label": "x", "reason": "outside the chip"},
    {"start": "0xA03000", "end": "0xA04000", "label": "x", "reason": " "},
    {"start": "0xA03000", "end": "0xA04000", "label": "x"},
])
def test_an_entry_that_is_not_one_free_sector_with_a_reason_is_refused(entry):
    with pytest.raises(ValueError):
        flashplan.parse_policy({**flashplan.load_policy(FAMILY), "page-scratch": entry})


def test_the_sector_classifier_is_unchanged(dell):
    view, target = flashplan.policy_view(FAMILY), practice(dell)
    for locked in (False, True):
        for a in (PAGE_SECTOR - SECTOR, PAGE_SECTOR, PAGE_SECTOR + SECTOR):
            assert flashplan.classify_sector(view, a, dell, target, locked_span=locked) == (flashplan.REFUSE, flashplan.NO_RANGE)


def test_the_practice_alone_passes_the_offline_gates(dell):
    doc = _usb(dell, practice(dell))
    assert doc["verdict"] == "partition-only" == doc["default_config_verdict"]
    assert [g["status"] for g in doc["gates"]] == ["pass", "pass", "pass", "pass", "deferred", "deferred", "deferred"]
    assert doc["offline_ok"] is True and doc["write_ready"] is False
    (row,) = doc["sectors"]
    assert (row["address"], row["class"], row["reason"], row["boot_checked"], row["page_mode"], row["pages"]) == (
        PAGE_SECTOR, "open", None, False, "full-page", 16)
    assert doc["write_order"] == [PAGE_SECTOR] and doc["landing_page_rule"]["applies"] is False
    assert doc["landing_page_rule"]["landings_by_kind"] == {"refuse-range": 0, "free-flash": 0, "open": 16}
    assert "REQUIRED" in doc["page_mode"]["fast_pages"] and doc["page_mode"]["full_page_sectors"] == 1
    assert _check(doc, "G2", "page-scratch-sector")["status"] == "pass"
    # it neither earns nor stands for test-sector: both tools ask for test-sector first
    assert _gate(doc, "G4")["required"] == ["identity", "rehearsal", "test-sector"]
    assert gate.required([PAGE_SECTOR], dell, practice(dell)) == ("E0", "E1", "E2")
    assert _gate(_usb(dell, practice(dell), ledger={"identity", "E1"}), "G4")["status"] == "fail"


def test_without_the_entry_the_same_image_is_programmer_only(dell):
    plan = flashplan.usb_plan(dell, practice(dell), before_view())
    assert plan["verdict"] == "programmer-only" and plan["write_order"] == [] and plan["page_scratch_only"] is False
    assert (plan["sectors"][0]["class"], plan["sectors"][0]["reason"]) == ("refuse", flashplan.NO_RANGE)


@pytest.mark.parametrize("at", OTHERS, ids=hex)
def test_the_practice_plus_one_other_byte_is_judged_as_before(dell, at):
    target = flip(practice(dell), at)
    for locked in (False, True):
        now = flashplan.usb_plan(dell, target, flashplan.policy_view(FAMILY), locked_span=locked)
        assert now == flashplan.usb_plan(dell, target, before_view(), locked_span=locked)
        assert now["verdict"] == "programmer-only" and PAGE_SECTOR not in now["write_order"]
        assert now["page_scratch_only"] is False and now["scratch_only"] is False
        row = next(s for s in now["sectors"] if s["address"] == PAGE_SECTOR)
        assert (row["class"], row["reason"], row["page_mode"]) == ("refuse", flashplan.NO_RANGE, "single-byte")
    doc = _usb(dell, target)
    assert doc["offline_ok"] is False and _gate(doc, "G2")["status"] == "fail"


@pytest.mark.parametrize("at", OTHERS, ids=hex)
def test_the_other_byte_alone_is_judged_as_before(dell, at):
    target = flip(dell, at)
    for locked in (False, True):
        assert (flashplan.usb_plan(dell, target, flashplan.policy_view(FAMILY), locked_span=locked)
                == flashplan.usb_plan(dell, target, before_view(), locked_span=locked))


@pytest.mark.parametrize("sector", [PAGE_SECTOR - SECTOR, PAGE_SECTOR + SECTOR], ids=hex)
def test_the_neighbouring_sectors_are_still_refused(dell, sector):
    target = dell[:sector] + gate.PAGE_PATTERN + dell[sector + SECTOR:]
    doc = _usb(dell, target)
    assert doc["verdict"] == "programmer-only" and doc["write_order"] == [] and doc["offline_ok"] is False
    assert (doc["sectors"][0]["address"], doc["sectors"][0]["class"]) == (sector, "refuse")


def test_other_lengths_and_families_get_nothing(dell):
    longer = practice(dell) + b"\xff" * SECTOR
    assert flashplan.usb_plan(dell, longer, flashplan.policy_view(FAMILY))["page_scratch_only"] is False
    for family in (None, "samsung-odyssey-g5", "ktc-m27p20p", "hp-u28"):
        doc = _usb(dell, practice(dell), family=family)
        assert doc["verdict"] is None and doc["offline_ok"] is False


# -- fwtool on a fake chip that does not say it is simulated: the ledger gate and the guard are on -------------------

class Real(FakeBridge):
    simulated = False

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.programs: list[bytes] = []  # every program frame as sent on the ISP channel
        self.repeat_02 = 0  # so many program frames get their 02 twice

    def write(self, channel, data):
        if channel == ISP_CHANNEL and data[:2] == bytes([WRITE, 0x02]):
            self.programs.append(bytes(data))
            if self.repeat_02:
                self.repeat_02 -= 1
                data = data[:1] + b"\x02" + data[1:]
        super().write(channel, data)


def book_with(tmp_path, monkeypatch, experiments) -> Path:
    directory = privatedir.records(tmp_path, monkeypatch, UNIT, make=True)
    records = [{"experiment": e, "outcome": "pass", "at": "2026-01-01T00:00:00Z", "session_sha256": "1" * 64} for e in experiments]
    doc = {"schema": ledger.SCHEMA, "units": [{"label": UNIT, "family": FAMILY, "jedec": layout.JEDEC_ID.hex(), "size": layout.FLASH_SIZE, "records": records}]}
    (directory / ledger.FILE_NAME).write_text(json.dumps(doc))
    return directory


@pytest.fixture
def book(tmp_path, monkeypatch):
    return book_with(tmp_path, monkeypatch, ("E0", "E1", "E2"))


def engine(bridge, fast: bool = True) -> flasher.Flasher:
    made = flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None), flasher.Config(link_frames=0, fast_pages=fast, unit=UNIT))
    assert made.config.guard is True
    return made


def review_of(tmp_path, base: bytes, target: bytes) -> report.Review:
    path = tmp_path / "pre.json"
    path.write_text(json.dumps(_usb(base, target)))
    return report.Review.load(path)


def test_write_and_undo_are_whole_page_commands_only(dell, tmp_path, book):
    target = practice(dell)
    review = review_of(tmp_path, dell, target)
    bridge = Real(dell)
    assert engine(bridge).apply(target, dell, tmp_path / "S", review=review) == 1
    assert bytes(bridge.memory) == target and bridge.erased == [PAGE_SECTOR]
    assert [len(f) for f in bridge.programs] == [FRAME] * 16
    assert [int.from_bytes(f[2:5], "big") for f in bridge.programs] == list(PAGES) == bridge.programmed
    assert [f[5:] for f in bridge.programs] == [target[p:p + PAGE] for p in PAGES]
    bridge.programs.clear()
    assert engine(bridge).restore(tmp_path / "S") == 1
    assert bytes(bridge.memory) == dell and bridge.erased == [PAGE_SECTOR] * 2
    assert [len(f) for f in bridge.programs] == [FRAME] * 16 and all(f[5:] == bytes(PAGE) for f in bridge.programs)
    journal = Journal.load(tmp_path / "S")
    assert journal.complete and journal.restoring and journal.plan_id == review.preflight["plan_id"]
    assert [e.kind for e in journal.events if e.sector == PAGE_SECTOR] == ["sector_start", "done"] * 2  # the times
    assert not bridge.hazards and bridge.status_register == 0
    # it is no test-sector record: the ledger refuses this session for it
    before = (book / ledger.FILE_NAME).read_text()
    assert cli.main(["record", "E2", "--unit", UNIT, "--session", str(tmp_path / "S"), "--outcome", "pass", "--append"]) != 0
    assert (book / ledger.FILE_NAME).read_text() == before


def test_without_fast_pages_it_would_go_one_byte_per_command(dell, tmp_path, book):
    target = practice(dell)
    bridge = Real(dell)
    assert engine(bridge, fast=False).apply(target, dell, tmp_path / "S", review=review_of(tmp_path, dell, target)) == 1
    assert bytes(bridge.memory) == target and {len(f) for f in bridge.programs} == {6} and len(bridge.programs) == SECTOR


def test_it_needs_e2_first(dell, tmp_path, monkeypatch):
    book_with(tmp_path, monkeypatch, ("E0", "E1"))
    target = practice(dell)
    bridge = Real(dell)
    with pytest.raises(flasher.Refused, match="test-sector"):
        engine(bridge).apply(target, dell, tmp_path / "S", review=review_of(tmp_path, dell, target))
    assert not bridge.erased and not bridge.programmed


def test_fwtool_refuses_the_report_of_the_practice_plus_another_sector(dell, tmp_path, book):
    target = flip(practice(dell), 0x300000)  # free flash that fwtool itself would write
    review = review_of(tmp_path, dell, target)
    assert any("programmer-only" in r for r in review.check_images(dell, target))
    bridge = Real(dell)
    with pytest.raises(flasher.Refused):
        engine(bridge).apply(target, dell, tmp_path / "S", review=review)
    assert not bridge.erased and not bridge.programmed and bytes(bridge.memory) == dell


@pytest.mark.parametrize("finish", ["restore", "resume"])
@pytest.mark.parametrize("point", [1, 2, 9, 17])
def test_an_interrupted_write_is_undone_or_finished(dell, tmp_path, book, point, finish):
    """Power lost in the erase (1), in the first, a middle and the last page program."""
    target = practice(dell)
    bridge = Real(dell, Faults(power_loss_at=point))
    with pytest.raises(OSError):
        engine(bridge).apply(target, dell, tmp_path / "S", review=review_of(tmp_path, dell, target))
    assert bytes(bridge.memory) not in (dell, target)
    bridge.reconnect()
    bridge.programs.clear()
    assert getattr(engine(bridge), finish)(tmp_path / "S") == 1
    assert bytes(bridge.memory) == (dell if finish == "restore" else target)
    assert [len(f) for f in bridge.programs] == [FRAME] * 16
    assert set(bridge.erased) == {PAGE_SECTOR} and Journal.load(tmp_path / "S").complete


def test_a_repeated_02_spoils_one_page_of_erased_padding_and_nothing_else(dell, tmp_path, book):
    """The one landing that is not zero-filled flash. The write still finishes; the padding page stays changed."""
    target = practice(dell)
    bridge = Real(dell)
    bridge.repeat_02 = 1
    run = engine(bridge)
    assert run.apply(target, dell, tmp_path / "S", review=review_of(tmp_path, dell, target)) == 1
    assert list(flasher.changed_sectors(target, bytes(bridge.memory))) == [0x02A000]
    assert bridge.memory[:0x02A000] == target[:0x02A000] and bridge.memory[0x02A100:] == target[0x02A100:]
    assert run.post_verify.exact is False and run.post_verify.padding_pages_forgiven == 1
    assert set(bridge.erased) == {PAGE_SECTOR}  # no emergency rewrite of anything below the write floor
    assert engine(bridge).restore(tmp_path / "S") == 1
    assert list(flasher.changed_sectors(dell, bytes(bridge.memory))) == [0x02A000] and set(bridge.erased) == {PAGE_SECTOR}


# -- the command line ----------------------------------------------------------------------------------------------

def test_the_dry_run_insists_on_fast_pages_and_says_sixteen(dell, tmp_path, capsys):
    (tmp_path / "base").write_bytes(dell)
    (tmp_path / "target").write_bytes(practice(dell))
    (tmp_path / "pre.json").write_text(json.dumps(_usb(dell, practice(dell))))
    argv = ["flash", "--base", str(tmp_path / "base"), "--target", str(tmp_path / "target"),
            "--preflight-report", str(tmp_path / "pre.json")]
    assert cli.main(argv) == 1
    assert "--fast-pages" in capsys.readouterr().out
    assert cli.main([*argv, "--session", str(tmp_path / "S"), "--simulate", str(tmp_path / "base"), "--write"]) == 1
    assert (tmp_path / "base").read_bytes() == dell and not (tmp_path / "S").exists()
    capsys.readouterr()
    assert cli.main([*argv, "--fast-pages"]) == 0
    out = capsys.readouterr().out
    assert "whole_page_commands=16" in out and "0xa03000" in out and "'two-reads', 'rehearsal', 'test-sector'" in out
    assert "partition-only" in out
    # another target with --fast-pages says nothing about the practice
    (tmp_path / "other").write_bytes(flip(dell, 0x3B3000))
    assert cli.main(["flash", "--base", str(tmp_path / "base"), "--target", str(tmp_path / "other"), "--fast-pages"]) == 0
    assert "whole_page_commands" not in capsys.readouterr().out


def test_simulate_on_a_copy_of_the_dump_ends_equal_to_the_dump(dell, tmp_path):
    for name in ("base", "chip"):
        (tmp_path / name).write_bytes(dell)
    assert cli.main(["scratch", "--page", "--base", str(tmp_path / "base"), "--out", str(tmp_path / "target")]) == 0
    common = ["--session", str(tmp_path / "S"), "--simulate", str(tmp_path / "chip"), "--fast-pages", "--write"]
    assert cli.main(["flash", "--base", str(tmp_path / "base"), "--target", str(tmp_path / "target"), *common]) == 0
    assert (tmp_path / "chip").read_bytes() == practice(dell)
    assert cli.main(["restore", *common]) == 0
    assert (tmp_path / "chip").read_bytes() == dell
    journal = Journal.load(tmp_path / "S")
    assert journal.complete and journal.restoring and journal.done == [PAGE_SECTOR]


# -- the HDMI repair route -----------------------------------------------------------------------------------------

def test_the_hdmi_writer_puts_the_sector_back(tmp_path):
    """If USB dies mid-practice: `fwtool hdmi recover` with the good image restores exactly this sector (one byte per command;
    its writer never uses fast pages). Synthetic image, as in test_recover_ddc.py."""
    good = tmp_path / "good.bin"
    good.write_bytes(HDMI_BASE)
    half = bytearray(practice(HDMI_BASE))
    half[PAGE_SECTOR + 9 * PAGE:PAGE_SECTOR + SECTOR] = b"\xff" * (7 * PAGE)  # cut after nine pages
    device = held(bytes(half))
    assert recover_ddc.main([str(good), "--link-frames", "3", "--write", "--held"], device=device, sleep=lambda _: None) == 0
    assert device.memory == HDMI_BASE and erases(device) == [PAGE_SECTOR] and device.resets == 1
