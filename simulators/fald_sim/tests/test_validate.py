"""The model-versus-measured window table builds. Offline; skips without the data."""

import pytest

np = pytest.importorskip("numpy")

from fald_sim import firmware, validate  # noqa: E402

needs_data = pytest.mark.skipif(
    not firmware.IMAGE.exists() or not (validate.DATA / validate.SERIES["Vivid"][0]).exists(),
    reason="firmware image or meter files not present")


def test_read_measured_synthetic(tmp_path):
    f = tmp_path / "m.csv"
    f.write_text("label,window_pct,phase,Y\npeak10000,10,immediate,100\npeak10000,10,settled,400\n"
                 "peak1000,10,settled,1\n")
    assert validate.read_measured(f, "peak10000") == {10: (400.0, 100.0)}
    assert validate.read_measured(tmp_path / "none.csv", "x") == {}


@needs_data
def test_one_window_row_and_files(tmp_path):
    fw = firmware.load()
    settled, immediate, rise = validate.simulate(10, validate.VIVID, fw, validate.FITTED)
    assert 800 < settled < 1300 and 0 < immediate < settled and rise > 0
    measured = validate.read_measured(validate.DATA / validate.SERIES["Vivid"][0], "peak10000")
    assert measured[10][0] == pytest.approx(1042, rel=0.01)
    assert {2, 5}.isdisjoint(measured)  # no measurement of those yet
    rows = [validate.Row("Vivid", 10, measured[10][0], measured[10][1], {"fitted": settled, "default": settled},
                         {"fitted": immediate, "default": immediate}, rise)]
    t = validate.table(rows)
    validate.write_tsv(t, tmp_path / "v.tsv")
    validate.write_md(t, rows, tmp_path / "v.md")
    validate.write_svg(rows, tmp_path / "o.svg")
    assert len((tmp_path / "v.tsv").read_text().splitlines()) == 2
