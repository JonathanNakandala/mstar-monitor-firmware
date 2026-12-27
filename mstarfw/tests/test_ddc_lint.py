"""`mstarfw ddc lint`: static classification of command lines per family. Own harness: the command is attached to a private
Typer here, so these tests pass before and after the registry batch. Synthetic input only (no firmware image needed)."""

import ast
import json
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

import mstarfw
from mstarfw.commands import ddc
from mstarfw.image import ddcref
from mstarfw.report import validate

SCRIPT = """\
# synthetic lint script: one line per family of risk
F0 79
F1 79
51 82 F1 31
6e 51 83 f1 a7 00
F1 a7 00 00 10 00 55
sub F7
F1 FA
F0 fb
cc a7
03 10 32
F0 F4
F0 70
F1 70
F1 44
F0 44
F0 02
F0 a8 00 00 10 00
cc d0 01 ff
cc d1 01
cc d2 01
CC F7
"""
FAMS = ["ktc", "gp27u", "dough", "lg", "dell"]
lint_app = typer.Typer()
ddc.attach_lint(lint_app)
runner = CliRunner()


def lint(*args, input=None):
    r = runner.invoke(lint_app, [str(a) for a in args], input=input)
    return r.exit_code, r.stdout


@pytest.fixture()
def script(tmp_path):
    p = tmp_path / "script.txt"
    p.write_text(SCRIPT)
    return p


def verdicts(text: str) -> dict[int, dict]:
    cmds = {c.line: c for c in ddcref.parse_script(text)}
    return {n: {f: ddcref.evaluate(c, f) for f in FAMS} for n, c in cmds.items() if not c.error}


def by_text(line_text: str, fam: str) -> ddcref.Verdict:
    return ddcref.evaluate(ddcref.parse_script(line_text)[0], fam)


# ---- parsing ----------------------------------------------------------------------------------------------------


def test_parse_forms():
    c = ddcref.parse_script("F0 79 01 02")[0]
    assert (c.opcode, c.sub, c.args) == (0xF0, 0x79, [1, 2])
    for raw in ("51 82 f0 79", "51 82 f0 79 cc", "6e 51 82 f0 79 00"):  # with and without checksum, with the 6E prefix
        c = ddcref.parse_script(raw)[0]
        assert (c.opcode, c.sub, c.error) == (0xF0, 0x79, ""), raw
    c = ddcref.parse_script("sub 0xF7  # flash")[0]
    assert (c.opcode, c.sub) == (None, 0xF7)
    c = ddcref.parse_script("03 10 32")[0]
    assert (c.opcode, c.sub, c.args) == (3, None, [0x10, 0x32])
    assert ddcref.parse_script("# only a comment\n\n; another") == []
    assert ddcref.parse_script("51 83 f0 79")[0].error.startswith("length byte says 3")
    assert "without a sub-command" in ddcref.parse_script("F0")[0].error
    assert "hex bytes" in ddcref.parse_script("hello")[0].error and "frame needs" in ddcref.parse_script("51 02 f0")[0].error


# ---- per-family findings ----------------------------------------------------------------------------------------


def test_mstar_f0_f1_return_0_where_the_emulator_showed_it():
    """In the emulator, on KTC, GP27U and LG 28MQ780 the router returns 0 for F0 and F1; the vendor sub-commands are reached with CC."""
    for fam in ("ktc", "gp27u", "lg"):
        for text in ("F1 31", "F0 31", "F1 3a", "F0 3a", "F0 f7", "F1 fa", "F0 fb", "F1 a7 00 00 10 00 55", "F0 d0 01 ff"):
            v = by_text(text, fam)
            assert (v.severity, v.code, v.cls, v.tag) == ("info", "ddc-no-effect", "no-effect", "[C]"), (fam, text)
            assert "CC" in v.text


def test_dough_f0_f1_are_not_downgraded_without_evidence():
    """Dough was not run by F0/F1 keep the CC verdict (so the reversal fix weakens nothing there), with a note saying why."""
    for text, code, sev in (("F1 31", "ddc-f1-write", "warn"), ("F0 31", "ddc-write", "warn"), ("F0 f7", "ddc-flash-write", "fail"),
                            ("F1 fb", "ddc-reset", "fail"), ("F0 d0 01", "ddc-cc-backlight", "fail"), ("F1 3a", "ddc-read", "ok")):
        v = by_text(text, "dough")
        assert (v.severity, v.code) == (sev, code), text
        assert "not confirmed for this family" in v.text


