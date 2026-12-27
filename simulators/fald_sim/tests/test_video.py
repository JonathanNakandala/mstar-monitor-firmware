"""Tests of the harder scenes, the full-picture metrics and the idea candidates. They check
internal consistency only; nothing here is compared with the monitor."""

import numpy as np
import pytest
from fald_sim import calibrate, firmware, patterns, video
from fald_sim.ideas import IDEAS
from fald_sim.optics import Optics

pytestmark = pytest.mark.skipif(not firmware.IMAGE.exists(), reason="firmware image not present")


@pytest.fixture(scope="module")
def fw():
    return firmware.load()


def test_every_idea_gives_valid_duties(fw):
    frame = video.VFrame(patterns.box(patterns.CX, patterns.CY, 200, 200, 255, 20))
    for name, cls in IDEAS.items():
        duty = cls(fw).step(frame)
        assert duty.shape == (16, 24), name
        assert duty.min() >= 0 and duty.max() <= 1600, name
        assert duty.sum() <= fw.power_budget, name


def test_statistics_agree_between_grids():
    frame = video.VFrame(patterns.subtitle())
    assert frame.sub_max.shape == (48, 48)
    assert (frame.max == frame.sub_max.reshape(16, 3, 24, 2).max(axis=(1, 3))).all()


def test_coverage_boost_never_below_stock_fade(fw):
    frame = video.VFrame(patterns.subtitle())
    base, boost = (IDEAS[n](fw).target(frame) for n in ("fade-192-240", "coverage-boost"))
    assert (boost >= base).all() and boost.sum() > base.sum()


def test_cut_detect_passes_an_equal_mean_cut_at_once(fw):
    left, right = patterns.blank(), patterns.blank()
    left[300:1800, 200:1600] = 200
    right[300:1800, 2240:3640] = 200
    a, b = video.VFrame(left), video.VFrame(right)
    stock, cut = IDEAS["fade-192-240"](fw), IDEAS["cut-detect"](fw)
    for algo in (stock, cut):
        for _ in range(200):
            algo.temporal(algo.target(a))
    want = cut.target(b)
    assert np.abs(cut.temporal(want) - want).max() <= 256
    assert np.abs(stock.temporal(want) - want).max() > 256


def test_static_scene_has_no_lag_or_flicker(fw):
    frame = video.VFrame(patterns.box(patterns.CX, patterns.CY, 400, 400, 200, 20))
    got = video.play(IDEAS["stock-normal"], fw, [frame] * 5, Optics())
    assert got["flicker"] < 0.5 and got["lag"] < 1.0


def test_fitted_optics_matches_the_window_series_better(fw):
    maps = calibrate.duties(fw)
    errors = [calibrate.error(calibrate.predict(maps, o), calibrate.MEASURED_C75)
              for o in (Optics(), calibrate.FITTED)]
    assert errors[1] < 0.1 < errors[0]
