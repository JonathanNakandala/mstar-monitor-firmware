"""scripts/gen_latency_charts.py: the committed pictures are its output, and the pages' figures must add up."""

import importlib.util
import shutil
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("gen_latency_charts", REPO / "scripts/gen_latency_charts.py")
charts = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(charts)
PAGES = ("low-latency.md", "latency.md", "picture-hardware.md")


def changed(tmp_path: Path, page: str, old: str, new: str) -> Path:
    (tmp_path / "docs/chip").mkdir(parents=True)
    for name in PAGES:
        shutil.copy(REPO / "docs/chip" / name, tmp_path / "docs/chip" / name)
    path = tmp_path / "docs/chip" / page
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    return tmp_path


def test_committed_pictures_are_the_generator_output():
    for name, text in charts.build().items():
        assert (charts.OUT / name).read_text(encoding="utf-8") == text, f"{name}: run scripts/gen_latency_charts.py"


@pytest.mark.parametrize(
    ("page", "old", "new"),
    [
        ("low-latency.md", "about 25 ms in total", "about 30 ms in total"),
        ("low-latency.md", "| 17 ms | Inferred", "| 25 ms | Inferred"),
        ("low-latency.md", "| 3 to 4 ms |", "| 6 to 7 ms |"),
        ("low-latency.md", "| 5 ms | Review", "| 8 ms | Review"),
        ("low-latency.md", "up to 16 ms after", "up to 12 ms after"),
        ("low-latency.md", "average pixel time, 9.9 ms", "average pixel time, 14 ms"),
        ("latency.md", "about 20 ms is processing", "about 22 ms is processing"),
        ("picture-hardware.md", "4,000 by 2,222 pixel times", "4,000 by 2,500 pixel times"),
    ],
)
def test_a_figure_that_no_longer_fits_is_refused(tmp_path, page, old, new):
    with pytest.raises(SystemExit):
        charts.build(changed(tmp_path, page, old, new))


def test_a_changed_figure_changes_the_picture(tmp_path):
    root = changed(tmp_path, "low-latency.md", "| 3 to 4 ms |", "| 3 to 5 ms |")
    assert charts.build(root)["latency-timeline.svg"] != charts.build()["latency-timeline.svg"]


def test_both_low_latency_outcomes_are_shown_as_unknown():
    text = charts.build()["latency-timeline.svg"]
    for words in ("IF the chip stops waiting", "IF the chip still reads a stored frame", "UNKNOWN", "No gain has been shown"):
        assert words in text


def test_the_screen_is_drawn_from_top_to_bottom():
    n = charts.numbers()
    top, middle, bottom = (charts.progress(n, charts.MOMENT, height) for height in (0.0, 0.43, 1.0))
    assert top == 1 and 0 < middle < 1 and bottom == 0
    for height in (0.0, 0.5, 1.0):  # half changed one total after the line arrived, whatever its height
        ms = n["total"] + n["draw"] * height
        assert abs(charts.progress(n, ms, height) - 0.5) < 0.01


def test_a_changed_pixel_time_changes_the_picture(tmp_path):
    root = changed(tmp_path, "low-latency.md", "average pixel time, 9.9 ms", "average pixel time, 10.4 ms")
    assert charts.build(root)["latency-down-screen.svg"] != charts.build()["latency-down-screen.svg"]


def test_other_rates():
    def lost(hz):
        shown = [frame for _, frame, _ in charts.refreshes(hz)]
        return [k for k in range(1, max(shown)) if k not in shown], shown

    assert lost(75)[0] == [4]  # one in five, as latency.md says
    missed, shown = lost(50)
    assert not missed and len(shown) > len(set(shown))  # repeats, nothing lost
    for hz in (50, 75):
        delays = [d for _, _, d in charts.refreshes(hz) if d is not None]
        assert 1000 / hz <= min(delays) and max(delays) < 1000 / hz + charts.FRAME
