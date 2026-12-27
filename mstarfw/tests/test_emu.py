"""`mstarfw emu run|scenario|compare-patch` against a fake `emu` stub script; one optional test with the real binary."""

import json
import os
import stat
import sys

import pytest
from typer.testing import CliRunner

from imagelib import DELL
from mstarfw.cli import app
from mstarfw.image import emurun
from mstarfw.report import validate

runner = CliRunner()

STUB = r'''#!{py}
"""Fake emu: behaviour depends on the first byte of the flash image (A or B) and on FAKE_EMU_MODE."""
import json, os, sys, time
a = sys.argv[1:]
mode = os.environ.get("FAKE_EMU_MODE", "")
if mode == "hang":
    time.sleep(30)
if mode == "fail":
    sys.stderr.write("boom: bad thing\n"); sys.exit(2)
sub = a[0]
flash = a[a.index("--flash") + 1] if "--flash" in a else a[1]
b = open(flash, "rb").read(1) == b"B"
if sub == "boot":
    print("stage2   entry at icount        11039  pc 0x01000100")
    print("app      entry at icount " + ("    68349998" if b else "    68349997") + "  pc 0x0029dd5b")
elif sub == "run":
    if mode == "garbage":
        print("not json"); sys.exit(0)
    print(json.dumps({{"phase": "app", "pc": 2509761, "icount": 300 + b, "interrupts": 5, "dram_sha256": ("b" if b else "a") * 64, "sram_sha256": "c" * 64, "tag": "run"}}))
elif sub == "ddc":
    print(json.dumps({{"tag": "ddc:start"}}))
    for i, m in enumerate(x for k, x in zip(a, a[1:]) if k == "--msg"):
        print(json.dumps({{"tag": "ddc:%d" % i, "sent": m, "reply": "8802" + ("ff" if b else "00"), "ended": "replied", "hung_at": None, "dram_sha256": "d" * 64}}))
elif sub == "scenario":
    row = a[-1]
    print(json.dumps({{"rows": [row], "ended": "time", "ticks_run": 100, "icount": 9, "digest": "x", "strict_clean": True, "stop": None, "unlisted": [],
        "ui": [{{"tick": 0, "state": 16}}] + ([{{"tick": 50, "state": 18}}] if b else []), "registers_used": {{"total": 2}},
        "served": {{"registers": [{{"register": "reg one", "reads": 3 + b, "writes": 0, "bytes": 1}}, {{"register": "reg two", "reads": 1, "writes": 1, "bytes": 1}}]}}}}))
    sys.exit(1 if mode == "strict" else 0)
'''


