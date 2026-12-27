"""`mstarfw fault-sweep`: torn-write/boot-fault matrix of a candidate image against the flash plan's write order,
judged by the Rust emulator's boot judge. Own harness: the command is attached to a private Typer here, so
these tests do not depend on the registry. Synthetic images for the sweep logic and
a fake `emu` stub for the boot judge; one slow, real-image, real-emulator class at the end (skipped unless both the
Dell dump and a built `emu` binary are present).
"""

from __future__ import annotations

import json
import stat
import sys

import pytest
import typer
from typer.testing import CliRunner

from mstarfw.commands import faultsweep as cmd
from mstarfw.core.errors import FormatError
from mstarfw.image import emurun
from mstarfw.image import faultsweep as lib
from mstarfw.image.layout import FLASH_SIZE, SECTOR
from mstarfw.report import validate

app = typer.Typer()
cmd.register(app)
runner = CliRunner()

A, B, C = 0x40000, 0x80000, 0xC0000


def flat(fill: int = 0x00, size: int = FLASH_SIZE) -> bytes:
    return bytes([fill]) * size


def img(fill: int = 0x00, changes=()) -> bytes:
    out = bytearray(flat(fill))
    for addr, val in changes:
        out[addr:addr + SECTOR] = bytes([val]) * SECTOR
    return bytes(out)


# ---------------------------------------------------------------------------------------------------------------
# Pure logic: write order and the torn image for one cut. No judge, no binary, no image on disk.
# ---------------------------------------------------------------------------------------------------------------

def test_write_order_without_family_is_ascending_changed_sectors():
    base = img()
    candidate = img(changes=[(B, 0x22), (A, 0x11)])
    assert lib.write_order_of(base, candidate, None) == [A, B]


def test_write_order_with_family_follows_the_usb_plan_and_drops_refused_sectors():
    from mstarfw import synthetic

    base = synthetic.build_image() + b"\xff" * (FLASH_SIZE - len(synthetic.build_image()))
    open_addr = 0x2E0000  # "free area, zero-filled", an `open` range of the dell-up2718q policy
    candidate = bytearray(base)
    candidate[open_addr:open_addr + SECTOR] = b"\x11" * SECTOR
    candidate[0x10:0x20] = b"\x99" * 16  # inside the descriptor sector: `refuse` (below 0x30000)
    order = lib.write_order_of(base, bytes(candidate), "dell-up2718q")
    assert order == [open_addr]  # the refused sector at 0x0 is excluded from the write order


def test_build_case_image_torn_mid_sector():
    base = img()
    candidate = img(changes=[(A, 0x11)])
    out = lib.build_case_image(base, candidate, [A], 0, 0x100, 0xFF)
    assert out[:A] == base[:A]
    assert out[A:A + 0x100] == candidate[A:A + 0x100]
    assert out[A + 0x100:A + SECTOR] == b"\xff" * (SECTOR - 0x100)
    assert out[A + SECTOR:] == base[A + SECTOR:]


def test_build_case_image_earlier_sectors_already_candidate_later_still_base():
    base = img()
    candidate = img(changes=[(A, 0x11), (B, 0x22)])
    out = lib.build_case_image(base, candidate, [A, B], 1, 0x200, 0x00)
    assert out[A:A + SECTOR] == candidate[A:A + SECTOR]  # earlier in the order: already fully written
    assert out[B:B + 0x200] == candidate[B:B + 0x200]  # the torn sector: candidate up to the cut
    assert out[B + 0x200:B + SECTOR] == b"\x00" * (SECTOR - 0x200)  # then the fill
    assert out[:A] == base[:A] and out[A + SECTOR:B] == base[A + SECTOR:B] and out[B + SECTOR:] == base[B + SECTOR:]


def test_build_case_image_rejects_a_cut_outside_one_sector():
    with pytest.raises(FormatError):
        lib.build_case_image(img(), img(), [A], 0, SECTOR + 1, 0xFF)


# ---------------------------------------------------------------------------------------------------------------
# The sweep's orchestration: case count, labels, ordering and `at_risk`, with a recording stub judge.
# ---------------------------------------------------------------------------------------------------------------

