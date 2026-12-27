"""lag_read on films made here, with a known delay."""

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy", reason="needs NumPy")

SPEC = importlib.util.spec_from_file_location(
    "lag_read", Path(__file__).with_name("lag_read.py"))
lag_read = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(lag_read)

RATE = 239.7
MAC = np.array([[20, 30], [150, 24], [152, 100], [18, 96]], float)
DELL = np.array([[180, 20], [310, 28], [308, 104], [182, 110]], float)


def screen(first: int, start: float, delay: float, pictures: int, label: str = "off"):
    """Levels of the 18 squares through a film, with a 5 ms fade, and the log of the frames."""
    count = int(pictures / RATE * 60) + 4
    shown = start + np.arange(count) / 60
    numbers = first + np.arange(count)
    states = np.zeros((count, 18))
    gray = numbers ^ (numbers >> 1)
    states[:, :16] = (gray[:, None] >> np.arange(16)) & 1
    states[:, 16] = 1
    t = np.arange(pictures) / RATE + 100
    levels = np.repeat(states[:1], pictures, axis=0)
    for k in range(1, count):
        levels += np.clip((t - shown[k] - delay) / 0.005, 0, 1)[:, None] * (states[k] - states[k - 1])
    return levels * 180 + 20, {int(n): (float(s), label) for n, s in zip(numbers, shown, strict=True)}


@pytest.mark.parametrize("delay", [0.005, 0.0123, 0.0283, 0.045])
def test_delay_is_found(delay):
    mac, mac_log = screen(500, 100.0, 0.004, 1200)
    dell, dell_log = screen(70, 100.0061, 0.004 + delay, 1200, "on")
    r = lag_read.lag(mac + np.random.default_rng(1).normal(0, 3, mac.shape), dell, {"mac": mac_log, "dell": dell_log})
    assert r["lag_ms"] == pytest.approx(delay * 1000, abs=0.4)
    assert r["film_rate"] == pytest.approx(RATE, rel=1e-3)
    assert r["label"] == "on"


def test_wrong_corners_are_refused():
    with pytest.raises(ValueError, match="wrong corners"):
        lag_read.changes(np.full((100, 18), 90.0))


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_a_real_file_at_a_wrong_playback_speed(tmp_path):
    """Slanted patterns, compressed video, and a file that claims 30 pictures a second."""
    pictures = 480
    mac, mac_log = screen(500, 100.0, 0.004, pictures)
    dell, dell_log = screen(70, 100.0061, 0.0243, pictures)
    film = np.full((pictures, 128, 320), 40, np.uint8)
    yy, xx = np.mgrid[:128, :320]
    for corners, levels in ((MAC, mac), (DELL, dell)):
        back = np.linalg.inv(lag_read.homography(corners)) @ np.stack([xx.ravel(), yy.ravel(), np.ones(xx.size)])
        u, v = back[0] / back[2], back[1] / back[2]
        inside = (u >= 0) & (u < 1) & (v >= 0) & (v < 1)
        cell = (np.floor(v[inside] * 3) * 6 + np.floor(u[inside] * 6)).astype(int)
        film.reshape(pictures, -1)[:, inside] = levels[:, cell]
    clip = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "320x128", "-r", "30", "-i", "-",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", clip], input=film.tobytes(), check=True)
    levels = lag_read.film(clip, [lag_read.cell_points(MAC), lag_read.cell_points(DELL)])
    r = lag_read.lag(*levels, {"mac": mac_log, "dell": dell_log})
    assert r["lag_ms"] == pytest.approx(20.3, abs=0.6)
    assert r["film_rate"] == pytest.approx(RATE, rel=5e-3)


@pytest.mark.parametrize("rows, why", [
    (["mac"], "has only the Mac's screen"),
    (["dell"], "no rows for the Mac's screen"),
    ([], "no shown frames"),
])
def test_a_log_without_both_screens_is_refused(tmp_path, rows, why):
    """No film is needed: the log is refused before the film is opened."""
    log = tmp_path / "log.csv"
    log.write_text("screen,frame,label,target,shown\n" + "".join(f"{name},1,off,1.0,1.0\n" for name in rows))
    corner = ["0,0", "1,0", "1,1", "0,1"]
    r = subprocess.run([sys.executable, "-B", Path(__file__).with_name("lag_read.py"), "read", tmp_path / "none.mp4", log,
                        "--mac", *corner, "--dell", *corner], capture_output=True, text=True, timeout=60)
    assert r.returncode == 1
    assert why in r.stderr
    assert "A recording with the monitor is needed" in r.stderr
    assert "Traceback" not in r.stderr
