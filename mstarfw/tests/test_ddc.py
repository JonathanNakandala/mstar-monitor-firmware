"""`mstarfw ddc list|compare`: safety classes, the 7-number overlap, family detection, and the
guarantee that mstarfw has no transport code (no HID/USB/serial/I2C imports, no device-open calls in the ddc modules)."""

import ast
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

import mstarfw
from imagelib import DELL, GP27U, KTC, LG
from mstarfw.cli import app
from mstarfw.core.errors import MstarfwError
from mstarfw.image import ddcref
from mstarfw.image.model import FirmwareImage
from mstarfw.report import validate

runner = CliRunner()
PKG = Path(mstarfw.__file__).parent
FORBIDDEN = {"hid", "hidapi", "usb", "usb1", "usb.core", "pyusb", "libusb1", "serial", "pyserial", "smbus", "smbus2", "i2c", "periphery",
             "pyftdi", "ddcutil", "monitorcontrol", "bleak", "IOKit", "ioreg"}


def run(*args):
    r = runner.invoke(app, [str(a) for a in args])
    return r.exit_code, r.stdout


# ---- no transport -----------------------------------------------------------------------------------------------


def _imports(path: Path) -> set[str]:
    out = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            out.add(node.module)
    return out


def test_package_imports_no_device_modules():
    bad = {}
    for p in PKG.rglob("*.py"):
        hit = {m for m in _imports(p) if m.split(".")[0] in FORBIDDEN or m in FORBIDDEN}
        if hit:
            bad[str(p.relative_to(PKG))] = sorted(hit)
    assert not bad, f"transport-like imports found: {bad}"


