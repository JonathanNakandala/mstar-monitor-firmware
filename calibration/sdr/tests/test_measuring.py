"""The fit, the checks around the readings, and the two ways to show patches. No screen and no meter."""

import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from liveloop.cie import delta_e_2000
from sdr import checks, fit, meter, score, workflow
from sdr.monitor import Monitor, Refused
from sdr.sim import SimMeter, SimMonitor
from sdr.targets import Target, srgb_eotf, srgb_oetf


def test_ciede2000_reference_pairs():
    # Sharma, Wu and Dalal, test data pairs 1, 7 and 17.
    a = [[50, 2.6772, -79.7751], [50, 0, 0], [50, 2.5, 0]]
    b = [[50, 0, -82.7485], [50, -1, 2], [73, 25, -18]]
    assert delta_e_2000(a, b) == pytest.approx([2.0425, 2.3669, 27.1492], abs=1e-4)


def test_srgb_curves_are_inverses():
    x = np.linspace(0, 1, 101)
    assert srgb_oetf(srgb_eotf(x)) == pytest.approx(x, abs=1e-9)


def measured_panel(sim):
    monitor = Monitor(sim, delay=0)
    sim.select(6)
    monitor.writable = True
    workflow.send_settings(monitor, fit.identity())
    patches = fit.characterisation_patches()
    return monitor, fit.fit_panel(patches, SimMeter(sim).measure(patches))


@pytest.mark.parametrize("mode", fit.MODES)
def test_fit_on_the_simulated_panel(mode):
    sim = SimMonitor()
    monitor, panel = measured_panel(sim)
    target = Target.named("display-p3")
    solution = fit.solve(panel, target, mode)
    workflow.send_settings(monitor, solution.settings)
    colours = score.verification_patches()
    result = score.report(colours, SimMeter(sim).measure(colours), target, solution.luminance, panel)
    assert result["mean_de2000"] < 1.0 and result["grey_max_de2000"] < 1.5 and result["max_de2000_inside_gamut"] < 2.0
    assert result["white_xy"] == pytest.approx([0.3127, 0.3290], abs=0.001)
    assert result["white_cdm2"] == pytest.approx(120, rel=0.01)


def test_luminance_is_lowered_rather_than_clipping_white():
    _, panel = measured_panel(SimMonitor(peak=100.0))
    solution = fit.solve(panel, Target.named("srgb", 200))
    assert solution.luminance < 100 and solution.settings.matrix.sum(axis=1).max() <= 1 + 1e-9


def test_a_dark_meter_is_refused():
    patches = fit.characterisation_patches()
    with pytest.raises(ValueError, match="no light"):
        fit.fit_panel(patches, np.zeros((len(patches), 3)))


# -- clipping, headroom, drift ------------------------------------------------------------------

def test_levels_pass_on_a_good_setup_with_noise():
    result = checks.check_levels(SimMeter(SimMonitor(peak=250.0), noise=0.002), 210)
    assert result["white_cdm2"] == pytest.approx(250, rel=0.02) and result["warnings"] == []


def test_clipped_highlights_are_refused():
    with pytest.raises(Refused, match="Contrast.*grey 2[45][0-9] to 25[135]: not distinct"):
        checks.check_levels(SimMeter(SimMonitor(upstream_gain=1.04)), 210)


def test_one_clipped_channel_is_named():
    sim = SimMonitor()
    sim.select(6)
    final = np.tile(fit.X1024, (3, 1))
    final[2] = np.minimum(final[2], 0.93)
    sim.hardware["final"] = final
    with pytest.raises(Refused, match="blue") as refusal:
        checks.check_levels(SimMeter(sim), 210)
    assert "red" not in str(refusal.value)


def test_crushed_black_warns_only():
    assert checks.check_levels(SimMeter(SimMonitor(black_clip=0.1)), 210)["warnings"]


def test_too_little_light_says_raise_brightness():
    with pytest.raises(Refused, match=r"RAISE Brightness.*now 31"):
        checks.check_levels(SimMeter(SimMonitor(peak=200.0)), 210, brightness=31)


def test_drift_is_compensated():
    sim, patches = SimMonitor(), score.verification_patches()
    steady = SimMeter(sim, noise=0, floor=0).measure(patches)
    raw = SimMeter(sim, noise=0, floor=0, drift=1e-4).measure(patches)
    fixed, info = checks.measure_with_drift(SimMeter(sim, noise=0, floor=0, drift=1e-4), patches)
    assert 0.003 < info["white_drift"] < checks.MAX_DRIFT
    assert np.abs(fixed[:, 1] - steady[:, 1]).max() < 0.1 * np.abs(raw[:, 1] - steady[:, 1]).max()


