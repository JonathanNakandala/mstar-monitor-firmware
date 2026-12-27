"""p3.py and `measure.py p3`: no display, no meter."""

import csv

import measure
import p3
import pytest
from pq import quantise


def xy(xyz):
    return xyz[0] / sum(xyz), xyz[1] / sum(xyz)


def test_matrix_matches_the_published_p3_d65_to_bt2020_values():
    want = ((0.753833, 0.198597, 0.047570), (0.045744, 0.941777, 0.012479),
            (-0.001210, 0.017602, 0.983609))
    columns = [p3.p3_to_bt2020(e) for e in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
    for i in range(3):
        assert [c[i] for c in columns] == pytest.approx(want[i], abs=2e-6)


def test_bt2020_luminance_row():
    assert p3.BT2020_TO_XYZ[1] == pytest.approx((0.2627, 0.6780, 0.0593), abs=5e-5)


def test_white_stays_white_and_pq_codes_are_known():
    for nits, code10 in ((100, 520), (1000, 769)):
        assert p3.signal((1, 1, 1), nits) == pytest.approx((code10 / 1023,) * 3)


@pytest.mark.parametrize("rgb, want", [((1, 0, 0), (0.680, 0.320)), ((0, 1, 0), (0.265, 0.690)),
                                       ((0, 0, 1), (0.150, 0.060)), ((1, 1, 1), (0.3127, 0.3290))])
def test_the_signal_decodes_to_the_p3_chromaticity(rgb, want):
    assert xy(p3.decode(p3.signal(rgb, 200))) == pytest.approx(want, abs=0.0015)  # red: the clipped blue


def test_mixed_colour_luminance_survives_quantisation():
    linear = tuple(p3.srgb_eotf(v / 255) for v in (188, 134, 103))
    got = p3.decode(p3.signal(linear, 100))[1]
    assert got == pytest.approx(100 * p3.mul(p3.P3_TO_XYZ, linear)[1], rel=0.01)


def test_patch_channels_reproduce_the_signal():
    for p in p3.series():
        for c in p["channels"]:
            assert quantise(p["code"] * c) == pytest.approx(p["code"] * c, abs=1e-9)
    red = p3.patch("r", (1, 0, 0), 100)
    assert [red["code"] * c for c in red["channels"]] == pytest.approx(p3.signal((1, 0, 0), 100))
    assert red["code"] * red["channels"][2] == 0  # the negative blue is clipped


def test_series_is_short_enough(capsys):
    steps = p3.series()
    assert len(steps) == len({p["label"] for p in steps})
    assert measure.main(["p3", "--settle", "6"]) is None
    assert f"{len(steps)} patches" in capsys.readouterr().out
    assert 2 * len(steps) * (2 + 6 + measure.READ_S) < 15 * 60  # Normal and Vivid


def test_p3_needs_pq_and_one_takes_p3(capsys):
    with pytest.raises(SystemExit):
        measure.main(["p3", "--mode", "sdr"])
    measure.main(["one", "--p3", "0,1,0", "--nits", "100"])
    green = p3.signal((0, 1, 0), 100)
    assert " ".join(f"{v:.4f}" for v in green) in capsys.readouterr().out


class Meter:
    """Reads exactly what the shown signal means, at twice the level (as macOS sends it)."""

    def __init__(self, window):
        self.window = window

    def read(self):
        X, Y, Z = p3.decode(self.window.rgb, 2.01)
        total = X + Y + Z
        x, y = (X / total, Y / total) if total else (0.3333, 0.3333)
        return X, Y, Z, Y, x, y

    def close(self):
        pass


class Window:
    rgb = (0, 0, 0)

    def send(self, command):
        word, *rest = command.split()
        if word == "show":
            self.rgb = tuple(float(v) for v in rest[:3])
        return "ok headroom=5 rect=1x1"

    def close(self):
        pass


def test_a_perfect_monitor_reads_what_the_signal_means(tmp_path, monkeypatch):
    monkeypatch.setattr(measure.subprocess, "Popen", lambda *a, **k: Window.__new__(Sleeper))
    window = Window()
    path = measure.main(["p3", "-X", "x.ccss", "--execute"], open_patches=lambda: window,
                        open_meter=lambda: Meter(window), sleep=lambda s: None, results=tmp_path)
    with path.open() as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 2 * len(p3.series())
    for row in rows:
        wanted = p3.decode([float(row[f"code_{c}"]) for c in "rgb"], 2.01)
        assert [float(row[c]) for c in "XYZ"] == pytest.approx(wanted, abs=0.02, rel=0.001)


class Sleeper:
    def terminate(self):
        pass
