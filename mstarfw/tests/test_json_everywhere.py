"""Every registered command speaks the Report model (--json/--format/--out/--quiet/--no-color, exit-code ladder).

The registry is iterated, so a command added later is covered automatically. Two allowlists name what is not covered yet;
they must only shrink (a stale entry fails the test so it gets removed):

* NOT_CONVERTED: commands that do not accept the report options yet.
* NO_SAMPLE: converted commands with no entry in `jsoncases.build` (their own test files cover their JSON).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

import jsoncases
from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.report import schema

runner = CliRunner()

# `flash-plan` lives in commands/check.py, owned by the lint work; it prints a plan with its own --json shape.
NOT_CONVERTED = {"flash-plan"}
# Converted by their authors (they build a Report and call `emit`); add a sample to jsoncases.py to bring them in.
NO_SAMPLE = {"code function", "code refs", "code starts", "code summary", "edid dump", "edid list", "edid read", "rebase", "build init", "build run","bisect", "slot plan", "slot verify", "impact", "regs who-touches", "ddc lint", "publish-check", "trust-map", "bitmappack check", "bitmappack export", "bitmappack import", "compare report", "ddc compare", "ddc list", "doctor",
             "emu compare-patch", "emu run", "emu scenario", "fald info", "fault-sweep", "attest check", "attest diff", "attest make", "attest show", "patch anchor", "font add", "font from-bdf", "font from-psf", "font render",
             "ghidra prepare", "library add", "library find", "library list", "library lookup", "library monitors", "library organise", "library scan", "library show", "library verify", "names transfer", "osd preview-langpack", "osd render", "pack", "patch apply", "patch check",
             "patch list", "patch revert", "picture export", "pm diff", "pm extract", "pm info", "pm repack", "strings coverage", "strings cost", "strings import"}


def leaves() -> dict[str, object]:
    out: dict[str, object] = {}

    def walk(c, path=()):
        if hasattr(c, "commands"):
            for n, s in sorted(c.commands.items()):
                walk(s, path + (n,))
        else:
            out[" ".join(path)] = c

    walk(typer.main.get_command(app))
    return out


def opts(cmd) -> set[str]:
    return {o for p in cmd.params for o in getattr(p, "opts", [])}


def test_every_registered_command_accepts_the_report_options():
    missing = {}
    for name, cmd in leaves().items():
        o = opts(cmd)
        need = {"--json", "--quiet", "--no-color", "--format"} - o
        if need and name not in NOT_CONVERTED:
            missing[name] = sorted(need)
    assert not missing, f"commands without the report options (convert them, or list them in NOT_CONVERTED): {missing}"


def test_not_converted_allowlist_only_shrinks():
    ls = leaves()
    stale = [n for n in NOT_CONVERTED if n not in ls or {"--json", "--quiet", "--no-color", "--format"} <= opts(ls[n])]
    assert not stale, f"converted already, remove from NOT_CONVERTED: {stale}"


@pytest.fixture(scope="module")
def cases(tmp_path_factory):
    return jsoncases.build(tmp_path_factory.mktemp("jsoncases"))


def test_every_command_has_a_sample_or_is_allowlisted(cases):
    sampled = {k.split("#")[0] for k in cases}
    uncovered = sorted(set(leaves()) - sampled - NO_SAMPLE - NOT_CONVERTED)
    assert not uncovered, f"no sample invocation in tests/jsoncases.py for: {uncovered}"
    stale = sorted(n for n in NO_SAMPLE if n in sampled or n not in leaves())
    assert not stale, f"remove from NO_SAMPLE (sampled or gone): {stale}"


def check_doc(r, name: str) -> dict:
    assert r.exit_code in (0, 1, 3), (name, r.exit_code, r.output, r.exception)
    doc = json.loads(r.stdout)
    if r.exit_code == 3:
        assert set(doc) == {"error"} and doc["error"]["exit_code"] == 3 and doc["error"]["message"], doc
        return doc
    assert schema.validate(doc) == [], (name, schema.validate(doc))
    assert doc["exit_code"] == r.exit_code or r.exit_code == 1, (name, doc["exit_code"], r.exit_code)
    ds = schema.command_data_schema(doc["command"])
    if ds is not None:
        assert schema.validate_against(doc["data"], ds) == [], (name, schema.validate_against(doc["data"], ds))
    return doc


def test_json_of_every_sampled_command_validates(cases):
    ran = set()
    for key, argv in cases.items():
        r = runner.invoke(app, [*argv, "--json"])
        doc = check_doc(r, key)
        if "error" not in doc:
            ran.add(doc["command"])
    # the samples must mostly succeed: a command whose sample only ever errors is not being tested
    sampled = {k.split("#")[0] for k in cases}
    boards = (Path(__file__).resolve().parents[2] / "emulator-rs/data/boards").is_dir()
    broken = sorted(n for n in sampled if n not in ran and (boards or not n.startswith("board ")))
    assert len(broken) <= 6, f"samples ending in an input error (fix the sample): {broken}"


def test_format_md_and_html_and_json_flag_agree(cases):
    for key in ("identify", "list", "verify", "edid", "font info", "tables list", "compare partitions"):
        argv = cases[key]
        j1 = json.loads(runner.invoke(app, [*argv, "--json"]).stdout)
        j2 = json.loads(runner.invoke(app, [*argv, "--format", "json"]).stdout)
        assert j1 == j2
        md = runner.invoke(app, [*argv, "--format", "md"])
        assert md.stdout.startswith("# ") and md.exit_code in (0, 1)
        h = runner.invoke(app, [*argv, "--format", "html"])
        assert h.stdout.startswith("<!DOCTYPE html>") and "<script" not in h.stdout


def test_quiet_prints_nothing_and_keeps_the_exit_code(cases):
    for key in ("identify", "list", "verify", "resources", "compare summary"):
        r = runner.invoke(app, [*cases[key], "--quiet"])
        assert r.stdout == "" and r.exit_code in (0, 1)


def test_out_writes_a_new_file_and_never_overwrites(cases, tmp_path):
    target = tmp_path / "ident.json"
    r = runner.invoke(app, [*cases["identify"], "--json", "--out", str(target)])
    assert r.exit_code == 0 and r.stdout == ""
    assert schema.validate(json.loads(target.read_text())) == []
    again = runner.invoke(app, [*cases["identify"], "--json", "--out", str(target)])
    assert again.exit_code == 3 and "never overwritten" in json.loads(again.stdout)["error"]["message"]


def test_missing_path_is_a_structured_error_not_a_traceback(tmp_path):
    ghost = str(tmp_path / "nope.bin")
    for argv in (["identify", ghost], ["list", ghost], ["verify", ghost], ["resources", ghost], ["edid", ghost], ["tables", "list", ghost],
                 ["font", "info", ghost], ["bitmaps", "list", ghost]):
        r = runner.invoke(app, argv)
        assert r.exit_code == 3 and not isinstance(r.exception, FileNotFoundError), (argv, r.exit_code, r.exception)
        assert r.stderr.startswith("error:") or "error:" in r.stderr
        j = runner.invoke(app, [*argv, "--json"])
        assert j.exit_code == 3 and json.loads(j.stdout)["error"]["exit_code"] == 3


def test_usage_errors_exit_2(synth_file):
    assert runner.invoke(app, ["identify"]).exit_code == 2
    assert runner.invoke(app, ["identify", str(synth_file), "--format", "yaml"]).exit_code == 2
    assert runner.invoke(app, ["compare", "partitions", str(synth_file)]).exit_code == 2


def test_nonzero_exit_of_a_wrapped_command_becomes_a_finding(tmp_path):
    p = tmp_path / "f.bin"
    p.write_bytes(synthetic.make_font(2))
    r = runner.invoke(app, ["font", "coverage", str(p), "--text", "中文", "--strict", "--json"])
    assert r.exit_code == 1
    doc = json.loads(r.stdout)
    assert schema.validate(doc) == [] and doc["worst"] == "fail" and doc["findings"][0]["code"] == "nonzero-exit"


def test_text_output_is_the_commands_own_text(cases):
    plain = runner.invoke(app, cases["list"])
    assert plain.stdout.startswith(str(Path(cases["list"][1]))) and "application:" in plain.stdout
    assert "schema" not in plain.stdout