class RecordingJudge:
    """Returns `app` for every call except the ones in `bad_at` (0-based call index across the whole sweep)."""

    def __init__(self, bad_at: set[int] = frozenset()):
        self.images: list[bytes] = []
        self.bad_at = bad_at

    def __call__(self, image: bytes) -> lib.Outcome:
        idx = len(self.images)
        self.images.append(image)
        return lib.Outcome(lib.CRC_LOOP, "stub", idx) if idx in self.bad_at else lib.Outcome(lib.APP, "", idx)


def test_sweep_case_count_and_labels():
    base = img()
    candidate = img(changes=[(A, 0x11), (B, 0x22)])
    judge = RecordingJudge()
    res = lib.sweep(base, candidate, judge, cuts=(0x0, 0x200), zero_fill_cut=None)
    # 1 base + 2 sectors x 2 cuts + 1 candidate
    assert len(judge.images) == 6
    labels = [r.case.label for r in res.results]
    assert labels == ["base (nothing written yet)", f"sector {A:#x} torn at 0x0", f"sector {A:#x} torn at 0x200",
                      f"sector {B:#x} torn at 0x0", f"sector {B:#x} torn at 0x200", "candidate (write completed)"]
    assert res.changed_sectors == res.swept_sectors == 2 and not res.truncated
    assert res.base_sha256 and res.candidate_sha256 and res.base_sha256 != res.candidate_sha256


def test_sweep_at_risk_filters_endpoints_out_and_finds_the_bad_case():
    base = img()
    candidate = img(changes=[(A, 0x11), (B, 0x22)])
    judge = RecordingJudge(bad_at={3})  # sector B, first cut
    res = lib.sweep(base, candidate, judge, cuts=(0x0, 0x200), zero_fill_cut=None)
    assert [r.case.label for r in res.at_risk] == [f"sector {B:#x} torn at 0x0"]
    assert res.at_risk[0].outcome.result == lib.CRC_LOOP


def test_sweep_zero_fill_adds_one_case_per_sector():
    base, candidate = img(), img(changes=[(A, 0x11)])
    res = lib.sweep(base, candidate, RecordingJudge(), cuts=(0x0,), zero_fill_cut=0x800)
    assert [r.case.label for r in res.results] == ["base (nothing written yet)", f"sector {A:#x} torn at 0x0",
                                                    f"sector {A:#x} torn at 0x800 with zeros", "candidate (write completed)"]
    assert res.results[2].case.fill == lib.ZERO and res.results[1].case.fill == lib.ERASED


def test_sweep_sectors_filter_restricts_to_a_subset():
    base = img()
    candidate = img(changes=[(A, 0x11), (B, 0x22)])
    res = lib.sweep(base, candidate, RecordingJudge(), sectors=[B], cuts=(0x0,), zero_fill_cut=None)
    assert res.changed_sectors == 2 and res.swept_sectors == 1
    assert [r.case.sector for r in res.results if r.case.sector is not None] == [B]


def test_sweep_sectors_filter_rejects_an_untouched_sector():
    base = img()
    candidate = img(changes=[(A, 0x11)])
    with pytest.raises(FormatError):
        lib.sweep(base, candidate, RecordingJudge(), sectors=[C], cuts=(0x0,))


def test_sweep_max_sectors_truncates_in_write_order():
    base = img()
    candidate = img(changes=[(A, 0x11), (B, 0x22), (C, 0x33)])
    res = lib.sweep(base, candidate, RecordingJudge(), cuts=(0x0,), zero_fill_cut=None, max_sectors=2)
    assert res.truncated and res.swept_sectors == 2 and res.changed_sectors == 3
    assert {r.case.sector for r in res.results if r.case.sector is not None} == {A, B}


def test_sweep_rejects_images_of_the_wrong_length():
    with pytest.raises(FormatError):
        lib.sweep(b"\x00" * 10, img(), RecordingJudge())


# ---------------------------------------------------------------------------------------------------------------
# `default_boot_judge` against a fake `emu` binary: parses the real exit-0 milestone line and the real exit-1
# `emu: emulation stopped: ...` message exactly as `boot_faults.rs` classifies them.
# ---------------------------------------------------------------------------------------------------------------

