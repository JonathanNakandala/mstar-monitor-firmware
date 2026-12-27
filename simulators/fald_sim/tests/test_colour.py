"""Backlight for coloured patches (`fald_sim.colour`). Needs your own firmware file for most tests."""

import numpy as np
import pytest
from fald_sim import colour, firmware

needs_image = pytest.mark.skipif(not firmware.IMAGE.exists(), reason="firmware image not present")


def test_statistics_of_one_pixel():
    assert colour.stat_code((100, 0, 0), "max") == 100
    assert colour.stat_code((100, 100, 100), "max") == 100
    assert colour.stat_code((100, 100, 100), "mean") == 100
    assert colour.stat_code((0, 100, 0), "mean") == 33
    assert colour.stat_code((0, 0, 100), "luma709") == 7
    assert colour.stat_code((255, 255, 255), "luma709") in (254, 255)


@needs_image
def test_max_statistic_gives_a_primary_the_backlight_of_a_grey():
    for code in (40, 145, 255):
        assert colour.patch_ratio(code, "max") == pytest.approx(1.0)


@needs_image
def test_mean_and_luma_statistics_dim_a_primary():
    for stat in ("mean", "luma709", "luma2020"):
        assert colour.patch_ratio(145, stat) < 0.4


@needs_image
def test_backlight_rises_with_the_statistic_and_follows_window_size():
    levels = [colour.centre_backlight(v) for v in (32, 96, 160, 255)]
    assert levels == sorted(levels) and levels[0] < levels[-1]
    series = colour.window_series()
    assert series[1] < series[4] < series[10] == pytest.approx(1.0)
    assert series[100] < series[10]
    err = np.sqrt(np.mean([np.log(series[w] / v) ** 2 for w, v in colour.measured_windows().items()]))
    assert err < 0.2  # 0.156 when written; the large windows come out high
