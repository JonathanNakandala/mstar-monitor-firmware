"""Report model, renderers, JSON schema, exit codes, and the two reference conversions (check, compare summary)."""

import json
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.report import EXIT_INPUT, Finding, Report, Table, render, validate
from mstarfw.report.render import render_text

runner = CliRunner()


def sample() -> Report:
    r = Report("demo", "Demo report", subject="x.bin", result="result: demo")
    r.add("ok", "a", "all good", "[C]")
    r.add("warn", "b", "<careful> & more", "[I]", "0x10")
    sec = r.section("Table", "some text")
    sec.tables.append(Table(["k", "v"], [["a|b", 1], ["c", None]], caption="cap"))
    sec.findings.append(Finding("info", "c", "in a section"))
    r.notes.append("a note")
    r.data = {"n": 1}
    return r


def test_exit_codes_standard_and_ladder():
    r = Report("x", "t")
    assert r.exit_code == 0 and r.worst == "ok"
    r.add("info", "i", "m")
    assert r.exit_code == 0
    r.add("warn", "w", "m")
    assert r.exit_code == 1
    r.add("fail", "f", "m")
    assert r.exit_code == 1
    r.exit_policy = "ladder"
    assert r.exit_code == 2
    with pytest.raises(ValueError):
        Finding("bogus", "c", "m")


def test_text_renderer_generic():
    t = render_text(sample())
    assert t.splitlines()[0] == "Demo report"
    assert "  [OK  ] a: all good [C]" in t and "  [WARN] b: <careful> & more (0x10) [I]" in t
    assert "a note" in t and t.rstrip().endswith("result: demo")
    assert "a|b" in t and "cap" in t
    assert "\x1b[" not in t and "\x1b[" in render_text(sample(), color=True)


def test_legacy_text_is_used_unless_generic():
    r = sample()
    r.legacy_text = "old output"
    assert render(r, "text") == "old output" and render_text(r, generic=True) != "old output"


def test_json_renderer_matches_schema():
    doc = json.loads(render(sample(), "json"))
    assert validate(doc) == [] and doc["exit_code"] == 1 and doc["data"] == {"n": 1}
    bad = dict(doc, exit_code="x", extra=1)
    del bad["title"]
    errs = validate(bad)
    assert any("title" in e for e in errs) and any("extra" in e for e in errs) and any("exit_code" in e for e in errs)


def test_markdown_renderer():
    md = render(sample(), "md")
    assert md.startswith("# Demo report") and "| k | v |" in md and "a\\|b" in md and "**WARN** `b`" in md
    assert md.rstrip().endswith("Result: **warn** (exit code 1)")


def test_html_renderer_is_self_contained_and_escaped():
    h = render(sample(), "html")
    assert h.startswith("<!DOCTYPE html>") and "&lt;careful&gt; &amp; more" in h and "<careful>" not in h
    assert not re.search(r"<script|src=|href=|https?://", h)


def test_unknown_format_is_rejected():
    with pytest.raises(ValueError):
        render(sample(), "pdf")


@pytest.fixture()
def fw(tmp_path):
    p = tmp_path / "fw.bin"
    p.write_bytes(synthetic.build_image())
    return p


def test_check_json_validates_and_keeps_exit_code(fw):
    r = runner.invoke(app, ["check", str(fw), "--json"])
    doc = json.loads(r.output)
    assert validate(doc) == [] and doc["command"] == "check" and r.exit_code == doc["exit_code"]
    assert doc["data"]["sha256"] and doc["findings"][0]["severity"] in ("ok", "info", "warn", "fail")


def test_check_default_text_is_unchanged_and_formats_work(fw):
    t = runner.invoke(app, ["check", str(fw)]).stdout
    assert t.startswith(f"{fw}: ") and t.rstrip().splitlines()[-1].startswith("result:")
    assert runner.invoke(app, ["check", str(fw), "--format", "md"]).output.startswith("# ")
    assert "<!DOCTYPE html>" in runner.invoke(app, ["check", str(fw), "--format", "html"]).output


def test_check_ladder_exit_codes(tmp_path, fw):
    bad = tmp_path / "bad.bin"
    bad.write_bytes(b"\0" * 64)
    assert runner.invoke(app, ["check", str(bad), "--json"]).exit_code == 2


def test_input_error_is_structured_exit_3(tmp_path):
    r = runner.invoke(app, ["check", str(tmp_path / "missing.bin"), "--json"])
    assert r.exit_code == EXIT_INPUT == 3 and json.loads(r.output)["error"]["exit_code"] == 3
    r = runner.invoke(app, ["compare", "summary", str(tmp_path / "missing.bin")])
    assert r.exit_code == 3 and "error:" in r.output


def test_out_never_overwrites_and_quiet(fw, tmp_path):
    out = tmp_path / "rep.md"
    r = runner.invoke(app, ["check", str(fw), "--format", "md", "--out", str(out)])
    assert r.exit_code in (0, 1) and r.output == "" and out.read_text().startswith("# ")
    assert runner.invoke(app, ["check", str(fw), "--format", "md", "--out", str(out)]).exit_code == 3
    q = runner.invoke(app, ["check", str(fw), "--quiet"])
    assert q.output == "" and q.exit_code in (0, 1)


def test_compare_summary_json_validates(fw):
    r = runner.invoke(app, ["compare", "summary", str(fw), str(fw), "--json"])
    doc = json.loads(r.output)
    assert r.exit_code == 0 and validate(doc) == [] and doc["data"]["identical_files"]
    assert doc["sections"][0]["tables"][0]["rows"]


def test_completion_is_enabled():
    r = runner.invoke(app, ["--help"])
    assert "--install-completion" in r.output and "--show-completion" in r.output


def test_library_never_configures_logging():
    src = Path(__file__).resolve().parents[1] / "src" / "mstarfw"
    offenders = [str(p.relative_to(src)) for p in src.rglob("*.py")
                 if p.name != "cli.py" and re.search(r"basicConfig|structlog\.configure|addHandler", p.read_text())]
    assert offenders == []
