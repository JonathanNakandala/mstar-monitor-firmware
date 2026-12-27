"""`mstarfw picture export`: the command equals the picture-viewer pipeline on the committed sample and the Dell."""

import hashlib
import json
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from imagelib import DELL, REPO
from mstarfw.cli import app
from mstarfw.picture import loader, schema
from mstarfw.picture import run as prun
from mstarfw.picture.export import export
from mstarfw.picture.render.page import build_html
from test_golden import subjects

runner = CliRunner()
VIEWER = REPO / "simulators" / "picture-viewer"


def portable_bytes(p: Path) -> bytes:
    """The file's bytes; in a picture_set.json the ideal reference curves are first cut to 10 significant digits.

    Those curves come from the C library's pow and log10, whose last bit differs between macOS and glibc (and with it the
    length of the printed number). Everything read from the firmware stays exact.
    """
    data = p.read_bytes()
    if not p.name.endswith(".picture_set.json"):
        return data
    doc = json.loads(data)
    for table in doc["tables"]:
        ref = table.get("reference")
        if ref:
            ref["values"] = [float(f"{v:.10g}") for v in ref["values"]]
            if ref["max_abs_deviation"] is not None:
                ref["max_abs_deviation"] = float(f"{ref['max_abs_deviation']:.10g}")
    return json.dumps(doc, indent=1, sort_keys=True).encode()


def listing(d: Path) -> str:
    rows = ((p.name, portable_bytes(p)) for p in sorted(d.iterdir()))
    return "\n".join(f"{name} {len(data)} {hashlib.sha256(data).hexdigest()[:16]}" for name, data in rows)


def test_sample_report_is_reproduced_by_the_library():
    sample = VIEWER / "examples/sample_report.html"
    if not sample.is_file():
        pytest.skip("picture-viewer sample absent")
    sys.path.insert(0, str(VIEWER / "tests"))
    try:
        import synth
    finally:
        sys.path.pop(0)
    docs = synth.trio()
    docs[1]["tables"][7] = docs[0]["tables"][7]
    html = build_html([loader.from_document(d) for d in docs], "Picture-data comparison (synthetic sample)")
    assert html == sample.read_text(encoding="utf-8")


def test_synthetic_all_formats_json_is_valid(synth_file, tmp_path):
    out = tmp_path / "o"
    r = runner.invoke(app, ["picture", "export", str(synth_file), "-f", "json", "-f", "html", "--out-dir", str(out), "--json"])
    assert r.exit_code == 0, r.stdout + r.stderr
    doc = json.loads(next(out.glob("*.picture_set.json")).read_text())
    assert schema.validate(doc) == []
    assert next(out.glob("*.report.html")).read_text().startswith("<!DOCTYPE html>")


def test_never_overwrites_and_rejects_unknown_format(synth_file, tmp_path):
    out = tmp_path / "o"
    args = ["picture", "export", str(synth_file), "-f", "json", "--out-dir", str(out)]
    assert runner.invoke(app, args).exit_code == 0
    again = runner.invoke(app, args)
    assert again.exit_code == 3 and "never overwritten" in again.stderr
    assert runner.invoke(app, ["picture", "export", str(synth_file), "-f", "pdf", "--out-dir", str(tmp_path / "p")]).exit_code == 3


def test_missing_image_is_a_structured_error(tmp_path):
    r = runner.invoke(app, ["picture", "export", str(tmp_path / "nope.bin"), "-f", "json", "--out-dir", str(tmp_path / "o")])
    assert r.exit_code == 3 and "error:" in r.stderr


def test_golden_file_lists(golden, tmp_path):
    def build(label, p):
        out = tmp_path / f"out-{label}"
        r = runner.invoke(app, ["picture", "export", str(p), "-f", "json", "-f", "cube", "-f", "clf", "-f", "icc", "-f", "html", "--out-dir", str(out)])
        golden.compare(f"picture-export/{label}", f"exit={r.exit_code}\n{listing(out) if out.exists() else r.stderr}")

    for label, p in subjects(tmp_path).items():
        build(label, p)
    golden.assert_ok()


@pytest.mark.needs_dump
def test_dell_equals_the_picture_viewer_pipeline(tmp_path):
    if not DELL.is_file():
        pytest.skip("Dell dump absent")
    out = tmp_path / "o"
    r = runner.invoke(app, ["picture", "export", str(DELL), "-f", "json", "-f", "cube", "-f", "clf", "-f", "icc", "-f", "html", "--out-dir", str(out)])
    assert r.exit_code == 0, r.stdout
    ps = loader.load(DELL)
    ref = tmp_path / "ref"
    for fmt in ("json", "cube", "clf", "icc"):
        export(ps, fmt, ref)
    (ref / f"{ps.firmware.id}.report.html").write_text(build_html([ps], f"Picture data: {ps.firmware.label}"), encoding="utf-8")
    assert listing(out) == listing(ref)
    assert len(list(out.glob("*.icc"))) >= 1 and len(list(out.glob("*.cube"))) > 10


def test_reliable_mode_drops_ambiguous(tmp_path):
    if not DELL.is_file():
        pytest.skip("Dell dump absent")
    allps, rel = prun.load_set(DELL), prun.load_set(DELL, "reliable")
    assert set(rel.tables) <= set(allps.tables)
    assert all(t.source.confidence != "ambiguous" for t in rel.tables.values())