@pytest.mark.parametrize(("link", "patch", "verdict"), [(10, 10, "10-bit"), (8, 10, "8-bit"), (10, 8, "8-bit")])
def test_step_test_tells_the_depth(link, patch, verdict):
    reader = SimMeter(SimMonitor(link_bits=link), noise=0.0008, bits=patch, drift=2e-6)
    assert meter.step_test(reader)["verdict"] == verdict


def test_step_test_does_not_guess_in_noise():
    assert meter.step_test(SimMeter(SimMonitor(), noise=0.03))["verdict"] == "inconclusive"


# -- showing patches ----------------------------------------------------------------------------

def test_dispread_files(tmp_path):
    def fake(command):
        base = Path(command[-1])
        assert command[0] == "/argyll/dispread" and {"-w", "-k", "/c.ccss"} <= set(command)
        rows = [line.split() for line in base.with_suffix(".ti1").read_text()
                .split("BEGIN_DATA\n")[1].split("END_DATA")[0].splitlines()]
        out = ["CTI3", 'NORMALIZED_TO_Y_100 "NO"', "BEGIN_DATA_FORMAT", "SAMPLE_ID RGB_R RGB_G RGB_B XYZ_X XYZ_Y XYZ_Z",
               "END_DATA_FORMAT", "BEGIN_DATA"]
        out += [" ".join([*r[:4], r[1], r[2], r[3]]) for r in rows]
        base.with_suffix(".ti3").write_text("\n".join([*out, "END_DATA", ""]))
        return subprocess.CompletedProcess(command, 0)

    patches = np.array([[0, 0, 0], [1, 0.5, 0.25]])
    reader = meter.ArgyllMeter(Path("/argyll"), Path("/c.ccss"), workdir=tmp_path, run=fake)
    assert reader.measure(patches) == pytest.approx(patches * 100, abs=1e-4)
    failing = meter.ArgyllMeter(Path("/argyll"), None, workdir=tmp_path, run=lambda c: subprocess.CompletedProcess(c, 1))
    with pytest.raises(meter.MeterError):
        failing.measure(patches)


def test_argylls_screen_is_picked_by_name_not_number():
    listing = "    1 = 'Built-in Display, at 0, 0'\n    2 = 'DELL UP2718Q, at 1280, 0'\n"
    assert meter.monitor_number(Path("x"), lambda *a, **k: SimpleNamespace(stdout="", stderr=listing)) == 2
    with pytest.raises(meter.MeterError):
        meter.monitor_number(Path("x"), lambda *a, **k: SimpleNamespace(stdout="", stderr=listing.splitlines()[0]))


class FakePatches:
    def __init__(self, lut="0.00000", rect="100x100"):
        self.sent, self.lut, self.rect, self.closed = [], lut, rect, False

    def send(self, command):
        self.sent.append(command)
        return f"ok headroom=1.000 potential=1.000 rect={self.rect} lut={self.lut}"

    def close(self):
        self.closed = True

    terminate = close


def metal(patches, monkeypatch):
    monkeypatch.setattr(meter.subprocess, "Popen", lambda *_: FakePatches())
    reader = SimpleNamespace(read=lambda: (1.0, 2.0, 3.0, 2.0, 0.3, 0.3), close=lambda: None)
    return meter.MetalMeter(None, patch_factory=lambda: patches, reader_factory=lambda: reader, sleep=lambda _: None)


def test_ten_bit_patches(monkeypatch):
    patches = FakePatches()
    reader = metal(patches, monkeypatch)
    assert reader.measure([(513 / 1023, 0, 1)]).tolist() == [[1.0, 2.0, 3.0]]
    assert patches.sent[0] == "show 0.50146628 0.00000000 1.00000000 10"
    reader.close()
    assert patches.closed


@pytest.mark.parametrize("bad", [{"lut": "0.05000"}, {"lut": "-1.00000"}, {"rect": "0x0"}])
def test_ten_bit_patches_stop_on_a_bad_patch(bad, monkeypatch):
    with pytest.raises(meter.MeterError):
        metal(FakePatches(**bad), monkeypatch).measure([(1, 1, 1)])
