"""Read the phone films of lag_clock: how much later does the Dell show a frame than the Mac's own screen?

    python lag_read.py still CLIP.mp4 OUT.png                    one picture, to find the corners of both patterns
    python lag_read.py read CLIP.mp4 LOG.csv --mac CORNERS --dell CORNERS

CORNERS: the outer corners of the pattern in the picture, `x,y x,y x,y x,y`: top left, top right, bottom right, bottom left.
The phone must stand still. Real 240 pictures a second are needed; the playback speed of the file does not matter, because
the Mac's own screen serves as the clock.

Each picture change on the film is matched with the time macOS says that frame was shown. The Mac's changes give the time of
every film picture; the Dell's delay is then its changes against its own log. What comes out is Dell minus Mac, never the
delay of the Dell alone. Both screens' pixel response is inside it, so compare clips, not single numbers.
"""

from __future__ import annotations

import argparse
import csv
import subprocess
import sys
from pathlib import Path

import numpy as np

COLUMNS, ROWS, BITS = 6, 3, 16
WHITE, BLACK = 16, 17


def homography(corners: np.ndarray) -> np.ndarray:
    """The map from the unit square (top left first, clockwise) to the picture."""
    a, b = [], []
    for (u, v), (x, y) in zip([(0, 0), (1, 0), (1, 1), (0, 1)], corners, strict=True):
        a += [[u, v, 1, 0, 0, 0, -u * x, -v * x], [0, 0, 0, u, v, 1, -u * y, -v * y]]
        b += [x, y]
    return np.append(np.linalg.solve(np.array(a, float), np.array(b, float)), 1).reshape(3, 3)


