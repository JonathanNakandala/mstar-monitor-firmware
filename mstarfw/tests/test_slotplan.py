"""`mstarfw slot plan|verify`: synthetic Dell-shaped images, goldens in tests/golden/slot/ (own harness, no registry needed).
Dell-image tests need the dump; the Rust judge tests also need the emu binary. Nothing here writes a flash."""

import json
import struct
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

from imagelib import DELL
from mstarfw import synthetic
from mstarfw.commands import slot as cmd
from mstarfw.core.checksums import crc32_boot
from mstarfw.core.errors import FormatError
from mstarfw.image import emurun
from mstarfw.image import slotplan as lib

app = typer.Typer()
cmd.register(app)
runner = CliRunner()
pytestmark = pytest.mark.golden


def run(*args):
    return runner.invoke(app, ["slot", *[str(a) for a in args]])


@pytest.fixture()
def img() -> bytes:
    """Synthetic Dell-shaped image made loader-valid: the start magic the real prefix carries at +0x1100."""
    d = bytearray(synthetic.build_image())
    struct.pack_into("<I", d, 0x30080 + lib.START_AT, lib.START_MAGIC)
    return bytes(d)


@pytest.fixture()
def img_file(img, tmp_path):
    p = tmp_path / "synth.bin"
    p.write_bytes(img)
    return p


def test_plan_numbers_follow_the_arithmetic(img):
    pl = lib.plan(img)
    length = struct.unpack_from("<I", img, 0x30080 + lib.LENGTH_AT)[0]
    copy = bytearray(img[0x30080:0x30080 + length])
    struct.pack_into("<I", copy, lib.POINTER_AT, 0x2D0040)
    assert pl.ok and not [f for f in pl.findings if f[0] != "info"]
    assert (pl.prefix, pl.end, pl.pointer, pl.load, pl.load_end) == (0x2D1080, 0x2D1080 + length, 0x2D0040, 0x200000, 0x200000 + length)
    assert pl.crc == crc32_boot(bytes(copy)) and pl.words() == [pl.prefix, 0x200000, 0x200000 + length, pl.end, 0, pl.crc, 0, 0]
    assert pl.header[0x40:0x44] == b"\xcd\xab\xaa\x55" and pl.header[0x20:0x40] == b"\xff" * 0x20 and len(pl.header) == 4096


def test_plan_never_touches_the_input(img):
    before = bytes(img)
    pl = lib.plan(img)
    lib.apply(img, pl)
    assert img == before


def test_good_slot_verifies_and_boots_slot_b(img):
    out = lib.apply(img, lib.plan(img))
    v = lib.verify(out)
    assert (v.state, v.boots) == ("good", "slot B") and all(s[3] for s in v.steps)
    assert lib.verify(lib.apply(img, lib.plan(img), arm=False)).state == "dormant"


def test_blank_and_crc_bad_slots_are_rejected(img):
    pl = lib.plan(img)
    good = lib.apply(img, pl)
    armed_blank = bytearray(img.ljust(lib.FLASH, b"\xff"))
    struct.pack_into("<I", armed_blank, 0x10018, 0x2D0000)
    for blank in (bytes(armed_blank), bytes(armed_blank[:0x2D0000]) + bytes(lib.FLASH - 0x2D0000)):
        v = lib.verify(blank)
        assert (v.state, v.boots) == ("blank", "primary"), v.reason
    bad = bytearray(good)
    bad[pl.prefix + 0x3800 + 5] ^= 0x10
    v = lib.verify(bytes(bad))
    assert (v.state, v.boots) == ("crc-bad", "primary") and v.slot["crc_stored"] != v.slot["crc_computed"]


@pytest.mark.parametrize("patch,why", [
    (lambda b, pl: struct.pack_into("<I", b, pl.base + 0x40, 0), "end magic"),
    (lambda b, pl: struct.pack_into("<I", b, pl.prefix + lib.START_AT, 0), "start magic"),
    (lambda b, pl: b.__setitem__(pl.prefix + lib.MARKER_AT, 0), "marker"),
    (lambda b, pl: struct.pack_into("<I", b, pl.base, 0x1000), "range"),
])
def test_each_loader_test_rejects(img, patch, why):
    pl = lib.plan(img)
    b = bytearray(lib.apply(img, pl))
    patch(b, pl)
    v = lib.verify(bytes(b))
    assert v.state == "rejected" and why in v.reason, v.reason


def test_plan_refusals(img):
    assert not lib.plan(img, 0x3FE000).ok  # slot would pass 4 MB
    assert not lib.plan(img, 0x2D0010).ok  # not sector aligned
    low = bytearray(img.ljust(lib.FLASH, b"\xff"))
    low[0x2D2000] = 0x55
    assert [f[1] for f in lib.plan(bytes(low)).findings if f[0] == "fail"] == ["free-flash"]
    mod = bytearray(img.ljust(lib.FLASH, b"\xff"))
    mod[0x374000:0x374004] = b"AEMD"
    assert "module" in [f[1] for f in lib.plan(bytes(mod)).findings]
    bad = bytearray(img)
    struct.pack_into("<I", bad, 0x30080 + lib.LENGTH_AT, 0x3FD9)
    assert "copy-length" in [f[1] for f in lib.plan(bytes(bad)).findings]
    with pytest.raises(FormatError):
        lib.apply(bytes(bad), lib.plan(bytes(bad)))
    with pytest.raises(FormatError):
        lib.plan(b"\x00" * 100000)


