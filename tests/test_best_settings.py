"""The figures of the page of best settings without custom firmware follow from the readings."""

import copy
import importlib.util
import json
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gen_preset_charts", REPO / "scripts" / "gen_preset_charts.py")
charts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(charts)
from liveloop.model import delta_e_itp  # noqa: E402  (the generator puts calibration/ on the path)
from tables import errormaps  # noqa: E402

PAGE = (REPO / "docs/dell-up2718q/best-settings.md").read_text(encoding="utf-8")
DATA = json.loads(charts.READINGS.read_text(encoding="utf-8"))
GREYS = json.loads((errormaps.READINGS.parent / "stock-greys.json").read_text(encoding="utf-8"))
P3 = ((0.68, 0.32), (0.265, 0.69), (0.15, 0.06))


def score(data: dict, preset: str, corners, power=None) -> tuple[float, float]:
    """(greys, colours): average error. Without a power the sRGB curve. The patches the panel cannot show are left out."""
    read = data["spaces"].get(preset) or data["presets"][preset]
    signals = {k: np.array(v, dtype=float) for k, v in (data["signal"] | data["more_signal"]).items() if k in read}
    sent = np.array(list(signals.values()))
    light = sent**power if power else np.where(sent <= 0.04045, sent / 12.92, ((sent + 0.055) / 1.055) ** 2.4)
    want = light @ charts.charts.rgb_to_xyz(corners, charts.D65).T * read["white"][1]
    error = delta_e_itp(np.array([read[k] for k in signals]), want)
    grey = np.ptp(sent, axis=1) == 0
    return error[grey].mean(), error[~grey & charts.showable(data, want)].mean()


def statements(data: dict, greys: dict) -> list[str]:
    """What the page must say, worked out from the readings."""
    rec = charts.REC709
    p3 = [score(data, name, P3)[1] for name in ("Standard", "sRGB", "Adobe RGB", "DCI-P3")]
    normal = [read / asked for asked, read in greys["normal"] if 4 <= asked <= 1210]
    vivid = [read / asked for asked, read in greys["vivid"] if asked <= 401]
    x, y = charts.xy(data["temperatures"]["6500 K"]["white"])
    white = [data["presets"]["Standard"]["white"][1], data["spaces"]["sRGB"]["white"][1]]
    return [
        f"Average colour error {score(data, 'sRGB', rec, 2.2)[1]:.1f}, against {score(data, 'Standard', rec, 2.2)[1]:.0f} in Standard",
        f"grey error {score(data, 'REC709', rec, 2.4)[0]:.0f}, against {score(data, 'sRGB', rec, 2.4)[0]:.0f} for sRGB",
        f"miss by {min(p3):.0f} to {max(p3):.0f} on average",
        f"(error {score(data, 'Game', rec, 2.2)[1]:.0f} against sRGB)",
        f"x {x:.3f}, y {y:.3f}, the nearest",
        f"white read about {round(min(white) / 5) * 5} to\n{round(max(white) / 5) * 5} cd/m2",
        f"only {min(normal) * 100:.0f} to {max(normal) * 100:.0f} % of the light",
        f"shows {min(vivid):.1f} to {max(vivid):.1f} times",
    ]


@pytest.mark.parametrize("statement", statements(DATA, GREYS))
def test_sdr_and_brightness_figures(statement):
    assert statement in PAGE


def test_6500_k_is_the_most_neutral_temperature():
    def uv(x, y):
        return np.array([4 * x, 9 * y]) / (-2 * x + 12 * y + 3)

    def off(name):
        return np.linalg.norm(uv(*charts.xy(DATA["temperatures"][name]["white"])) - uv(*charts.D65))

    assert min(DATA["temperatures"], key=off) == "6500 K"


def test_table_of_hdr_errors_is_the_readings():
    modes = errormaps.load()
    for key, name in (("normal", r"\*\*Normal\*\*"), ("vivid", "Vivid")):
        mode = modes[key]
        greys, colours = (mode.score(mode.error(), which) for which in ("greys", "colours"))
        assert (greys[0], colours[0]) == (5, 19)
        cells = " | ".join(f"{average:.0f} / {worst:.0f}" for _, average, worst in (greys, colours))
        assert any(line.startswith(f"| {name.replace(chr(92), '')} | {cells} |") for line in PAGE.splitlines())


def test_a_changed_reading_is_noticed():
    data, greys = copy.deepcopy(DATA), copy.deepcopy(GREYS)
    for read in [*data["spaces"].values(), *data["presets"].values(), data["temperatures"]["6500 K"]]:
        read["white"][0] *= 1.15
        read["white"][1] *= 1.1
    for rows in (greys["normal"], greys["vivid"]):
        for row in rows:
            row[1] *= 1.15
    assert not any(new in PAGE for new in statements(data, greys))