def test_dangerous_mstar_families():
    """Flash, reset and register write are reached with CC on every MStar family."""
    for fam in ("ktc", "gp27u", "dough", "lg"):
        for text, code in (("cc f7", "ddc-flash-write"), ("cc fa", "ddc-flash-write"), ("cc fb", "ddc-reset"), ("cc a7 00 00 10 00 55", "ddc-reg-write")):
            v = by_text(text, fam)
            assert (v.severity, v.code, v.cls) == ("fail", code, "DANGEROUS"), (fam, text)
        assert by_text("cc a8", fam).code == "ddc-reg-read" and by_text("cc a8", fam).severity == "warn"
        assert by_text("cc f4", fam).code == "ddc-staging-write"
        assert by_text("sub f7", fam).code == "ddc-flash-write"  # no opcode stated: the worse case (CC) is reported


# ---- project policy: CC D0, D1, D2 and A7 are DANGEROUS on the Dell and on every MStar router family -----

POLICY_FAMS = ("dell", "ktc", "gp27u", "dough", "lg", "hp", "lg27gl850")
POLICY_CODE = {"d0": "ddc-cc-backlight", "d1": "ddc-cc-panel-enable", "d2": "ddc-cc-backlight-ramp", "a7": "ddc-reg-write"}


@pytest.mark.parametrize("fam", POLICY_FAMS)
def test_cc_d0_d1_d2_a7_fail_on_every_router_family(fam):
    """A CC D0 (D1, D2, A7) command in a request or recipe is refused (severity fail) on each family."""
    for sub, code in POLICY_CODE.items():
        for text in (f"CC {sub} 01 ff", f"51 83 cc {sub} 01 ff", f"6e 51 84 cc {sub} 01 ff", f"sub {sub}" if fam != "dell" else f"CC {sub}"):
            v = by_text(text, fam)
            assert (v.severity, v.code, v.cls) == ("fail", code, "DANGEROUS"), (fam, text)


def test_policy_rule_text_says_what_is_confirmed_and_what_is_not():
    d0 = by_text("cc d0 01", "dell")
    assert d0.tag == "[C]" and "NOT clamped" in d0.text and "no unlock" in d0.text and "project policy" in d0.text
    for fam in POLICY_FAMS:
        v = by_text("cc d1", fam)
        assert v.tag == "[I]" and "NOT read" in v.text and "conservative" in v.text, (fam, "d1")
        v = by_text("cc d2", fam)
        assert v.tag == "[I]" and "conservative" in v.text and "project policy" in v.text, (fam, "d2")
    assert by_text("cc d0", "ktc").tag == "[I]" and "by analogy" in by_text("cc d0", "ktc").text  # D0 is confirmed on the Dell only
    assert "analogy" in by_text("cc a8", "hp").text and by_text("cc a8", "hp").tag == "[I]"


# ---- CC D2 sub-commands 2 and 3: suspected unbounded write, table size unproven ----------


@pytest.mark.parametrize("fam", POLICY_FAMS)
@pytest.mark.parametrize("text", ["cc d2 02 10", "cc d2 03 ff", "51 85 cc d2 03 00 ff", "cc d2 01 00"])
def test_d2_bounds_is_fail_on_each_family_with_its_evidence(fam, text):
    """Every CC D2 is fail already; the lint does not parse the selector, so selectors 2 and 3 are covered by the same row."""
    v = by_text(text, fam)
    assert (v.severity, v.code, v.cls) == ("fail", "ddc-cc-backlight-ramp", "DANGEROUS"), (fam, text)
    assert v.tag == "[I]"  # a static reading of one family (KTC), not confirmed
    for needle in ("buffer[4]", "table size is unproven", "suspected"):
        assert needle in v.text, (fam, needle)


def test_d2_bounds_does_not_raise_or_lower_any_other_row():
    assert by_text("cc d3 01", "ktc").severity == "warn" and by_text("cc d1", "ktc").severity == "fail"
    assert by_text("cc a8", "ktc").severity == "warn" and by_text("cc a7", "ktc").severity == "fail"
    assert "does not parse the D2 selector" in ddcref.risk()["cc_policy"]["decision"] or "does not parse" in ddcref.risk()["cc_policy"]["decision"]