def test_erase_count_reads_zero_sectors(img):
    z = bytearray(img.ljust(lib.FLASH, b"\xff"))
    z[0x2D0000:] = bytes(lib.FLASH - 0x2D0000)
    assert len(lib.plan(bytes(z)).erase) == (lib.plan(bytes(z)).end - 1) // 4096 - 0x2D0 + 1
    assert lib.plan(img).erase == []


def fake_emu(monkeypatch):
    """A stand-in for the emu binary: the DRAM digest depends on whether the loader would take the slot (the real judge compares it with the twin)."""
    def run_emu(binary, args, timeout, ok=(0,)):
        data = Path(args[1]).read_bytes()
        if args[0] == "boot":
            return "app      entry at icount 7 pc 0x1\n"
        used = lib.verify(data).boots == "slot B"
        return json.dumps({"icount": 10 if used else 11, "dram_sha256": ("b" if used else "a") * 64})
    monkeypatch.setattr(lib.emurun, "run_emu", run_emu)


def test_judge_with_fake_binary(img, monkeypatch, tmp_path):
    fake_emu(monkeypatch)
    pl = lib.plan(img)
    j = lib.judge(lib.apply(img, pl), emurun.Path("emu"), workdir=tmp_path)
    assert j["slot_used"] and j["app"] and list(tmp_path.iterdir()) == []
    assert not lib.judge(lib.apply(img, pl, arm=False), emurun.Path("emu"), workdir=tmp_path)["slot_used"]
    with pytest.raises(emurun.EmuError):
        lib.judge(img, emurun.Path("emu"))


def test_cli_plan_all_formats_and_goldens(golden, img_file, tmp_path):
    for fmt in ("text", "md", "html", "json"):
        r = run("plan", img_file, "--format", fmt)
        assert r.exit_code == 0, r.stdout
        golden.compare(f"slot/plan-{fmt}", r.stdout if fmt != "json" else json.dumps(json.loads(r.stdout), indent=1))
    d = json.loads(run("plan", img_file, "--json").stdout)
    assert d["command"] == "slot plan" and d["data"]["slot_prefix"] == 0x2D1080 and d["data"]["armed_model"]["state"] == "good"
    golden.assert_ok()


def test_cli_verify_goldens_and_no_write(golden, img, img_file, tmp_path):
    before = img_file.read_bytes()
    golden.compare("slot/verify-dormant-text", run("verify", img_file).stdout)
    r = run("verify", img_file, "--preview-armed", "--format", "md")
    assert r.exit_code == 1 and "blank" in r.stdout  # armed in memory, free flash still erased: a warn
    golden.compare("slot/verify-preview-md", r.stdout)
    armed = tmp_path / "armed.bin"
    armed.write_bytes(lib.apply(img, lib.plan(img)))
    r = run("verify", armed, "--format", "html")
    assert r.exit_code == 0 and "good" in r.stdout
    golden.compare("slot/verify-good-html", r.stdout)
    assert img_file.read_bytes() == before and sorted(p.name for p in tmp_path.iterdir()) == ["armed.bin", "synth.bin"]
    golden.assert_ok()


def test_cli_out_never_overwritten_and_bad_input(img_file, tmp_path):
    out = tmp_path / "plan.txt"
    assert run("plan", img_file, "--out", out).exit_code == 0 and out.exists()
    assert run("plan", img_file, "--out", out).exit_code == 3
    junk = tmp_path / "junk.bin"
    junk.write_bytes(b"\x00" * 4096)
    assert run("plan", junk).exit_code == 3
    assert run("plan", img_file, "--base", "0x2d0010").exit_code == 1
    assert run("plan", img_file, "--base", "zz").exit_code == 2


# ---- the Dell image: worked numbers, the Rust boot judge ----
@pytest.fixture(scope="module")
def dell():
    if not DELL.exists():
        pytest.skip("Dell flash dump absent")
    return DELL.read_bytes()


def test_dell_plan_reproduces_the_worked_numbers(dell):
    pl = lib.plan(dell)
    assert pl.ok
    assert (pl.base, pl.prefix, pl.load, pl.load_end, pl.end, pl.length) == (0x2D0000, 0x2D1080, 0x200000, 0x32E3F4, 0x3FF474, 0x12E3F4)
    assert 0x400000 - pl.end == 0xB8C and pl.pointer == 0x2D0040 and pl.window == 0x7B0000 and pl.armed_word == 0
    assert struct.unpack_from("<I", dell, 0x30080 + lib.POINTER_AT)[0] == 0x3800  # the stock pointer: stock fails the end-magic test
    assert lib.verify(dell).state == "dormant"


def test_dell_judge_accepts_good_rejects_blank_and_crc_bad(dell):
    try:
        binary = emurun.locate()
    except emurun.EmuError:
        pytest.skip("emu binary absent")
    rep = cmd.build_plan(dell, "dell", 0x2D0000, judge=True, timeout=120)
    judged = {r["case"]: r for r in rep.data["judge"]}
    assert len(judged) == 3 and all(r["agree"] for r in judged.values()), rep.all_findings()
    assert judged["good slot B"]["judge"]["slot_used"] and judged["good slot B"]["judge"]["app"]
    for name in ("blank slot (stock free flash)", "CRC-bad slot B"):
        assert not judged[name]["judge"]["slot_used"] and judged[name]["judge"]["app"], "falls back to the primary and still boots"
    assert binary.exists()
