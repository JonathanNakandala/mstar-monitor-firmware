"""`mstarfw compare report A B` (html / md): sections, agreement with the other compare commands, self-containment, goldens."""

import json
import re

import pytest
from typer.testing import CliRunner

from imagelib import DELL, GP27U, KTC, LG
from mstarfw.cli import app
from mstarfw.image import identify, regions

runner = CliRunner()
pytestmark = pytest.mark.golden


def run(*args):
    r = runner.invoke(app, [str(a) for a in args])
    return r


def have(p):
    return p is not None and p.exists() and not p.read_bytes()[:64].startswith(identify.LFS_PREFIX)


@pytest.fixture()
def pair(tmp_path, synth, synth_patched):
    a, b = tmp_path / "a.bin", tmp_path / "b.bin"
    a.write_bytes(synth)
    b.write_bytes(synth_patched)
    return a, b


# ---- library: regions --------------------------------------------------------------------------------------------


def test_changed_regions_complement_the_runs():
    runs = [{"a_offset": 10, "b_offset": 0, "length": 20}, {"a_offset": 50, "b_offset": 40, "length": 10}]
    assert regions.changed_regions(runs, 100) == [{"offset": 0, "length": 10}, {"offset": 30, "length": 20}, {"offset": 60, "length": 40}]
    assert regions.changed_regions([], 7) == [{"offset": 0, "length": 7}]
    assert regions.changed_regions([{"a_offset": 0, "b_offset": 0, "length": 7}], 7) == []


def test_function_overlap_classifies_by_coverage():
    runs = [{"a_offset": 0, "b_offset": 0, "length": 100}, {"a_offset": 150, "b_offset": 0, "length": 30}]
    fns = [{"offset": 10, "size": 50, "name": "f1", "subsystem": "s"}, {"offset": 90, "size": 30, "name": "f2", "subsystem": "s"},
           {"offset": 100, "size": 40, "name": "f3", "subsystem": ""}, {"offset": 190, "size": 50, "name": "off", "subsystem": ""}]
    ov = regions.function_overlap(fns, runs, 200)
    assert {r["name"]: r["status"] for r in ov["rows"]} == {"f1": "shared", "f2": "partial", "f3": "changed"}
    assert ov["skipped"] == 1 and ov["counts"] == {"shared": 1, "partial": 1, "changed": 1}
    assert regions.coverage(runs, 90, 100) == 10 + 30


# ---- the command on the synthetic images ---------------------------------------------------------------------------


def test_report_sections_and_agreement_with_compare_commands(pair):
    a, b = pair
    r = run("compare", "report", a, b, "--json", "--min-run", "128")
    assert r.exit_code == 0, r.stdout + r.stderr
    doc = json.loads(r.stdout)
    from mstarfw.report import validate

    validate(doc)
    titles = [s["title"] for s in doc["sections"]]
    assert titles[:2] == ["Images", "Partitions"] and "Picture-mode tables" in titles and any("shared runs" in t for t in titles)
    # numbers are the very ones the other commands print
    summ = json.loads(run("compare", "summary", a, b, "--json").stdout)
    held = summ["data"].pop("left_out")
    assert doc["data"]["summary"] == summ["data"] and doc["data"]["left_out"] == held
    assert doc["sections"][0] == summ["sections"][0]
    parts = json.loads(run("compare", "partitions", a, b, "--json").stdout)["data"]
    assert doc["data"]["partitions"]["relations"] == {p["id"]: p["relation"] for p in parts["partitions"]}
    runs = json.loads(run("compare", "runs", a, b, "--json", "--min-run", "128").stdout)["data"]
    reg = doc["data"]["regions"]
    assert (reg["run_count"], reg["shared_bytes"]) == (runs["run_count"], runs["shared_bytes"])
    assert reg["changed_bytes"] == runs["a_size"] - runs["shared_bytes"]


