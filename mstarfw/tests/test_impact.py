"""`mstarfw impact`: synthetic images, executed sets written by hand or by a stub `emu trace`; goldens in tests/golden/impact/.
Own harness (a private Typer app), so these pass before the command is registered."""

import json
import stat
import sys

import pytest
import typer
from typer.testing import CliRunner

import patchlib
from mstarfw.commands import impact as cmd
from mstarfw.core.errors import MstarfwError
from mstarfw.image import emurun, impact, patchfile, patchrun
from mstarfw.image.model import FirmwareImage
from mstarfw.report import validate

app = typer.Typer()
cmd.register(app)
runner = CliRunner()

BOOT_OFF, DEAD_OFF, LEN = 100, 3000, 6  # a boot-path function and an unreachable one inside the synthetic application


def patch_text(data: bytes) -> str:
    img = FirmwareImage.parse(data)
    flip = lambda b: bytes(x ^ 0xFF for x in b).hex()
    rows = []
    for off in (BOOT_OFF, DEAD_OFF):
        old = img.app.content[off:off + LEN]
        rows.append(("app", f"offset = {off}", old.hex(), flip(old)))
    return patchlib.toml(data, edits=rows, crc=False)


def executed(*offsets, length=2) -> dict:
    """An `emu trace --executed` document with 2-byte instructions at the given application offsets."""
    return {"image": "x", "keys": [[impact.APP_BASE + o, "ab" * length] for o in offsets]}


@pytest.fixture()
def files(tmp_path):
    data = patchlib.image()
    img, patch = tmp_path / "orig.bin", tmp_path / "p.toml"
    img.write_bytes(data)
    patch.write_text(patch_text(data))
    boot = tmp_path / "boot.json"
    boot.write_text(json.dumps(executed(BOOT_OFF + 2)))  # an instruction inside the first changed range
    return img, patch, boot


def invoke(*args):
    return runner.invoke(app, [str(a) for a in args])


def test_boot_path_executed_and_unreachable_untested(files):
    img, patch, boot = files
    r = invoke(img, "--patch", patch, "--no-run", "--executed-from", boot, "--json")
    assert r.exit_code == 1, r.output
    doc = json.loads(r.stdout)
    assert validate(doc) == []
    by = {c["offset"]: c for c in doc["data"]["changes"]}
    assert by[BOOT_OFF]["status"] == "executed" and by[BOOT_OFF]["instructions"] == 1 and by[BOOT_OFF]["address"] == impact.APP_BASE + BOOT_OFF
    assert by[DEAD_OFF]["status"] == "untested" and by[DEAD_OFF]["instructions"] == 0
    assert doc["data"]["emulator_core"] == "rust" and doc["data"]["counts"]["untested"] == 1
    assert any(f["code"] == "untested-path" and f["severity"] == "warn" for f in doc["findings"])


def test_all_executed_exits_zero(files, tmp_path):
    img, patch, boot = files
    both = tmp_path / "both.json"
    both.write_text(json.dumps(executed(BOOT_OFF, DEAD_OFF + 5)))
    r = invoke(img, "--patch", patch, "--no-run", "--executed-from", both, "--json")
    assert r.exit_code == 0, r.output
    counts = json.loads(r.stdout)["data"]["counts"]
    assert (counts["executed"], counts["untested"], counts["data"]) == (2, 0, 0) and counts["unmapped"] > 0  # header fix-ups of the writer


def test_overlap_edges():
    c = [impact.Change("app", "code", 10, 4)]
    a = impact.APP_BASE
    edge = lambda start, n: impact.judge(c, {"r": [(a + start, n)]})[0]
    assert edge(8, 2).status == "untested"  # ends exactly where the change starts
    assert edge(9, 2).status == "executed" and edge(9, 2).covered == 1  # 4-byte read of one byte
    assert edge(13, 4).status == "executed" and edge(14, 4).status == "untested"
    assert edge(0, 4).status == "untested"
    v = impact.judge(c, {"r1": [(a + 10, 2)], "r2": [(a + 12, 2)], "r3": []})[0]
    assert v.runs == ["r1", "r2"] and v.covered == 4 and v.hits == 2


def test_changes_by_kind():
    synth = patchlib.image()
    img = FirmwareImage.parse(synth)
    p = patchfile.parse(patch_text(synth))
    new = FirmwareImage.parse(patchrun.run(synth, p, acknowledge_signature=True).out)
    chs = impact.changes(img, new)
    assert [(c.target, c.kind, c.offset, c.length) for c in chs if c.kind == "code"] == [("app", "code", BOOT_OFF, LEN), ("app", "code", DEAD_OFF, LEN)]
    assert impact.changes(img, img) == []
    other = patchlib.toml(synth)  # edits the application and partition 0820: the second is data, never judged executed
    new2 = FirmwareImage.parse(patchrun.run(synth, patchfile.parse(other), acknowledge_signature=True).out)
    kinds = {c.kind for c in impact.changes(img, new2)}
    assert "data" in kinds and "code" in kinds
    vs = impact.judge(impact.changes(img, new2), {})
    assert {v.change.kind: v.status for v in vs} == {"code": "untested", "data": "data", "boot": "unmapped"}