def test_dough_real_addresses_are_recorded_and_f0_f1_not_lowered():
    d = ddcref.risk()["cc_policy"]["families"]["dough"]
    for addr in ("0x26e318", "0x26e087", "0x3282b0", "0x26eb4f", "0x26ebae", "0x26ea59"):
        assert addr in d, addr
    assert "[S]" in d and "not emulator-verified" in d
    for fam in ("dough", "hp", "lg27gl850"):  # no emulator run: F0 and F1 stay at the CC verdict
        assert by_text("F0 a7 00", fam).severity == "fail", fam
        assert by_text("F0 d2 03", fam).severity == "fail", fam


def test_policy_does_not_touch_d3_or_other_cc_subs():
    assert by_text("cc d3 01", "ktc").severity == "warn"  # D3 stays a plain write (the policy covers D0..D2 and A7)
    assert by_text("cc a2", "dell").code == "ddc-hang-hazard" and by_text("cc a8", "dell").severity == "warn"
    assert by_text("cc 99", "dell").code == "ddc-unknown-sub"


def test_policy_samsung_is_not_a_lint_family_and_is_documented():
    pol = ddcref.risk()["cc_policy"]
    assert "samsung" in pol and "no vendor router" in pol["samsung"]
    assert "samsung" not in ddcref.FAMILIES + ddcref.POLICY_FAMILIES
    with pytest.raises(Exception):
        ddcref.parse_lint_family("samsung")


def test_policy_families_are_opt_in():
    assert ddcref.parse_lint_family("27GL850") == "lg27gl850" and ddcref.parse_lint_family("lg-27gl850") == "lg27gl850"
    assert ddcref.parse_lint_family("HP") == "hp" and ddcref.parse_lint_family("lg") == "lg"
    assert "hp" not in ddcref.FAMILIES and "lg27gl850" not in ddcref.FAMILIES  # default output unchanged
    code, out = lint("--cmd", "cc d0 01", "--family", "hp", "--family", "27gl850", "--json")
    assert code == 1 and json.loads(out)["data"]["families"] == ["hp", "lg27gl850"]


# ---- reversal fix : CC versus F0/F1 per family, pinned ----------------------------------------------

REVERSAL = {  # family -> (CC 3A class, F0 3A class, F1 3A class)
    "ktc": ("read", "no-effect", "no-effect"), "gp27u": ("read", "no-effect", "no-effect"), "lg": ("read", "no-effect", "no-effect"),
    "dough": ("read", "read", "read"),  # not emulator-verified: F0/F1 follow CC, never weaker
}


@pytest.mark.parametrize("fam", sorted(REVERSAL))
def test_cc_versus_f0_f1_classification_is_pinned_per_family(fam):
    cc, f0, f1 = REVERSAL[fam]
    assert [by_text(f"{op} 3a", fam).cls for op in ("cc", "f0", "f1")] == [cc, f0, f1]
    assert by_text("cc 3a", fam).code != "ddc-no-effect"  # the old table said CC returns 0 on MStar: it does not


def test_dell_cc_versus_f0_f1_is_unchanged():
    assert by_text("F0 79", "dell").cls == "write" and by_text("F1 79", "dell").cls == "read"
    assert by_text("cc a7", "dell").code == "ddc-reg-write"


def test_reversed_text_is_gone_from_the_data():
    k = ddcref.risk()
    assert "cc" not in k["opcodes"] and "reach the same handler" not in json.dumps(k)
    for fam, d in ddcref.families()["families"].items():
        for st in d["dispatch"]:
            assert "CC -> return 0" not in st["what"] and "NOT looked at again" not in st["what"], (fam, st["stage"])