@pytest.fixture()
def fake_emu(tmp_path, monkeypatch):
    p = tmp_path / "fake_emu"
    p.write_text(STUB.format(py=sys.executable))
    p.chmod(p.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("EMU_BIN", str(p))
    return p


def flash(path, first=b"A"):
    with open(path, "wb") as f:
        f.write(first)
        f.truncate(emurun.FLASH_SIZE)
    return path


@pytest.fixture()
def imgs(tmp_path):
    return flash(tmp_path / "a.bin"), flash(tmp_path / "b.bin", b"B")


def invoke(*args):
    return runner.invoke(app, [str(a) for a in args])


def test_run_reports_boot_state_ui_ddc(fake_emu, imgs):
    r = invoke("emu", "run", imgs[0], "--ticks", "5", "--ddc", "0110", "--json")
    assert r.exit_code == 0, r.output
    doc = json.loads(r.stdout)
    validate(doc)
    d = doc["data"]
    assert d["boot"][-1] == {"phase": "app", "icount": 68349997, "pc": "0x0029dd5b"}
    assert d["state_hash"].startswith("dram aaaaaaaaaaaaaaaa")
    assert d["scenario"]["ui"] == [[0, 16]]
    assert d["ddc"][0]["reply"] == "880200"


def test_run_no_ui_skips_scenario(fake_emu, imgs):
    d = json.loads(invoke("emu", "run", imgs[0], "--no-ui", "--json").stdout)["data"]
    assert "scenario" not in d and "ddc" not in d


def test_missing_binary_exit_3_with_hint(imgs, monkeypatch, tmp_path):
    monkeypatch.setenv("EMU_BIN", str(tmp_path / "nope"))
    r = invoke("emu", "run", imgs[0])
    assert r.exit_code == 3 and "EMU_BIN" in r.stderr and "cargo build" in r.stderr


def test_never_builds_or_runs_anything_when_missing(imgs, monkeypatch, tmp_path):
    monkeypatch.setenv("EMU_BIN", str(tmp_path / "nope"))
    monkeypatch.setattr(emurun.subprocess, "run", lambda *a, **k: pytest.fail("subprocess used without a binary"))
    assert invoke("emu", "run", imgs[0]).exit_code == 3


def test_bad_image_size(fake_emu, tmp_path):
    p = tmp_path / "small.bin"
    p.write_bytes(b"x" * 10)
    r = invoke("emu", "run", p)
    assert r.exit_code == 3 and "16 MiB" in r.stderr


def test_timeout(fake_emu, imgs, monkeypatch):
    monkeypatch.setenv("FAKE_EMU_MODE", "hang")
    r = invoke("emu", "run", imgs[0], "--timeout", "0.5")
    assert r.exit_code == 3 and "timed out" in r.stderr


def test_nonzero_exit_and_garbage(fake_emu, imgs, monkeypatch):
    monkeypatch.setenv("FAKE_EMU_MODE", "fail")
    r = invoke("emu", "run", imgs[0])
    assert r.exit_code == 3 and "boom" in r.stderr
    monkeypatch.setenv("FAKE_EMU_MODE", "garbage")
    assert "not JSON" in invoke("emu", "run", imgs[0]).stderr


def test_scenario_strict_stop_is_still_a_report(fake_emu, imgs, monkeypatch):
    monkeypatch.setenv("FAKE_EMU_MODE", "strict")
    r = invoke("emu", "scenario", imgs[0], "hdmi_freesync", "--json")
    assert r.exit_code == 0 and json.loads(r.stdout)["data"]["row"] == "hdmi_freesync"


def test_compare_identical(fake_emu, imgs):
    r = invoke("emu", "compare-patch", imgs[0], imgs[0], "--ddc", "0110", "--json")
    assert r.exit_code == 0 and json.loads(r.stdout)["data"]["differs"] is False


def test_compare_differs(fake_emu, imgs):
    r = invoke("emu", "compare-patch", imgs[0], imgs[1], "--ddc", "0110", "--json")
    assert r.exit_code == 1
    doc = json.loads(r.stdout)
    validate(doc)
    diff = doc["data"]["diff"]
    assert [x[0] for x in diff["state"]] == ["icount", "dram_sha256"]
    assert diff["ddc"][0][1:] == ["replied 880200", "replied 8802ff"]
    assert diff["ui"] == [[[0, 16]], [[0, 16], [50, 18]]]
    assert diff["registers"] == [["reg one", "r3 w0", "r4 w0"]]
    assert diff["boot"][0][0] == "app"


@pytest.mark.golden
def test_golden_formats(fake_emu, imgs, golden):
    for name, args in (("run", ["emu", "run", imgs[0], "--ddc", "0110"]), ("compare-patch", ["emu", "compare-patch", imgs[0], imgs[1], "--ddc", "0110"]),
                       ("scenario", ["emu", "scenario", imgs[1], "hdmi_freesync"])):
        for fmt in ("text", "md"):
            r = invoke(*args, "--format", fmt, "--no-color")
            golden.compare(f"emu/{name}-{fmt}", f"exit={r.exit_code}\n{r.stdout}")
    golden.assert_ok()


@pytest.mark.slow
@pytest.mark.needs_emu
def test_real_boot_reaches_application_entry():
    if not DELL.exists():
        pytest.skip("Dell flash dump absent")
    try:
        binary = emurun.locate()
    except emurun.EmuError:
        pytest.skip("emu binary not built")
    obs = emurun.observe(binary, DELL, emurun.Settings(ticks=1, row=None, timeout=300))
    assert obs["boot"][-1] == {"phase": "app", "icount": 68349997, "pc": "0x0029dd5b"}
    assert os.access(binary, os.X_OK)
