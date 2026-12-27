"""`preflight --sheet` (and --out) never replaces a file, and a refusal writes neither."""

import os

from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app

runner = CliRunner()


def _run(tmp_path, *extra):
    base = tmp_path / "base.bin"
    if not base.exists():
        base.write_bytes(synthetic.build_image().ljust(16 * 1024 * 1024, b"\xff"))  # a whole chip
    return runner.invoke(app, ["preflight", str(base), "--reference", str(base), "--target", "usb",
                               "--family", "dell-up2718q", *map(str, extra)])


def _refused(tmp_path, *extra):
    assert (tmp_path / "base.bin").exists()
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    r = _run(tmp_path, *extra)
    assert r.exit_code == 3 and ("never overwritten" in r.output or "same file" in r.output), r.output
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()} == before


def test_an_existing_sheet_or_report_is_refused_before_either_is_written(tmp_path):
    old = tmp_path / "old.md"
    old.write_bytes(b"earlier")
    _run(tmp_path)  # makes the image
    _refused(tmp_path, "--sheet", old)
    _refused(tmp_path, "--sheet", old, "--out", tmp_path / "report.txt")
    _refused(tmp_path, "--sheet", tmp_path / "sheet.md", "--out", old)
    _refused(tmp_path, "--sheet", tmp_path / "same", "--out", tmp_path / "same")


def test_a_sheet_naming_an_input_is_refused(tmp_path):
    _run(tmp_path)  # makes the image
    _refused(tmp_path, "--sheet", tmp_path / "base.bin")
    os.symlink(tmp_path / "base.bin", tmp_path / "link.md")
    _refused(tmp_path, "--sheet", tmp_path / "link.md")


def test_a_fresh_sheet_and_report_are_written(tmp_path):
    r = _run(tmp_path, "--sheet", tmp_path / "new" / "sheet.md", "--out", tmp_path / "report.txt")
    assert r.exit_code in (0, 1), r.output
    assert (tmp_path / "report.txt").stat().st_size
    assert (tmp_path / "new" / "sheet.md").exists()