def test_dell_f0_writes_f1_reads():
    assert by_text("F0 79", "dell").severity == "warn" and by_text("F0 79", "dell").cls == "write"
    v = by_text("F1 79", "dell")
    assert (v.severity, v.code, v.cls) == ("info", "ddc-read-inferred", "read") and v.tag == "[I]"
    assert by_text("F1 70", "dell").code == "ddc-no-effect" and by_text("F0 70", "dell").cls == "write"  # F0-only
    assert by_text("F1 44", "dell").severity == "ok" and by_text("F0 44", "dell").code == "ddc-no-effect"  # F1-only
    assert by_text("F1 30", "dell").cls == "write"  # opcode ignored: F1 writes too
    v = by_text("sub 79", "dell")  # opcode not stated: the worse of F0 and F1
    assert v.cls == "write" and "F0: write, F1: read" in v.text
    assert by_text("F1 14", "dell").cls == "unverified" and by_text("F0 b9", "dell").code == "ddc-no-effect"
    assert by_text("F0 c0", "dell").code == "ddc-no-effect" and by_text("F0 b6", "dell").code == "ddc-no-effect"
    assert by_text("F0 a7", "dell").code == "ddc-unknown-sub"  # not a Dell dispatch number: unverified, not assumed safe


def test_opcodes_other_than_f0_f1():
    assert by_text("cc a7", "dell").severity == "fail" and by_text("cc a7", "dell").code == "ddc-reg-write"
    assert by_text("cc a2", "dell").code == "ddc-hang-hazard" and by_text("cc 99", "dell").code == "ddc-unknown-sub"
    assert by_text("cc a7", "ktc").code == "ddc-reg-write" and by_text("cc a7", "ktc").severity == "fail"  # CC enters the MStar tiers
    assert by_text("01 10", "ktc").severity == "info" and by_text("03 10 32", "dell").severity == "warn"
    v = by_text("f7", "ktc")  # a bare sub number is not an opcode: say so
    assert v.code == "ddc-unknown-opcode" and "sub XX" in v.text


def test_script_rule_reflash_path():
    cmds = ddcref.parse_script("CC f4\nCC f7")
    assert [v.code for v in ddcref.script_findings(cmds, "ktc")] == ["ddc-reflash-path"]
    assert ddcref.script_findings(ddcref.parse_script("F0 f4\nF0 f7"), "ktc") == []  # F0/F1 are inert on KTC (emulator)
    assert [v.code for v in ddcref.script_findings(ddcref.parse_script("F0 f4\nF0 f7"), "dough")] == ["ddc-reflash-path"]  # not shown inert: kept
    assert ddcref.script_findings(cmds, "dell") == []
    assert ddcref.script_findings(ddcref.parse_script("F0 f7"), "ktc") == []


def test_tier_precedence_and_data_consistency():
    k = ddcref.risk()
    assert set(k["severity_by_safety"]) == set(k["default_code"]) == set(k["class_word"]) == set(ddcref.SAFETY)
    for sub, sp in k["special_subs"].items():
        assert ddcref.tier1("ktc")[sub]["safety"] in ("dangerous", "writes-state", "read-only"), sub
        assert sp["code"].startswith("ddc-")
    assert {s for s, sp in k["special_subs"].items() if ddcref.tier1("ktc")[s]["safety"] == "dangerous"} == {"a7", "f7", "fa", "fb"}
    assert ddcref._lookup("ktc", 0x90)["tier"] == "tier1"  # 0x90 is in list A and list B: the router takes A


# ---- CLI --------------------------------------------------------------------------------------------------------


def test_cli_json_schema_and_exit_codes(script):
    code, text = lint(script, "--json")
    doc = json.loads(text)
    assert code == 1 and validate(doc) == [] and doc["command"] == "ddc lint" and doc["worst"] == "fail"
    assert doc["data"]["families"] == FAMS and doc["data"]["counts"]["fail"] > 0
    row = next(r for r in doc["data"]["lines"] if r["text"] == "F1 79")
    assert row["verdicts"]["dell"]["class"] == "read" and row["verdicts"]["ktc"]["code"] == "ddc-no-effect"  # F1 returns 0 on KTC
    code, text = lint("--cmd", "CC 3a", "--family", "ktc", "--json")
    assert code == 0 and validate(json.loads(text)) == [] and json.loads(text)["worst"] == "ok"
    code, _ = lint("--cmd", "CC fb", "--family", "lg", "--family", "ktc", "-q")
    assert code == 1


@pytest.mark.parametrize("fmt", ["text", "json", "md", "html"])
def test_report_formats(script, fmt):
    code, text = lint(script, "--format", fmt)
    assert code == 1 and "ddc-flash-write" in text and "DANGEROUS" in text
    if fmt == "html":
        assert "<html" in text.lower()


