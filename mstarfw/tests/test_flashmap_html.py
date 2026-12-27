"""`mstarfw map --format map-html`: self-contained interactive page; synthetic images only, Dell image tests need the dump."""

import json
import re

import pytest
from typer.testing import CliRunner

from imagelib import real_image_paths
from mstarfw.cli import app
from mstarfw.image import flashmap, flashplan, identify

runner = CliRunner()
pytestmark = pytest.mark.golden


def run(*args):
    return runner.invoke(app, [str(a) for a in args])


def page(*paths, extra=()):
    r = run("map", *paths, "--format", "map-html", *extra)
    assert r.exit_code == 0, r.stdout
    return r.stdout


def test_self_contained(synth_file):
    html_ = page(synth_file)
    low = html_.lower()
    assert "http" not in low and "src=" not in low and "href=" not in low and "url(" not in low and "@import" not in low
    assert "fetch(" not in low and "xmlhttprequest" not in low and html_.startswith("<!DOCTYPE html>")


def test_contains_every_partition_and_no_secret(synth_file):
    html_ = page(synth_file)
    for pid in ("0109", "0810", "0820"):
        assert f"partition {pid}" in html_
    assert "SECURE-R2-MARK" not in html_ and "SECRET-PM-CODE" not in html_
    assert "Programmer read-back order" in html_ and "Second slot" in html_


def test_two_images_show_changed_sectors(tmp_path, synth, synth_patched):
    a, b = tmp_path / "a.bin", tmp_path / "b.bin"
    a.write_bytes(synth)
    b.write_bytes(synth_patched)
    html_ = page(a, b)
    assert "Sectors that differ from a" in html_ and "partition 0810" in html_
    payload = json.loads(re.search(r'<script id="d" type="application/json">(.*?)</script>', html_, re.S).group(1))
    assert any(r[2] & flashmap.F_CHANGED for r in payload["images"][1]["rows"])
    assert not any(r[2] & flashmap.F_CHANGED for r in payload["images"][0]["rows"])


def test_svg_unchanged_and_other_formats(synth_file):
    for fmt in ("text", "md", "html", "json"):
        assert run("map", synth_file, "--format", fmt).exit_code == 0
    assert run("map", synth_file, "--format", "svg").stdout.startswith("<svg")
    assert "<canvas" not in run("map", synth_file, "--format", "html").stdout


def test_out_never_overwritten(synth_file, tmp_path):
    out = tmp_path / "m.html"
    assert run("map", synth_file, "--format", "map-html", "--out", out).exit_code == 0
    assert run("map", synth_file, "--format", "map-html", "--out", out).exit_code == 3


def test_read_order_protected_first():
    rows = [[0, 10, 0], [0, 0, 0], [0, 5, flashmap.F_REFUSE], [0, 5, flashmap.F_REFUSE], [0, 9, 0]]
    order = flashmap.read_order(rows)
    assert [(r["start"], r["sectors"], r["class"]) for r in order] == [(8192, 2, "programmer-only"), (0, 1, "usb"), (16384, 1, "usb")]


def test_golden_map_html(golden, synth_file, tmp_path, synth, synth_patched):
    golden.compare("map-html/synthetic", page(synth_file))
    a, b = tmp_path / "a.bin", tmp_path / "b.bin"
    a.write_bytes(synth)
    b.write_bytes(synth_patched)
    golden.compare("map-html/synthetic-diff", page(a, b))
    golden.assert_ok()


@pytest.mark.needs_dump
def test_dell_page_has_every_protected_range():
    p = real_image_paths().get("dell")
    if p is None or not p.exists() or p.read_bytes()[:64].startswith(identify.LFS_PREFIX):
        pytest.skip("Dell image absent")
    html_ = page(p)
    for r in flashplan.load_policy()["refuse"]:
        assert f"{int(r['start'], 16):#08x}..{int(r['end'], 16):#08x}" in html_
    from mstarfw.core import containers

    for e in flashmap.extents(containers.parse_image(identify.read_firmware(p))):
        assert e["name"] in html_
    assert "partition 0109" in html_
    assert "http" not in html_.lower()
