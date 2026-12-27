"""The FALD core through PyO3: `mstar_native.fald` and the `fald_sim.core` switch (`FALD_CORE`).

Three-way agreement on all 27 scenes: Rust direct (the fald-core test `scene_duty` and `scenes`, same golden files),
the bridge (here, against `vectors/scene_duty.tsv` and `vectors/scenes.tsv`) and the pure-Python reference
(`fald_sim.core_ref` / `algorithm.Dimmer`, from which the golden file was made)."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest
from fald_sim import core, core_ref
from fald_sim.algorithm import Dimmer, Params
from fald_sim.export_fald_vectors import fw as synthetic_firmware
from fald_sim.export_fald_vectors import table_b

HAVE_NATIVE = importlib.util.find_spec("mstar_native") is not None
needs_native = pytest.mark.skipif(not HAVE_NATIVE, reason="mstar_native not built (see mstar-py/README.md)")
VECTORS = Path(__file__).resolve().parents[3] / "emulator-rs/crates/fald-core/vectors"
FAST = ["still_dot20", "still_starfield", "scn_step", "scn_cut", "scn_blink", "vid_blink"]
TUNED = Params(blend=5, input_curve=1, output_curve=tuple(int(v) for v in table_b()), weights=(10, 20, 30, 40, 255),
               spatial="rings", up=200, down=240, per_zone=True, max_speed=6, strength=200, min_clamp=3,
               global_strength=230, level16=40000, budget=100000, flat=False)
CONFIGS = {"default": Params(), "tuned": TUNED}


def tsv(name: str) -> dict[tuple[str, str], list[int]]:
    out = {}
    for line in (VECTORS / name).read_text().splitlines():
        case, field, *rest = line.split("\t")
        if rest and rest[0].replace(" ", "").lstrip("-").isdigit():
            out[case, field] = [int(t) for t in rest[0].split()]
    return out


@pytest.fixture(autouse=True)
def restore_cores():
    yield
    core.reselect()


@pytest.fixture(scope="module")
def native():
    return pytest.importorskip("mstar_native.fald", reason="mstar_native not built (see mstar-py/README.md)")


def test_scene_list_is_the_27_of_the_python_reference(native):
    assert len(native.scene_names()) == 27
    assert native.scene_names() == core_ref.scene_names()


def test_pixel_checksums_equal_the_scene_vectors(native):
    v = tsv("scenes.tsv")
    for name in native.scene_names():
        kind, _, key = name.partition("_")
        if kind == "still":
            assert native.scene_checksums(name, [0]) == [tuple(v[name, "sum"])], name
            continue
        idx = v[name, "idx"]
        sums = v[name, "sums"]
        want = [(sums[2 * k], sums[2 * k + 1]) for k in range(len(idx))]
        assert native.scene_checksums(name, idx) == want, name
        assert native.scene_info(name)[0] == v[name, "len"][0], name


@pytest.mark.parametrize("tag", list(CONFIGS))
def test_bridge_duty_sums_equal_the_golden_file_on_all_scenes(native, tag):
    v = tsv("scene_duty.tsv")
    firmware = synthetic_firmware()
    for name in native.scene_names():
        lead, n, duty, status = core.run_scene(name, CONFIGS[tag], firmware)
        assert lead + n == v[f"{name}@{tag}", "fed"][0], name
        d, s = duty.ravel(), status
        got = [int(d.sum()), int((d * np.arange(1, d.size + 1)).sum()), int(s.sum()), int((s * np.arange(1, s.size + 1)).sum())]
        assert got == v[f"{name}@{tag}", "sums"], name


@pytest.mark.parametrize("name", FAST)
def test_bridge_equals_python_reference_array_for_array(native, name):
    firmware = synthetic_firmware()
    for params in CONFIGS.values():
        got = core.run_scene(name, params, firmware)
        want = core_ref.run_scene(name, params, firmware)
        assert got[:2] == want[:2]
        assert np.array_equal(got[2], want[2]) and np.array_equal(got[3], want[3])


def test_bridge_equals_python_reference_on_all_27_scenes(native):
    firmware = synthetic_firmware()
    for name in native.scene_names():
        got, want = core.run_scene(name, TUNED, firmware), core_ref.run_scene(name, TUNED, firmware)
        assert got[:2] == want[:2] and np.array_equal(got[2], want[2]) and np.array_equal(got[3], want[3]), name


@needs_native
def test_step_matches_python_dimmer_on_random_zone_maps():
    rng = np.random.default_rng(5)
    firmware = synthetic_firmware()
    for params in (*CONFIGS.values(), Params(spatial="none", blend=8, up=30, down=250, low_th=5, high_th=80)):
        core.reselect({"FALD_CORE": "rust"})
        rust = core.make_dimmer(params, firmware)
        ref = Dimmer(firmware, params)
        for k in range(60):
            peak = rng.integers(0, 256, (16, 24))
            avg = np.minimum(peak, rng.integers(0, 256, (16, 24))) * (k % 7 > 1)
            stats = type("S", (), {"avg": avg, "max": peak})
            a, b = rust.frame(stats), ref.frame(stats)
            assert np.array_equal(a[0], b[0]) and a[1] == b[1]
            assert np.array_equal(rust.steady(stats)[0], ref.steady(stats)[0])


@needs_native
def test_bad_input_is_a_value_error(native):
    d = native.Dimmer()
    with pytest.raises(ValueError, match="384"):
        d.step(bytes(10), bytes(384))
    with pytest.raises(ValueError, match="unknown parameter"):
        native.Dimmer({"blendd": 1})
    with pytest.raises(ValueError, match="512 bytes"):
        native.Dimmer({"output_curve": bytes(3)})
    with pytest.raises(ValueError, match="unknown scene"):
        native.run_scene("nope")
    with pytest.raises(ValueError, match="spatial"):
        native.Dimmer({"spatial": "x"})
    duty, status = d.step(bytes(384), bytes([255]) * 384)
    assert len(duty) == 768 and status in (0, 1)


@needs_native
def test_switch_default_is_rust_and_overrides_work():
    assert core.reselect({}) == {"step": "rust", "run_scene": "rust"}
    assert core.reselect({"FALD_CORE": "python"}) == {"step": "python", "run_scene": "python"}
    assert core.reselect({"FALD_CORE_STEP": "python"}) == {"step": "python", "run_scene": "rust"}
    assert core.reselect({"FALD_CORE": "python", "FALD_CORE_RUN_SCENE": "rust"}) == {"step": "python", "run_scene": "rust"}


def test_without_the_module_auto_is_python_and_silent_and_rust_raises(monkeypatch, recwarn):
    monkeypatch.setattr(core, "_native", None)
    assert core.reselect({}) == {"step": "python", "run_scene": "python"}
    assert not recwarn.list
    with pytest.raises(ImportError, match="not importable"):
        core.reselect({"FALD_CORE": "rust"})
    with pytest.raises(ValueError, match="must be one of"):
        core.reselect({"FALD_CORE": "fast"})
    assert core.run_scene("still_dot20")[3].tolist() == core_ref.run_scene("still_dot20")[3].tolist()