def cell_points(corners: np.ndarray, grid: int = 7) -> np.ndarray:
    """Picture coordinates, [square, point, xy], in the middle part of each square."""
    h, inner = homography(corners), np.linspace(0.25, 0.75, grid)
    out = []
    for i in range(COLUMNS * ROWS):
        u, v = np.meshgrid((i % COLUMNS + inner) / COLUMNS, (i // COLUMNS + inner) / ROWS)
        p = h @ np.stack([u.ravel(), v.ravel(), np.ones(u.size)])
        out.append((p[:2] / p[2]).T)
    return np.array(out)


def size(clip: Path) -> tuple[int, int]:
    """Width and height as ffmpeg hands them out, after the phone's rotation."""
    png = subprocess.run(["ffmpeg", "-v", "error", "-i", clip, "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-"],
                         check=True, capture_output=True).stdout
    return int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")


def film(clip: Path, places: list[np.ndarray]) -> list[np.ndarray]:
    """Mean level of every square in every film picture: [picture, square] for each screen."""
    width, height = size(clip)
    index = []
    for points in places:
        xy = np.rint(points).astype(int)
        if (xy < 0).any() or (xy[..., 0] >= width).any() or (xy[..., 1] >= height).any():
            raise ValueError(f"corners outside the picture ({width} x {height})")
        index.append(xy[..., 1] * width + xy[..., 0])
    out: list[list[np.ndarray]] = [[] for _ in places]
    # passthrough: ffmpeg must neither repeat nor drop pictures of a file with an uneven rate
    with subprocess.Popen(["ffmpeg", "-v", "error", "-i", clip, "-fps_mode", "passthrough", "-f", "rawvideo",
                           "-pix_fmt", "gray", "-"], stdout=subprocess.PIPE) as p:
        while len(raw := p.stdout.read(width * height)) == width * height:
            picture = np.frombuffer(raw, np.uint8)
            for levels, i in zip(out, index, strict=True):
                levels.append(picture[i].mean(axis=1))
    if p.returncode:
        raise RuntimeError("ffmpeg could not read the film")
    return [np.array(levels) for levels in out]


def changes(levels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Film position (in pictures, with fraction) at which each frame number appeared, and those numbers."""
    white, black = np.median(levels[:, WHITE]), np.median(levels[:, BLACK])
    if white - black < 30:
        raise ValueError(f"no contrast between the white and black squares ({white:.0f}, {black:.0f}): wrong corners?")
    x = (levels[:, :BITS] - black) / (white - black)
    gray = x > 0.5
    binary = np.logical_xor.accumulate(gray[:, ::-1], axis=1)[:, ::-1]
    number = binary @ (1 << np.arange(BITS))
    when, which = [], []
    for i in np.flatnonzero(np.diff(number) == 1):
        bit = np.flatnonzero(gray[i] != gray[i + 1])[0]
        when.append(i + (0.5 - x[i, bit]) / (x[i + 1, bit] - x[i, bit]))
        which.append(number[i + 1])
    return np.array(when), np.array(which, dtype=int)


def read_log(path: Path) -> dict[str, dict[int, tuple[float, str]]]:
    out: dict[str, dict[int, tuple[float, str]]] = {}
    with path.open() as f:
        for row in csv.DictReader(f):
            if float(row["shown"]) > 0:  # 0: macOS dropped this frame
                out.setdefault(row["screen"], {})[int(row["frame"])] = (float(row["shown"]), row["label"])
    return out


def matched(levels: np.ndarray, log: dict[int, tuple[float, str]]) -> tuple[np.ndarray, np.ndarray, list[str]]:
    when, which = changes(levels)
    keep = [i for i, n in enumerate(which) if int(n) in log]
    return when[keep], np.array([log[int(which[i])][0] for i in keep]), [log[int(which[i])][1] for i in keep]


def lag(mac: np.ndarray, dell: np.ndarray, log: dict) -> dict:
    """Dell minus Mac in milliseconds."""
    when, shown, _ = matched(mac, log["mac"])
    if len(when) < 60:
        raise ValueError(f"only {len(when)} readable frames on the Mac's screen")
    use = np.ones(len(when), bool)
    for _ in range(3):  # a few misread or late frames must not bend the clock
        rate, start = np.polyfit(when[use], shown[use], 1)
        rest = shown - (rate * when + start)
        use = np.abs(rest - np.median(rest[use])) < 0.004
    dell_when, dell_shown, labels = matched(dell, log["dell"])
    if len(dell_when) < 60:
        raise ValueError(f"only {len(dell_when)} readable frames on the Dell")
    late = (rate * dell_when + start - dell_shown) * 1000
    middle = float(np.median(late))
    n = len(late) // 5
    return {"label": "/".join(sorted(set(labels))), "lag_ms": middle,
            "spread_ms": float(np.median(np.abs(late - middle)) * 1.4826),
            "fifths_ms": [float(np.median(late[i * n:(i + 1) * n])) for i in range(5)],
            "film_rate": 1 / rate, "frames": (int(use.sum()), len(late))}


def missing_screen(log: dict) -> str | None:
    """Why a log cannot be read at all, or None."""
    if not log:
        return "the log has no shown frames"
    if "dell" not in log:
        return "the log has only the Mac's screen (was the clock started with --only-builtin?)"
    if "mac" not in log:
        return "the log has no rows for the Mac's screen"
    return None


def corners(text: list[str]) -> np.ndarray:
    return np.array([[float(v) for v in p.split(",")] for p in text])


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    still = sub.add_parser("still")
    still.add_argument("clip", type=Path)
    still.add_argument("out", type=Path)
    read = sub.add_parser("read")
    read.add_argument("clip", type=Path)
    read.add_argument("log", type=Path)
    for name in ("--mac", "--dell"):
        read.add_argument(name, nargs=4, required=True, metavar="x,y")
    a = p.parse_args()
    if a.command == "still":
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", a.clip, "-frames:v", "1", a.out], check=True)
        return
    log = read_log(a.log)
    if why := missing_screen(log):  # before the film, which takes a while to read
        sys.exit(f"{a.log}: {why}. A recording with the monitor is needed: film the clock again with both screens, "
                 "and read that film with its log.")
    r = lag(*film(a.clip, [cell_points(corners(a.mac)), cell_points(corners(a.dell))]), log)
    print(f"low latency {r['label']}: the Dell is {r['lag_ms']:.1f} ms behind the Mac's screen "
          f"(spread {r['spread_ms']:.1f} ms, {r['frames'][1]} frames, film {r['film_rate']:.0f} pictures/s)")
    print("  through the clip:", ", ".join(f"{v:.1f}" for v in r["fifths_ms"]))
    if r["film_rate"] < 200:
        print("  WARNING: fewer than 200 pictures a second were really filmed")
    if "/" in r["label"]:
        print("  WARNING: the label changed during this clip")


if __name__ == "__main__":
    main()