def test_stdin_errors_and_new_out(tmp_path, script):
    code, text = lint("-", "--family", "dell", "--json", input="F0 79\nF1 79\n")
    assert code == 1 and json.loads(text)["data"]["lines"][1]["verdicts"]["dell"]["class"] == "read"
    assert lint("--json")[0] == 3 and lint(tmp_path / "missing.txt")[0] == 3
    empty = tmp_path / "e.txt"
    empty.write_text("# nothing\n")
    assert lint(empty)[0] == 3 and lint("--cmd", "F1 3a", "--family", "acme")[0] == 3
    out = tmp_path / "r.md"
    assert lint(script, "--format", "md", "--out", out)[0] == 1 and out.exists()
    assert lint(script, "--out", out)[0] == 3  # never overwritten


def test_unparsed_line_is_a_warning():
    code, text = lint("--cmd", "bogus", "--json")
    doc = json.loads(text)
    assert code == 1 and doc["findings"][0]["code"] == "ddc-unparsed"


def test_golden_lint(script, golden):
    for fam in ("all", "dell", "ktc"):
        args = [] if fam == "all" else ["--family", fam]
        code, text = lint(script, *args, "--no-color")
        golden.compare(f"ddc-lint/synthetic-{fam}", f"exit={code}\n{text}")
    code, text = lint(script, "--format", "md")
    golden.compare("ddc-lint/synthetic-md", f"exit={code}\n{text}")
    code, text = lint(script, "--json")
    golden.compare("ddc-lint/synthetic-json", f"exit={code}\n{text}")
    golden.assert_ok()


# ---- no transport -----------------------------------------------------------------------------------------------

FORBIDDEN = {"hid", "hidapi", "usb", "usb1", "serial", "pyserial", "smbus", "smbus2", "i2c", "periphery", "pyftdi", "ddcutil", "monitorcontrol",
             "bleak", "IOKit", "socket", "subprocess", "ctypes", "fcntl"}


@pytest.mark.parametrize("rel", ["commands/ddc.py", "image/ddcref.py"])
def test_lint_modules_import_no_device_or_io_modules(rel):
    tree = ast.parse((Path(mstarfw.__file__).parent / rel).read_text(encoding="utf-8"))
    mods, calls = set(), set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            mods |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
            mods.add(n.module.split(".")[0])
        elif isinstance(n, ast.Call):
            f = n.func
            calls.add(f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else "")
    assert not mods & FORBIDDEN, mods & FORBIDDEN
    assert not calls & {"open", "Serial", "SMBus", "ioctl", "Popen", "system", "connect", "open_path"}, calls


# ---- capability strings -------------------------------------------------------------

FUSED = "(prot(monitor)type(lcd)VendorWordcmds(01 02 03)vcp(10 12)mccs_ver(2.2))"
GOOD = "(prot(monitor)type(lcd)model(X)cmds(01 02 03)vcp(10 12)mccs_ver(2.2))"


def test_caps_fused_vendor_word_is_flagged():
    (v,) = ddcref.caps_findings(FUSED)
    assert (v.severity, v.code) == ("warn", "ddc-caps-fused-tag") and "VendorWord" in v.text
    assert ddcref.caps_findings(GOOD) == []
    assert ddcref.caps_findings("(prot(monitor)cmds(01)vcp(10))") == []


def test_caps_line_in_script_and_no_danger_rule():
    cmds = ddcref.parse_script(f"{FUSED}  # string 0\n{GOOD}\nF0 79")
    assert [bool(c.caps) for c in cmds] == [True, True, False]
    code, out = lint("--cmd", FUSED, "--json")
    assert code == 1
    d = json.loads(out)
    assert any(f["code"] == "ddc-caps-fused-tag" for f in d["findings"])
    code, out = lint("--cmd", GOOD, "--json")
    assert code == 0 and not json.loads(out)["findings"]
    # the capability check says nothing about CC D0/D1/D2/A7 (an unrelated check): no caps finding mentions them
    assert all("D0" not in v.text and "A7" not in v.text and "DANGEROUS" not in v.cls for v in ddcref.caps_findings(FUSED))
