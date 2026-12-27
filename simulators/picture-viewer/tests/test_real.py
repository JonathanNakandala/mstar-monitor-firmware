"""Checks on real firmware files of your own. Each skips when its file is not in firmware-library/.

The names are those `mstarfw library add` gives to a file it sorts.
"""

from pathlib import Path

import pytest
from mstarfw.picture import compare, loader
from mstarfw.picture.render.page import build_html

LIBRARY = Path(__file__).resolve().parents[3] / "firmware-library"
DELL = "UP2718Q-full-1.bin"
KTC = "ktc-m27p20p_*2.0.3A_update-image_*.bin"
COOLER_MASTER = "cooler-master-gp27u_1.45_update-image_*.bin"


def load(name):
    found = sorted([*LIBRARY.glob(name), *LIBRARY.glob(f"mstar/*/*/{name}")])
    if not found:
        pytest.skip(f"no {name} in firmware-library/")
    return loader.load(found[0])


def test_ktc_and_cooler_master_differ_only_in_backlight_curves():
    a, b = load(KTC), load(COOLER_MASTER)
    differing = {r.id for r in compare.compare([a, b]).rows if r.status in ("differs", "partial-differs")}
    assert not differing - {"fald_vivid_output", "fald_normal_output"}, differing
    assert len(a.tables) == len(b.tables) == 68


def test_dell_tables_follow_the_standards():
    tables = load(DELL).tables
    assert compare.deviation(tables["pq_eotf_lut0"])["ST 2084 PQ EOTF"][0] < 1.1e-3
    assert compare.deviation(tables["gamma_2.2"])["gamma 1/2.2"][0] < 1e-4


def test_report_of_three_monitors():
    html = build_html([load(name) for name in (DELL, KTC, COOLER_MASTER)])
    assert len(html) < 2_000_000 and "gamut_panel" in html