@pytest.mark.parametrize("rel", ["commands/ddc.py", "image/ddcref.py"])
def test_ddc_modules_have_no_device_open_calls(rel):
    tree = ast.parse((PKG / rel).read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            names.add(f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else "")
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert "/dev/" not in node.value and "i2c-" not in node.value.lower(), node.value
    assert not names & {"open", "open_path", "Serial", "SMBus", "device", "ioctl", "fdopen", "popen", "system", "Popen", "run", "connect"}, names


# ---- shipped data ---------------------------------------------------------------------------------------


def test_counts_and_overlap():
    n = {f: len(ddcref.tier1(f)) for f in ddcref.FAMILIES}
    assert n == {"ktc": 39, "gp27u": 39, "dough": 39, "lg": 35, "dell": 39}
    assert ddcref.overlap("dell", "ktc") == ["30", "31", "34", "35", "36", "37", "90"]
    assert ddcref.overlap("dell", "ktc") == ddcref.overlap("ktc", "dell") == ddcref.overlap("dell", "gp27u")
    assert {"d0", "d1", "d2", "d3"}.isdisjoint(ddcref.tier1("dell"))  # Dell 0xD0..0xD3 are not DDC sub-commands
    assert max(int(s, 16) for s in ddcref.tier1("dell")) <= 0xB5
    assert ddcref.tier1("ktc").keys() == ddcref.tier1("gp27u").keys() == ddcref.tier1("dough").keys()


def test_safety_classes():
    k = ddcref.tier1("ktc")
    for s in ("a7", "f7", "fa", "fb"):
        assert k[s]["safety"] == "dangerous", s
    for s in ("36", "3a", "f1", "f3", "fe", "a8", "3f", "ff"):
        assert k[s]["safety"] == "read-only", s
    for s in ("30", "31", "34", "35", "37", "38", "3b", "d0", "d3", "f2", "f4", "f6", "90"):
        assert k[s]["safety"] == "writes-state", s
    assert "arbitrary register READ" in k["a8"]["safety_detail"]
    d = ddcref.tier1("dell")
    assert {s for s, r in d.items() if r["safety"] == "read-only"} == {"44", "50", "71", "75"}
    assert d["30"]["opcode_gate"].startswith("none") and d["70"]["opcode_gate"].startswith("F0 only")
    assert d["02"]["safety"] == "writes-state" and d["14"]["safety"] == "unclassified"
    t2 = {r["sub"]: r["safety"] for r in ddcref.rows("ktc") if r["tier"] == "tier2"}
    assert len(t2) == 19 and t2["9a"] == "read-only" and t2["42"] == "writes-state"
    lg3 = {r["sub"]: r["safety"] for r in ddcref.rows("lg") if r["tier"] == "tier3"}
    assert len(lg3) == 12 and lg3["aa"] == "read-only" and lg3["a2"] == "writes-state"
    assert all(r["tag"] for r in ddcref.rows()) and all(r["safety"] in ddcref.SAFETY for r in ddcref.rows())


def test_mstar_gate_note_says_cc_enters_the_tiers_and_f0_f1_return_0():
    f = ddcref.families()["f0_f1"]
    assert "F0 and F1 return 0" in f["mstar"] and "F0 writes and F1 reads" in f["note"]
    assert ddcref.gate_note("lg") == f["mstar"] and ddcref.gate_note("dell") == f["dell"]


# ---- CLI ---------------------------------------------------------------------------------------------------------


def test_parse_family_and_errors(tmp_path):
    assert ddcref.parse_family("Cooler-Master") == "gp27u" and ddcref.parse_family("LG") == "lg"
    with pytest.raises(MstarfwError):
        ddcref.parse_family("acme")
    code, text = run("ddc", "list", tmp_path / "nope.bin")
    assert code == 3
    code, _ = run("ddc", "list", "ktc", "--safety", "bogus")
    assert code == 2


def test_cli_json_and_filters():
    code, text = run("ddc", "list", "ktc", "--safety", "dangerous", "--json")
    doc = json.loads(text)
    assert code == 0 and validate(doc) == [] and [r["sub"] for r in doc["data"]["rows"]] == ["a7", "f7", "fa", "fb"]
    code, text = run("ddc", "compare", "dell", "ktc", "--json")
    doc = json.loads(text)
    assert code == 0 and [e["sub"] for e in doc["data"]["shared"]] == ["30", "31", "34", "35", "36", "37", "90"]
    assert all("DIFFERENT" in e["relation"] for e in doc["data"]["shared"])
    code, text = run("ddc", "compare", "ktc", "gp27u")
    assert code == 0 and "39 shared" in text


def test_golden_ddc(golden):
    for fam in ddcref.FAMILIES:
        code, text = run("ddc", "list", fam, "--no-color")
        golden.compare(f"ddc/list-{fam}", f"exit={code}\n{text}")
    for a, b in (("dell", "ktc"), ("ktc", "gp27u"), ("ktc", "lg")):
        code, text = run("ddc", "compare", a, b, "--no-color")
        golden.compare(f"ddc/compare-{a}-{b}", f"exit={code}\n{text}")
    golden.assert_ok()


@pytest.mark.needs_dump
@pytest.mark.parametrize("path,family", [(DELL, "dell"), (KTC, "ktc"), (GP27U, "gp27u"), (LG, "lg")])
def test_family_detected_from_real_images(path, family):
    if path is None or not Path(path).exists():
        pytest.skip(f"{path}: image absent")
    assert ddcref.detect_family(FirmwareImage.read(path))[0] == family
    code, text = run("ddc", "list", path, "--tier", "tier1" if family != "dell" else "dispatch")
    assert code == 0 and "sub-command(s)" in text


def test_an_unknown_file_is_pointed_to_the_codes_it_lists_itself(tmp_path):
    from mstarfw import synthetic

    p = tmp_path / "x.bin"
    p.write_bytes(synthetic.build_image())
    r = CliRunner().invoke(app, ["ddc", "list", str(p)])
    assert r.exit_code == 3 and "mstarfw matrix FILE --only vcp" in r.stderr
    assert CliRunner().invoke(app, ["matrix", str(p), "--only", "vcp"]).exit_code == 0