STUB = r'''#!{py}
import sys
flash = sys.argv[2]
marker = open(flash, "rb").read(1)
if marker == b"C":
    sys.stderr.write("emu: emulation stopped: crc loop: 0xdeadbeef over flash 0x30080+0x12e3f4 (pc 0x01000100, icount 12345)\n")
    sys.exit(1)
if marker == b"S":
    sys.stderr.write("emu: emulation stopped: stuck: FirmwareAssert: file.c (line 42) (pc 0x00123456, icount 999)\n")
    sys.exit(1)
if marker == b"X":
    sys.stderr.write("emu: emulation stopped: no memory at 0x00000000 (Word) (pc 0x00000000, icount 1)\n")
    sys.exit(1)
print("stage2   entry at icount        11039  pc 0x01000100")
print("prefix   entry at icount        12000  pc 0x01000200")
print("app      entry at icount        22222  pc 0x0029dd5b")
'''


@pytest.fixture()
def fake_emu(tmp_path):
    p = tmp_path / "fake_emu"
    p.write_text(STUB.format(py=sys.executable))
    p.chmod(p.stat().st_mode | stat.S_IXUSR)
    return p


def marked(byte: bytes) -> bytes:
    return byte + flat()[1:]


def test_default_boot_judge_app(fake_emu):
    out = lib.default_boot_judge(fake_emu, timeout=5)(marked(b"A"))
    assert out == lib.Outcome(lib.APP, "", 22222)


def test_default_boot_judge_crc_loop(fake_emu):
    out = lib.default_boot_judge(fake_emu, timeout=5)(marked(b"C"))
    assert out.result == lib.CRC_LOOP and out.detail == "0xdeadbeef over flash 0x30080+0x12e3f4" and out.instructions == 12345


def test_default_boot_judge_assert(fake_emu):
    out = lib.default_boot_judge(fake_emu, timeout=5)(marked(b"S"))
    assert out.result == lib.ASSERT and out.detail == "FirmwareAssert: file.c (line 42)" and out.instructions == 999


def test_default_boot_judge_other(fake_emu):
    out = lib.default_boot_judge(fake_emu, timeout=5)(marked(b"X"))
    assert out.result == lib.OTHER and "no memory at" in out.detail and out.instructions == 1


def test_default_boot_judge_rejects_wrong_sized_image(fake_emu):
    with pytest.raises(FormatError):
        lib.default_boot_judge(fake_emu, timeout=5)(b"\x00" * 10)


# ---------------------------------------------------------------------------------------------------------------
# The CLI command end to end, against the fake `emu` binary (`--emu-binary`, no EMU_BIN needed).
# ---------------------------------------------------------------------------------------------------------------

def test_cli_safe_when_nothing_torn_changes_the_marker_byte(fake_emu, tmp_path):
    base = marked(b"A")
    candidate = bytearray(base)
    candidate[A:A + SECTOR] = b"\x11" * SECTOR  # far from byte 0: the marker never changes
    base_p, cand_p = tmp_path / "base.bin", tmp_path / "candidate.bin"
    base_p.write_bytes(base)
    cand_p.write_bytes(bytes(candidate))
    r = runner.invoke(app, [str(cand_p), "--reference", str(base_p), "--emu-binary", str(fake_emu), "--zero-fill-cut", "", "--format", "json"])
    assert r.exit_code == 0, r.output
    doc = json.loads(r.stdout)
    assert validate(doc) == []
    assert doc["data"]["swept_sectors"] == 1
    assert all(res["result"] == "app" for res in doc["data"]["results"])


def test_cli_at_risk_when_the_torn_sector_covers_the_marker_byte(fake_emu, tmp_path):
    base = marked(b"A")
    candidate = marked(b"C")  # sector 0 differs, including byte 0 itself
    base_p, cand_p = tmp_path / "base.bin", tmp_path / "candidate.bin"
    base_p.write_bytes(base)
    cand_p.write_bytes(candidate)
    r = runner.invoke(app, [str(cand_p), "--reference", str(base_p), "--emu-binary", str(fake_emu),
                            "--sectors", "0x0", "--cut", "0x0", "--cut", "0x200", "--zero-fill-cut", "", "--format", "json"])
    assert r.exit_code == 1, r.output
    doc = json.loads(r.stdout)
    assert validate(doc) == []
    by_label = {res["label"]: res["result"] for res in doc["data"]["results"]}
    assert by_label["base (nothing written yet)"] == "app"
    assert by_label["sector 0x0 torn at 0x0"] == "app"  # cut 0: the torn sector is all fill, byte 0 is not 'C' yet
    assert by_label["sector 0x0 torn at 0x200"] == "crc-loop"  # cut > 0: byte 0 is already candidate's 'C'
    assert by_label["candidate (write completed)"] == "crc-loop"


