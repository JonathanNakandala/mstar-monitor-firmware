import re
import xml.etree.ElementTree as ET

import pytest
from picture_viewer import cli
from mstarfw.picture import loader
from mstarfw.picture.render.page import build_html

import synth


def html(n=3):
    sets = [loader.from_document(d) for d in synth.trio()[:n]]
    return build_html(sets, "T")


def test_report_is_self_contained():
    h = html()
    assert h.startswith("<!DOCTYPE html>")
    assert not re.search(r"(src|href)=[\"']?https?:", h) and "@import" not in h and "<link" not in h
    assert "http://" not in h.replace('xmlns="http://www.w3.org/2000/svg"', "")
    assert "<script src" not in h and h.count("<script") == 1
    assert "prefers-color-scheme:dark" in h and 'data-theme="dark"' in h


def test_every_svg_is_well_formed_and_titled():
    h = html()
    svgs = re.findall(r"<svg .*?</svg>", h, re.S)
    assert len(svgs) >= 8
    for s in svgs:
        root = ET.fromstring(s)
        assert root.attrib["role"] == "img" and root.attrib["aria-label"]


def test_report_content_for_differences():
    h = html()
    assert "Firmware A" in h and "Firmware C" in h
    assert "data-fw='a'" in h and "data-fws=" in h                  # firmware selector hooks
    assert "color-mix(in srgb,var(--neutral)" in h                   # colour-coded matrix differences
    assert 'class="dp' in h or 'class="dn' in h                      # overdrive heat cells
    assert "CIE 1931 xy chromaticity diagram" in h and "DCI-P3 (D65)" in h
    assert "ycc_set_00 has 2 variants" in h
    assert "not located" in h or "Not found" in h


def test_escaping():
    d = synth.make_set("a", "<b>&Evil</b>")
    h = build_html([loader.from_document(d)], "x<y")
    assert "<b>&Evil" not in h and "&lt;b&gt;&amp;Evil" in h


def test_limits():
    d = synth.trio()
    with pytest.raises(ValueError):
        build_html([loader.from_document(d[0]), loader.from_document(d[0])])  # duplicate ids
    many = []
    for i in range(9):
        many.append(loader.from_document(synth.make_set(f"f{i}", f"F{i}")))
    with pytest.raises(ValueError):
        build_html(many)


def test_single_firmware_report_builds():
    assert "Firmware A" in html(1)


def write_sets(tmp_path):
    import json
    paths = []
    for d in synth.trio():
        p = tmp_path / f"{d['firmware']['id']}.json"
        p.write_text(json.dumps(d))
        paths.append(str(p))
    return paths


def test_cli_validate_build_export(tmp_path, capsys):
    paths = write_sets(tmp_path)
    assert cli.main(["validate", "-f", *paths]) == 0
    out = tmp_path / "r.html"
    assert cli.main(["build", "-f", *paths, "--label", "X", "Y", "Z", "--out", str(out)]) == 0
    assert "X" in out.read_text() and out.stat().st_size > 10_000
    assert cli.main(["export", "-f", paths[0], "--format", "cube", "--out", str(tmp_path / "e"), "--only", "gamma_2.2"]) == 0
    assert (tmp_path / "e" / "a.gamma_2.2.cube").is_file()
    assert "wrote" in capsys.readouterr().out
    before = out.read_bytes()
    assert cli.main(["build", "-f", *paths, "--out", str(out)]) == 2  # a report is never overwritten
    assert out.read_bytes() == before and "not overwritten" in capsys.readouterr().err


def test_cli_reports_errors(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text('{"kind": "picture-viewer.picture_set", "firmware": {}, "tables": [], "not_found": {}}')
    assert cli.main(["validate", "-f", str(bad)]) == 1
    assert cli.main(["build", "-f", str(bad), "--out", str(tmp_path / "o.html")]) == 2
    assert "error:" in capsys.readouterr().err
    assert cli.main(["build", "-f", str(tmp_path / "missing.json"), "--out", str(tmp_path / "o.html")]) in (2,)


def test_cli_duplicate_firmware_ids_are_made_unique(tmp_path):
    paths = write_sets(tmp_path)
    out = tmp_path / "r.html"
    assert cli.main(["build", "-f", paths[0], paths[0], "--out", str(out)]) == 0