def test_function_names_from_index(files, tmp_path):
    img, patch, boot = files
    tsv = tmp_path / "index.tsv"
    base = impact.APP_BASE - impact.LABEL_SHIFT
    tsv.write_text(f"address\tsize\tname\n{base + 64:#x}\t128\tboot_fn\n")
    r = invoke(img, "--patch", patch, "--no-run", "--executed-from", boot, "--index", tsv, "--json")
    by = {c["offset"]: c for c in json.loads(r.stdout)["data"]["changes"]}
    assert by[BOOT_OFF]["function"] == "boot_fn+0x24" and by[DEAD_OFF]["function"] == "(no function)"


def test_bad_inputs(files, tmp_path):
    img, patch, boot = files
    assert invoke(img, "--no-run", "--executed-from", boot).exit_code == 3  # neither --patch nor --patched
    assert invoke(img, "--patch", patch, "--no-run").exit_code == 3
    bad = tmp_path / "bad.json"
    bad.write_text("{}")
    assert invoke(img, "--patch", patch, "--no-run", "--executed-from", bad).exit_code == 3
    assert invoke(img, "--patch", patch, "--patched", img, "--no-run", "--executed-from", boot).exit_code == 3


@pytest.mark.parametrize("fmt", ["text", "json", "md", "html"])
def test_formats(files, fmt):
    img, patch, boot = files
    r = invoke(img, "--patch", patch, "--no-run", "--executed-from", boot, "--format", fmt)
    assert r.exit_code == 1 and "untested" in r.stdout


STUB = r'''#!{py}
import json, os, sys
a = sys.argv[1:]
assert a[0] == "trace" and "--executed" in a
sys.stdout.write("ended time  pc 0x00264bc1  icount 9  executed 1 addresses\n")
core = os.environ.get("EMULATOR_CORE")
if os.environ.get("FAKE_EMU_STOP"):
    sys.stderr.write("emu: emulation stopped: no memory at 0xfffffffc (Word) (pc 0x%x, icount 5)\n" % ({base} + {boot})); sys.exit(1)
sig = "dp4k60" in a
keys = [[{base} + {boot}, "abcd"]] + ([[{base} + {dead}, "abcd"]] if sig else [])
json.dump({{"image": "x", "core": core, "keys": keys}}, open(a[a.index("--executed") + 1], "w"))
'''


def test_trace_runs_stub_with_rust_core(tmp_path):
    stub = tmp_path / "emu"
    stub.write_text(STUB.format(py=sys.executable, base=impact.APP_BASE, boot=BOOT_OFF, dead=DEAD_OFF))
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    image = tmp_path / "p.bin"
    with open(image, "wb") as f:
        f.truncate(emurun.FLASH_SIZE)
    runs = {}
    for spec in impact.default_runs(2):
        runs[spec.name], line = impact.trace(stub, image, spec, emurun.Settings())
        assert line.startswith("ended time")
    assert list(runs) == ["boot+2 ticks", "boot+2 ticks, dp4k60 signal"] and [len(v) for v in runs.values()] == [1, 2]
    vs = impact.judge([impact.Change("app", "code", BOOT_OFF, LEN), impact.Change("app", "code", DEAD_OFF, LEN)], runs)
    assert [(v.status, v.runs) for v in vs] == [("executed", list(runs)), ("executed", ["boot+2 ticks, dp4k60 signal"])]
    small = tmp_path / "small.bin"
    small.write_bytes(b"x")
    with pytest.raises(emurun.EmuError, match="16 MiB"):
        impact.trace(stub, small, impact.default_runs()[0], emurun.Settings())


def test_faulting_run_reports_stop_pc(tmp_path, monkeypatch):
    stub = tmp_path / "emu"
    stub.write_text(STUB.format(py=sys.executable, base=impact.APP_BASE, boot=BOOT_OFF, dead=DEAD_OFF))
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    image = tmp_path / "p.bin"
    with open(image, "wb") as f:
        f.truncate(emurun.FLASH_SIZE)
    monkeypatch.setenv("FAKE_EMU_STOP", "1")
    insns, note = impact.trace(stub, image, impact.default_runs()[0], emurun.Settings())
    assert insns == [(impact.APP_BASE + BOOT_OFF, impact.MAX_INSN)] and note.startswith(impact.STOPPED) and "only the stop pc" in note
    v = impact.judge([impact.Change("app", "code", BOOT_OFF + 2, 1)], {"r": insns})[0]
    assert v.status == "executed"
    rep = cmd.build_report([impact.Change("app", "code", BOOT_OFF, 1)], {"r": insns}, {"r": note}, "x")
    assert [f.code for f in rep.findings if f.severity == "warn"] == ["run-stopped"]


def test_missing_binary_is_input_error(files, monkeypatch, tmp_path):
    img, patch, _ = files
    monkeypatch.setenv("EMU_BIN", str(tmp_path / "nope"))
    r = invoke(img, "--patch", patch)
    assert r.exit_code == 3 and "emu binary" in r.stderr


@pytest.mark.golden
def test_golden_impact(golden, files, tmp_path):
    img, patch, boot = files
    rows = {"text": [], "json": ["--json"], "md": ["--format", "md"], "html": ["--format", "html"]}
    for label, extra in rows.items():
        r = invoke(img, "--patch", patch, "--no-run", "--executed-from", boot, *extra)
        golden.compare(f"impact/synthetic-{label}", f"exit={r.exit_code}\n--stdout--\n{r.stdout}\n--stderr--\n{r.stderr}")
    golden.assert_ok()


def test_rejects_unknown_executed_document():
    with pytest.raises(MstarfwError):
        impact.parse_executed({"keys": "nope"})
