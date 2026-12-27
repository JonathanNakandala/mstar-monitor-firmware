"""Other zone grids in the local dimming model: statistics, stages, spread, profiles, and Rust against Python."""

import importlib.util

import pytest

np = pytest.importorskip("numpy")

from fald_sim import core, core_ref, optics, patterns, profiles  # noqa: E402
from fald_sim.algorithm import Dimmer, Params, block_stats, spatial_rings  # noqa: E402
from fald_sim.export_fald_grids import OUT, export  # noqa: E402
from fald_sim.export_fald_vectors import fw as synthetic_firmware  # noqa: E402
from fald_sim.layout import DELL, Layout  # noqa: E402
from fald_sim.metrics import Frame, still_metrics  # noqa: E402

GRIDS = [Layout(1, 1), Layout(8, 1), DELL, Layout(32, 18), Layout(64, 36), Layout(7, 5)]
ids = [str(g) for g in GRIDS]


@pytest.fixture(autouse=True)
def restore_cores():
    yield
    core.reselect()


@pytest.mark.parametrize("layout", GRIDS, ids=ids)
def test_statistics_equal_a_plain_loop_also_when_uneven(layout):
    code = np.random.default_rng(1).integers(0, 256, (2160, 3840), np.uint8)
    avg, peak = block_stats(code, layout)
    xs, ys = layout.x_edges, layout.y_edges
    assert avg.shape == peak.shape == layout.shape and xs[-1] == 3840 and ys[-1] == 2160
    for zy in (0, layout.rows // 2, layout.rows - 1):
        for zx in (0, layout.cols // 2, layout.cols - 1):
            zone = code[ys[zy] : ys[zy + 1], xs[zx] : xs[zx + 1]]
            assert avg[zy, zx] == int(zone.sum(dtype=np.int64)) // zone.size and peak[zy, zx] == zone.max()


@pytest.mark.parametrize("layout", GRIDS, ids=ids)
def test_uniform_zones_give_uniform_light(layout):
    light = optics.spread(np.ones(layout.shape, np.float32), optics.Optics(), 96, 54)
    assert light.shape == (54, 96) and np.allclose(light, 1, atol=1e-5)


@pytest.mark.parametrize("layout", GRIDS, ids=ids)
def test_the_stages_work_on_every_grid(layout):
    lit = np.zeros(layout.shape, np.int64)
    lit[layout.rows // 2, layout.cols // 2] = 200 << 8
    ringed = spatial_rings(lit, (2, 2, 2, 2, 2))
    assert ringed.shape == layout.shape and ringed.max() == 200 << 8
    dimmer = Dimmer(core.identity_firmware(), Params(budget=1 << 40), layout=layout)
    full = type("S", (), {"avg": np.full(layout.shape, 255), "max": np.full(layout.shape, 255)})
    assert np.all(dimmer.steady(full)[0] == 1600) and dimmer.frame(full)[0].shape == layout.shape


@pytest.mark.parametrize("bad", ["0x4", "129x1", "1x73", "32", "ax3"])
def test_bad_grids_are_refused(bad):
    with pytest.raises(ValueError):
        Layout.parse(bad)


def test_the_dell_profile_is_the_old_defaults():
    p = profiles.load()
    assert (p.layout, p.params, p.optics) == (DELL, Params(), optics.Optics())
    assert profiles.load(mode="vivid").params == Params(blend=8, output_curve=1)
    assert optics.PITCH == DELL.pitch
    assert np.array_equal(optics.weights(768, 24, 160, 90.0), optics.edge_weights(768, DELL.x_edges, 90.0))


def test_the_ktc_profile_and_its_sources():
    p = profiles.load("ktc_gp27u")
    assert p.layout == Layout(32, 18) and p.layout.zones == 576
    assert (p.params.up, p.params.down, p.params.spatial, p.params.budget) == (64, 246, "rings", 285120)
    assert not p.uses_dell_curves
    assert {s for _, s, _ in p.sources} <= {"firmware", "computed", "assumed"}
    assert any("light spread" in w for w in p.assumed()) and any("power" in w for w in p.assumed())


def test_another_grid_keeps_the_share_and_marks_everything_assumed():
    p = profiles.load(layout=Layout(64, 36))
    assert p.params.budget == 190080 * 6 and all(s != "firmware" for _, s, _ in p.sources)
    assert profiles.load(layout=DELL) == profiles.load()
    assert profiles.with_power_limit(p, 1).params.budget == 2304 * 1600
    for bad in (("nope",), ("dell-up2718q", "cinema")):
        with pytest.raises(ValueError):
            profiles.load(*bad)


def test_the_golden_file_for_rust_is_current():
    assert "\n".join(export().lines) + "\n" == OUT.read_text()


def native_grids():
    if importlib.util.find_spec("mstar_native") is None or not core.has_grids():
        pytest.skip("mstar_native with zone grids is not built (see mstar-py/README.md)")


@pytest.mark.parametrize("layout", GRIDS, ids=ids)
def test_rust_and_python_agree_on_every_grid(layout):
    native_grids()
    firmware = synthetic_firmware()
    tuned = Params(blend=5, input_curve=1, output_curve=3, weights=(10, 20, 30, 40, 255), spatial="rings", up=200,
                   down=240, per_zone=True, max_speed=6, strength=200, min_clamp=3, budget=300 * layout.zones)
    for params in (profiles.load(layout=layout).params, profiles.load("ktc-gp27u", layout=layout).params, tuned):
        for scene in ("still_starfield", "still_midgrey_spot", "vid_blink"):
            core.reselect({"FALD_CORE": "rust"})
            got = core.run_scene(scene, params, firmware, layout)
            want = core_ref.run_scene(scene, params, firmware, layout)
            assert got[:2] == want[:2] and np.array_equal(got[2], want[2]) and np.array_equal(got[3], want[3])


def test_rust_dimmer_takes_a_grid():
    native_grids()
    core.reselect({"FALD_CORE": "rust"})
    rng = np.random.default_rng(3)
    layout = Layout(7, 5)
    rust, ref = core.make_dimmer(Params(), None, layout), Dimmer(core.identity_firmware(), Params(), layout=layout)
    for _ in range(30):
        stats = type("S", (), {"avg": rng.integers(0, 100, layout.shape), "max": rng.integers(100, 256, layout.shape)})
        assert np.array_equal(rust.frame(stats)[0], ref.frame(stats)[0])


def test_one_zone_shows_one_level_everywhere():
    """One zone follows the whole screen: a small dot averages to nothing, the brightest pixel lights everything."""
    layout = Layout(1, 1)
    frame = Frame(patterns.STILLS["dot100"](), layout)
    for mode, lit in (("normal", False), ("vivid", True)):
        params = profiles.load(mode=mode, layout=layout).params
        duty = Dimmer(core.identity_firmware(), params, layout=layout).steady(frame)[0]
        light = optics.backlight(duty, optics.Optics())
        assert np.ptp(light) < 1e-5 and bool(duty[0, 0]) == lit
    assert still_metrics(frame, duty, optics.Optics())["halo_radius_px"] > 500
