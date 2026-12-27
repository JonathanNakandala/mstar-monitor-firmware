"""`mstarfw map IMAGE...`: layout agrees with `list`, identical-region numbers agree with recorded ones, SVG is stdlib and self-contained."""

import json
import xml.etree.ElementTree as ET

import pytest
from typer.testing import CliRunner

from imagelib import DELL, GP27U, KTC, real_image_paths
from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.core import containers
from mstarfw.image import flashmap, identify

runner = CliRunner()
pytestmark = pytest.mark.golden


def run(*args):
    return runner.invoke(app, [str(a) for a in args])


def have(p):
    return p is not None and p.exists() and not p.read_bytes()[:64].startswith(identify.LFS_PREFIX)


def labelled(tmp_path):
    out = {}
    for label, data in (("synthetic", synthetic.build_image()), ("synthetic-dough", synthetic.build_dough_like())):
        p = tmp_path / f"{label}.bin"
        p.write_bytes(data)
        out[label] = p
    for label in ["dell", "lg", "ktc", "gp27u"] + sorted(k for k in real_image_paths() if k.startswith("dough-"))[:2]:
        p = real_image_paths().get(label)
        if have(p):
            out[label] = p
    return out


def check_layout(path):
    img = containers.parse_image(identify.read_firmware(path))
    ext = flashmap.extents(img)
    assert ext[0]["offset"] == 0
    for x, y in zip(ext, ext[1:]):
        assert x["offset"] + x["length"] == y["offset"], (x, y)  # contiguous
    assert ext[-1]["offset"] + ext[-1]["length"] == len(img.data)
    d = containers.describe(img)  # what `list` prints
    for p in d["partitions"]:
        e = next(e for e in ext if e["part"] == p["id"])
        assert (e["offset"], e["length"]) == (p["address"], p["length"])
        assert bool(e["kind"] == "opaque") == bool(p["opaque"])
        assert e["inflated"] == (p["inflated"] if p["compressed"] else None)
    app_e = next(e for e in ext if e["part"] == "application")
    assert app_e["length"] == d["app_stream"]["length"] + 6 and app_e["inflated"] == d["app_stream"]["inflated"]
    t = flashmap.totals(ext, len(img.data))
    assert t["used"] + t["free_erased"] == len(img.data)


def test_layout_matches_list_synthetic(synth_file):
    check_layout(synth_file)
    r = run("map", synth_file, "--json")
    assert r.exit_code == 0
    doc = json.loads(r.stdout)
    assert doc["data"]["images"][0]["size"] == synth_file.stat().st_size
    listed = run("list", synth_file).stdout
    for e in doc["data"]["images"][0]["extents"]:
        if e["part"] and e["part"] != "application":
            assert f"{e['part']}  {e['offset']:#09x}  {e['length']:>8}" in listed


def test_text_has_tree_and_totals(synth_file):
    out = run("map", synth_file).stdout
    assert "|--" in out and "`--" in out and "ratio" in out and "free (0xFF)" in out
    assert "SECURE-R2-MARK" not in out and "SECRET-PM-CODE" not in out


def test_opaque_partitions_offsets_only(synth_file):
    out = run("map", synth_file, "--format", "md").stdout
    row = next(l for l in out.splitlines() if l.startswith("| partition 0109"))
    assert "131,080" in row and "opaque" in row and "inflated" not in row
    for needle in ("SECURE-R2-MARK", "SECRET-PM-CODE", "a5a5a5a5"):
        assert needle not in out


def test_free_space_counts_erased_tail(tmp_path):
    data = synthetic.build_image() + b"\xff" * 1000
    p = tmp_path / "padded.bin"
    p.write_bytes(data)
    r = json.loads(run("map", p, "--json").stdout)["data"]["images"][0]
    assert r["totals"]["free_erased"] >= 1000 and r["extents"][-1]["kind"] in ("free", "gap")


def test_two_images_mark_identical_regions(tmp_path, synth, synth_patched):
    a, b = tmp_path / "a.bin", tmp_path / "b.bin"
    a.write_bytes(synth)
    b.write_bytes(synth_patched)
    doc = json.loads(run("map", a, b, "--json", "--min-run", "128").stdout)["data"]
    ident = {r["part"]: r for r in doc["identical"]}
    assert ident["0810"]["relation"] == "different" and ident["0820"]["relation"] == "identical" and ident["0109"]["relation"].startswith("opaque")
    runs = json.loads(run("compare", "runs", a, b, "--json", "--min-run", "128").stdout)["data"]
    assert doc["application_runs"][0]["shared_bytes"] == runs["shared_bytes"]
    text = run("map", a, b, "--min-run", "128").stdout
    assert "[identical]" in text and "[different]" in text and "[opaque (not compared)]" in text
    assert "shared runs" in text
    assert "shared runs" not in run("map", a, b, "--no-runs").stdout


def test_svg_is_stdlib_xml_and_self_contained(tmp_path, synth, synth_patched):
    a, b = tmp_path / "a.bin", tmp_path / "b.bin"
    a.write_bytes(synth)
    b.write_bytes(synth_patched)
    out = tmp_path / "m.svg"
    assert run("map", a, b, "--format", "svg", "--out", out, "--no-runs").exit_code == 0
    root = ET.parse(out).getroot()
    assert root.tag.endswith("svg")
    text = out.read_text().lower()
    assert text.count("http") == 1 and "xmlns" in text  # only the SVG namespace URI
    for bad in ("<script", "<image", "href=", "url(", "@import"):
        assert bad not in text
    assert run("map", a, "--format", "svg", "--out", out).exit_code == 3  # never overwritten
    assert "<svg" in run("map", a, "--format", "svg").stdout


def test_golden_map_text(golden, tmp_path):
    for label, path in labelled(tmp_path).items():
        if not label.startswith("synthetic") and not golden.ships(f"map/{label}"):
            continue
        r = run("map", path)
        golden.compare(f"map/{label}", f"exit={r.exit_code}\n{r.stdout}")
    golden.assert_ok()


@pytest.mark.needs_dump
@pytest.mark.parametrize("label", ["dell", "lg", "ktc", "gp27u"])
def test_real_layout_matches_list(label):
    p = real_image_paths().get(label)
    if not have(p):
        pytest.skip(f"{label}: image absent")
    check_layout(p)


@pytest.mark.needs_dump
def test_ktc_gp27u_shared_share_is_as_recorded():
    if not (have(KTC) and have(GP27U)):
        pytest.skip("images absent")
    doc = json.loads(run("map", KTC, GP27U, "--json", "--label", "ktc", "--label", "gp27u").stdout)["data"]
    r = doc["application_runs"][0]
    assert f"{r['shared_fraction_of_a']:.1%}" == "59.5%" and f"{r['shared_fraction_of_b']:.1%}" == "58.0%"
    assert r["largest"]["length"] == 556673
    ident = {x["part"]: x["relation"] for x in doc["identical"]}
    assert ident["0112"] == "identical" and ident["application"] == "different"


@pytest.mark.needs_dump
def test_dell_dough_application_overlap_is_as_recorded():
    dough = next((v for k, v in real_image_paths().items() if k.startswith("dough-spectrum_es07d03_scaler_fw_108") and have(v)), None)
    if not (have(DELL) and dough):
        pytest.skip("images absent")
    r = json.loads(run("map", DELL, dough, "--json", "--label", "dell", "--label", "dough108").stdout)["data"]["application_runs"][0]
    assert (f"{r['shared_fraction_of_a']:.1%}", f"{r['shared_fraction_of_b']:.1%}") == ("37.7%", "39.1%")
