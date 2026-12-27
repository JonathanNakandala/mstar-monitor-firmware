"""`mstarfw bisect`: synthetic images, a stub `emu trace` that stops when a poisoned byte is in the application; goldens in tests/golden/bisect/.
Own harness (a private Typer app), so these pass before the command is registered."""

import json
import math
import stat
import sys
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

import patchlib
from mstarfw.commands import bisect as cmd
from mstarfw.image import bisect
from mstarfw.image.model import FirmwareImage

app = typer.Typer()
cmd.register(app)
runner = CliRunner()
OFFS = [100 + 40 * i for i in range(8)]  # eight edits of 6 bytes in the synthetic application
POISON = b"\xde\xad\xbe\xef\xde\xad"

STUB = r'''#!{py}
import sys
sys.path.insert(0, {src!r})
from mstarfw.image.model import FirmwareImage
a = sys.argv[1:]
assert a[0] == "trace" and "--executed" in a
img = FirmwareImage.parse(open(a[1], "rb").read())
if img.app.content[{off}:{off} + 6] == bytes.fromhex("{poison}"):
    sys.stderr.write("emu: emulation stopped: no memory at 0xfffffffc (Word) (pc 0x203900, icount 5)\n"); sys.exit(1)
sys.stdout.write("ended time  pc 0x00264bc1  icount 9  executed 1 addresses\n")
import json
json.dump({{"keys": [[2111488, "abcd"]]}}, open(a[a.index("--executed") + 1], "w"))
'''


def patch_for(data: bytes, bad: int | None) -> str:
    img = FirmwareImage.parse(data)
    rows = []
    for i, off in enumerate(OFFS):
        old = img.app.content[off:off + 6]
        rows.append(("app", f"offset = {off}", old.hex(), POISON.hex() if i == bad else bytes(x ^ 0xFF for x in old).hex()))
    return patchlib.toml(data, edits=rows, crc=False)


@pytest.fixture()
def files(tmp_path, monkeypatch):
    data = patchlib.image()
    img = tmp_path / "orig.bin"
    img.write_bytes(data)
    stub = tmp_path / "emu"
    src = str(Path(__file__).resolve().parents[1] / "src")
    stub.write_text(STUB.format(py=sys.executable, src=src, off=OFFS[5], poison=POISON.hex()))
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("EMU_BIN", str(stub))
    return data, img, tmp_path


def invoke(*args):
    return runner.invoke(app, [str(a) for a in args])


def write_patch(tmp, data, bad):
    p = tmp / "p.toml"
    p.write_text(patch_for(data, bad))
    return p


@pytest.mark.parametrize("n,culprit", [(1, 1), (2, 2), (5, 3), (8, 1), (8, 8), (13, 9), (100, 37)])
def test_search_bound(n, culprit):
    calls = []
    def breaks(k):
        calls.append(k)
        return k >= culprit, ""
    r = bisect.search(n, breaks, baseline=False)
    assert r.status == "found" and r.culprit == culprit and r.runs == len(calls)
    assert r.runs <= math.ceil(math.log2(n)) + 1 == r.bound


def test_search_clean_and_baseline():
    assert bisect.search(4, lambda k: (False, "")).status == "clean"
    r = bisect.search(4, lambda k: (True, "x"))
    assert r.status == "baseline-broken" and r.runs == 0
    r = bisect.search(6, lambda k: (k >= 4, ""), alone=lambda k: (False, "ok"))
    assert r.culprit == 4 and r.alone is False


def test_cli_names_the_poisoned_edit(files):
    data, img, tmp = files
    patch = write_patch(tmp, data, 5)
    r = invoke(img, "--patch", patch, "--alone", "--json")
    assert r.exit_code == 1, r.output
    doc = json.loads(r.stdout)
    d = doc["data"]
    assert d["status"] == "found" and d["culprit"]["index"] == 6 and d["culprit"]["offset"] == OFFS[5] and d["alone"] is True
    assert d["runs"] <= math.ceil(math.log2(8)) + 1 and d["runs"] <= d["run_bound"] and d["emulator_core"] == "rust"
    assert any(f["code"] == "breaking-edit" for f in doc["findings"])


def test_cli_clean_patch(files):
    data, img, tmp = files
    r = invoke(img, "--patch", write_patch(tmp, data, None), "--json")
    assert r.exit_code == 0 and json.loads(r.stdout)["data"]["status"] == "clean"


def test_cli_bad_inputs(files):
    data, img, tmp = files
    assert invoke(img).exit_code == 2
    assert invoke(img, "--patch", tmp / "missing.toml").exit_code == 3


@pytest.mark.golden
def test_golden_bisect(golden, files):
    data, img, tmp = files
    patch = write_patch(tmp, data, 5)
    rows = {"text": [], "json": ["--json"], "md": ["--format", "md"], "html": ["--format", "html"]}
    for label, extra in rows.items():
        r = invoke(img, "--patch", patch, "--alone", *extra)
        out = r.stdout.replace(str(tmp), "<tmp>")
        golden.compare(f"bisect/synthetic-{label}", f"exit={r.exit_code}\n--stdout--\n{out}\n--stderr--\n{r.stderr}")
    golden.assert_ok()