def test_cli_text_and_md_render(fake_emu, tmp_path):
    base_p, cand_p = tmp_path / "base.bin", tmp_path / "candidate.bin"
    base_p.write_bytes(marked(b"A"))
    cand_p.write_bytes(marked(b"C"))
    for fmt in ("text", "md"):
        r = runner.invoke(app, [str(cand_p), "--reference", str(base_p), "--emu-binary", str(fake_emu),
                                "--sectors", "0x0", "--cut", "0x200", "--zero-fill-cut", "", "--format", fmt, "--no-color"])
        assert r.exit_code == 1 and "crc-loop" in r.stdout and "sector 0x0 torn at 0x200" in r.stdout


def test_cli_html_renders(fake_emu, tmp_path):
    base_p, cand_p = tmp_path / "base.bin", tmp_path / "candidate.bin"
    base_p.write_bytes(marked(b"A"))
    cand_p.write_bytes(marked(b"A"))
    r = runner.invoke(app, [str(cand_p), "--reference", str(base_p), "--emu-binary", str(fake_emu), "--format", "html"])
    assert r.exit_code == 0 and "<html" in r.stdout


def test_cli_rejects_a_sector_the_write_does_not_touch(fake_emu, tmp_path):
    base_p, cand_p = tmp_path / "base.bin", tmp_path / "candidate.bin"
    base_p.write_bytes(marked(b"A"))
    cand_p.write_bytes(marked(b"A"))
    r = runner.invoke(app, [str(cand_p), "--reference", str(base_p), "--emu-binary", str(fake_emu), "--sectors", str(C)])
    assert r.exit_code == 3 and "not a sector" in r.stderr


@pytest.mark.golden
def test_golden_formats(fake_emu, tmp_path, golden):
    base_p, cand_p = tmp_path / "base.bin", tmp_path / "candidate.bin"
    base_p.write_bytes(marked(b"A"))
    cand_p.write_bytes(marked(b"C"))
    for fmt in ("text", "md"):
        r = runner.invoke(app, [str(cand_p), "--reference", str(base_p), "--emu-binary", str(fake_emu),
                                "--sectors", "0x0", "--cut", "0x0", "--cut", "0x200", "--zero-fill-cut", "", "--format", fmt, "--no-color"])
        golden.compare(f"faultsweep/sweep-{fmt}", f"exit={r.exit_code}\n{r.stdout}")
    golden.assert_ok()


# ---------------------------------------------------------------------------------------------------------------
# Real image, real emulator: skipped unless both the Dell dump and a built `emu` binary are present. No Ghidra and
# no `patched_diff.json` regeneration are needed (the recorded reference shows every torn or stale-CRC case in the
# loader sector as `crc-loop`, whatever was torn or changed there; this reproduces that pattern on the real dump).
# ---------------------------------------------------------------------------------------------------------------

@pytest.mark.slow
@pytest.mark.needs_emu
def test_real_torn_loader_sector_and_a_stale_crc_candidate_both_crc_loop(dell_bytes):
    """Matches the reference pattern for the loader sector (every one of its torn-sector cases is `crc-loop`,
    see emulator-rs), and a candidate with a stale CRC shows a changed outcome."""
    try:
        binary = emurun.locate()
    except emurun.EmuError:
        pytest.skip("emu binary not built")
    candidate = bytearray(dell_bytes)
    candidate[0x30100] ^= 1  # one bit inside the boot-checked range, in the loader sector 0x30000
    judge = lib.default_boot_judge(binary, timeout=300)
    res = lib.sweep(dell_bytes, bytes(candidate), judge, sectors=[0x30000], cuts=lib.CUT_POINTS, zero_fill_cut=0x800, max_sectors=1)
    by_label = {r.case.label: r.outcome.result for r in res.results}
    assert by_label["base (nothing written yet)"] == lib.APP
    for cut in lib.CUT_POINTS:
        assert by_label[f"sector 0x30000 torn at {cut:#x}"] == lib.CRC_LOOP, cut
    assert by_label["sector 0x30000 torn at 0x800 with zeros"] == lib.CRC_LOOP
    assert by_label["candidate (write completed)"] == lib.CRC_LOOP  # the stale CRC: a changed outcome vs. the clean base
