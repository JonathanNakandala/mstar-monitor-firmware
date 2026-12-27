"""The alternative dimming algorithms and their test material. Offline."""

import pytest

np = pytest.importorskip("numpy")

from fald_sim import algorithm as A  # noqa: E402
from fald_sim import algorithms as G  # noqa: E402
from fald_sim import firmware, patterns, scenarios, score  # noqa: E402

pytestmark = pytest.mark.skipif(not firmware.IMAGE.exists(), reason="firmware image not present")


@pytest.fixture(scope="module")
def fw():
    return firmware.load()


def dot(x=patterns.CX, size=40):
    return scenarios.Stats(patterns.box(x, patterns.CY, size, size))


def test_finer_statistics_agree_with_the_zone_statistics():
    code = np.random.default_rng(0).integers(0, 256, (A.SCREEN_H, A.SCREEN_W)).astype(np.uint8)
    stats = scenarios.Stats(code)
    avg, peak = A.block_stats(code)
    assert np.array_equal(stats.avg, avg) and np.array_equal(stats.max, peak)
    assert np.array_equal(G.nth_max(stats.sub_max, 0), peak)


def test_stock_matches_the_dimmer(fw):
    stats = dot(size=200)
    a, b = G.StockNormal(fw), A.Dimmer(fw)
    assert np.array_equal(a.step(stats), b.frame(stats)[0])


@pytest.mark.parametrize("name", sorted(G.REGISTRY))
def test_every_algorithm_gives_legal_output(fw, name):
    algo = G.REGISTRY[name](fw)
    for stats in (dot(), scenarios.Stats(patterns.blank(255)), scenarios.Stats(patterns.blank())):
        duty = algo.step(stats)
        assert duty.shape == (16, 24)
        assert duty.min() >= 0 and duty.max() <= 1600
        assert duty.sum() <= algo.p.budget


@pytest.mark.parametrize("name", ["adaptive-fade", "motion-fade"])
def test_new_temporal_filters_keep_the_scene_cut_bypass(fw, name):
    algo = G.REGISTRY[name](fw)
    full = np.full((16, 24), 0xFF00)
    assert np.array_equal(algo.temporal(full), full)


@pytest.mark.parametrize("name", ["adaptive-fade", "motion-fade", "fade-192-230"])
def test_temporal_filters_settle_on_their_input(fw, name):
    algo = G.REGISTRY[name](fw)
    z = np.zeros((16, 24), np.int64)
    z[3, 4] = 0x4000
    for _ in range(300):
        out = algo.temporal(z)
    assert np.array_equal(out, z)


def test_soft_max_changes_less_than_stock_as_an_object_crosses_a_boundary(fw):
    def swing(cls):
        algo = cls(fw)
        light = [algo.steady(dot(12 * 160 + dx, 120))[8, 10:15].sum() for dx in range(0, 161, 16)]
        return (max(light) - min(light)) / max(light)

    assert swing(G.SoftMaxFade) < swing(G.StockNormal)


def test_dither_carries_the_dropped_bits(fw):
    algo = G.DitherDuty(fw)
    z = np.full((16, 24), 0x0300)
    plain = G.Fade(fw).output(z)[0, 0]
    total = sum(int(algo.output(z)[0, 0]) for _ in range(64))
    assert total == pytest.approx(64 * plain, abs=16)


def test_limit_keeps_the_brightest_zone(fw):
    z = np.full((16, 24), 0xFF00 // 2)
    z[0, 0] = 0xFF00
    stock, keep = G.Fade(fw).output(z), G.KeepPeaks(fw).output(z)
    assert keep[0, 0] > stock[0, 0]
    assert keep.sum() <= 190080


def test_blink_scene_is_scored(fw):
    scene = scenarios.blink()
    scores = score.scene_scores("blink", *score.play(G.StockNormal, fw, scene, score.MODEL))
    assert 0 < scores["blink_swing"] < 1
