"""The maths behind the pictures of docs/chip/colour-matrices.md, and the generator on made-up tables."""

import importlib.util
import json
import xml.dom.minidom
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("scipy")

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gen_matrix_charts", ROOT / "scripts/gen_matrix_charts.py")
charts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(charts)


def test_greys_pass_a_matrix_whose_rows_add_to_one():
    matrix = charts.conversion("sRGB", "P3")
    assert matrix.sum(axis=1) == pytest.approx([1, 1, 1], abs=1e-3)
    for level in (0.02, 0.5, 1.0):
        assert charts.through(matrix, [level] * 3) == pytest.approx([level] * 3, abs=1e-3)


def test_the_worked_example_gives_the_numbers_of_the_basics_page():
    steps = charts.worked_example()
    assert steps["light"] == pytest.approx([0.797, 0.190, 0.017], abs=5e-4)
    assert steps["mixed"] == pytest.approx([0.689, 0.210, 0.043], abs=1e-3)  # the page mixes rounded amounts
    assert steps["signal"] == pytest.approx([0.844, 0.492, 0.239], abs=1e-3)
    page = (ROOT / "docs/chip/colour-basics.md").read_text()
    assert "| Matrix, sRGB to P3 | 0.689 | 0.210 | 0.043 |" in page


def test_the_matrix_stage_cuts_off_below_nothing_and_above_full():
    assert charts.through([[2, 0, 0], [-1, 0, 0], [0, 0, 1]], [0.8, 0, 0.5]) == pytest.approx([1, 0, 0.5])


def test_the_reference_matrices():
    model = charts.StockPath.load()
    m = charts.reference_matrices(model)
    white = charts.uv(model.panel_primaries() @ m["plain"] @ np.ones(3))
    assert white == pytest.approx(charts.xy_uv(charts.D65), abs=1e-6)  # unequal rows set the white
    assert m["plain"].sum(axis=1).max() == pytest.approx(1)
    # the gain is the largest row sum, rounded to the monitor's steps of 1/1024
    assert m["reference"].sum(axis=1).max() == pytest.approx(1.35, abs=3 / 1024)
    assert m["zoned"].sum(axis=1).max() == pytest.approx(1.8, abs=3 / 1024)
    assert np.all(np.diag(m["reference"]) > np.diag(m["plain"]))


def test_a_panel_matrix_reaches_its_targets():
    record = [0.68, 0.32, 0.265, 0.69, 0.15, 0.06, *charts.D65]
    assert charts.onto_panel(record) == pytest.approx(charts.conversion("sRGB", "P3"))


def write_tables(folder: Path, tables: dict) -> Path:
    (folder / "tables").mkdir(parents=True)
    for name, values in tables.items():
        (folder / "tables" / f"{name}.json").write_text(json.dumps({"values": values}))
    return folder


def test_the_generator_on_made_up_tables(tmp_path, capsys):
    record = [0.66, 0.32, 0.27, 0.68, 0.15, 0.06, 0.31, 0.33]
    first = write_tables(tmp_path / "a", {"preset_matrix_standard": [1, 0, 0, 0, 1, 0, 0, 0, 1],
                                          "preset_matrix_game": [0.9, 0.05, 0.05, 0, 1, 0, 0, 0, 1],
                                          "gamut_panel": record})
    second = write_tables(tmp_path / "b", {"gamut_panel": record})
    third = write_tables(tmp_path / "c", {})
    out = tmp_path / "out"
    assert charts.main([str(first), str(second), str(third), "--label", "A", "B", "C", "--out", str(out)]) == 0
    names = {p.stem for p in out.glob("*.svg")}
    assert names == {"matrix-moves", "matrix-reference", "matrix-reference-colours", "matrix-presets", "matrix-panels"}
    for path in out.glob("*.svg"):
        xml.dom.minidom.parse(str(path))
    assert "A and B" in (out / "matrix-panels.svg").read_text()  # equal records are drawn once
    presets = (out / "matrix-presets.svg").read_text()
    assert "Game preset" in presets and "changes nothing: Standard." in presets
    assert "C: preset matrices not found; panel record not found" in capsys.readouterr().out


def test_without_sources_no_firmware_picture_is_drawn(tmp_path):
    assert charts.main(["--out", str(tmp_path)]) == 0
    assert sorted(p.stem for p in tmp_path.glob("*.svg")) == ["matrix-moves", "matrix-reference", "matrix-reference-colours"]