@pytest.mark.parametrize("fmt", ["md", "html"])
def test_report_renders_without_secrets_or_network(pair, fmt, tmp_path):
    a, b = pair
    out = tmp_path / f"r.{fmt}"
    assert run("compare", "report", a, b, "--format", fmt, "--out", out).exit_code == 0
    text = out.read_text()
    assert "Partitions" in text and "0109" in text
    assert "SECRET-PM-CODE" not in text and "SECURE-R2-MARK" not in text and "a5a5a5a5" not in text.lower()
    if fmt == "html":
        low = text.lower()
        assert low.startswith("<!doctype html>") and "</html>" in low
        for bad in ("http://", "https://", "<script", "<link", "<img", "src=", "href=", "@import", "url("):
            assert bad not in low, bad
    assert run("compare", "report", a, b, "--format", fmt, "--out", out).exit_code == 3  # never overwritten


def test_report_opaque_partitions_are_sizes_only(pair):
    a, b = pair
    md = run("compare", "report", a, b, "--format", "md").stdout
    row = next(l for l in md.splitlines() if l.startswith("| 0109 "))
    assert "opaque (not compared)" in row and "131080*" in row


def test_report_function_index_is_opt_in(pair, tmp_path):
    a, b = pair
    base = run("compare", "report", a, b, "--format", "md").stdout
    assert "Function index overlap" not in base
    idx = tmp_path / "index.tsv"
    idx.write_text("address\tsize\tname\tsubsystem\n" + "".join(f"{0x1000 + o:#010x}\t{100}\tfn_{o:x}\tsys\n" for o in range(0, 5000, 500)))
    r = run("compare", "report", a, b, "--format", "md", "--index", idx, "--index-base", "0x1000")
    assert r.exit_code == 0 and "## Function index overlap" in r.stdout
    doc = json.loads(run("compare", "report", a, b, "--json", "--index", idx, "--index-base", "0x1000").stdout)
    fi = doc["data"]["function_index"]
    assert fi["considered"] == 10 and fi["shared"] + fi["partial"] + fi["changed"] == 10


def test_report_rejects_non_images(tmp_path, synth_file):
    junk = tmp_path / "junk.bin"
    junk.write_bytes(b"hello")
    r = run("compare", "report", synth_file, junk, "--format", "md")
    assert r.exit_code == 3


def test_report_golden_synthetic(golden, pair):
    a, b = pair
    r = run("compare", "report", a, b, "--format", "md", "--min-run", "128")
    golden.compare("compare-report/synthetic-md", f"exit={r.exit_code}\n{r.stdout}")
    golden.assert_ok()


# ---- real images ---------------------------------------------------------------------------------------------------

REAL = {"dell-lg": (DELL, LG), "ktc-gp27u": (KTC, GP27U)}


@pytest.mark.needs_dump
@pytest.mark.parametrize("name", sorted(REAL))
def test_report_real_pairs(name, tmp_path):
    a, b = REAL[name]
    if not (have(a) and have(b)):
        pytest.skip(f"{name}: image absent")
    md = run("compare", "report", a, b, "--format", "md")
    html_out = tmp_path / "r.html"
    h = run("compare", "report", a, b, "--format", "html", "--out", html_out)
    assert md.exit_code == 0 and h.exit_code == 0
    low = html_out.read_text().lower()
    assert "http://" not in low and "https://" not in low and "<script" not in low
    # the images table is the one `compare summary` prints
    summ = json.loads(run("compare", "summary", a, b, "--json").stdout)
    for img in summ["data"]["images"]:
        assert f"| {img['label']} | {img['size']} | {img['app']['inflated']} | {img['app']['sha256'][:12]} |" in md.stdout
    runs = json.loads(run("compare", "runs", a, b, "--json").stdout)["data"]
    assert f"{runs['run_count']} shared runs, {runs['shared_bytes']:,} B = {runs['shared_fraction_of_a']:.1%} of A" in md.stdout
    if name == "dell-lg":
        assert (runs["run_count"], runs["shared_bytes"]) == (198, 983192)
    else:
        assert re.search(r"59\.5% of A and 58\.0% of B", md.stdout)
