"""Harder moving scenes and full-picture metrics.

    PYTHONPATH=simulators poetry run python -m fald_sim.video            # default and fitted optics
    PYTHONPATH=simulators poetry run python -m fald_sim.video --quick    # default optics only

Writes out/fald_sim/video*.{md,json}. The metrics are plain numbers computed from a
simulated luminance picture; everything they rest on is in `Optics` and in the scene generators.
Grey scenes, synthetic, panel codes: what that leaves out is in `docs/tools/backlight-simulator.md`.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import firmware, patterns
from .algorithm import PWM_FULL, ZONES_X, ZONES_Y
from .algorithm import SCREEN_H as H
from .algorithm import SCREEN_W as W
from .calibrate import FITTED
from .ideas import IDEAS, SUB_X, SUB_Y
from .metrics import pq
from .optics import Optics, backlight, shrink

GAMMA = 2.2
BRIGHT = (200 / 255) ** GAMMA


class VFrame:
    """Statistics (24x16 and 48x48) and the 768x432 linear picture of one frame."""

    def __init__(self, code: np.ndarray):
        h, w = H // (ZONES_Y * SUB_Y), W // (ZONES_X * SUB_X)
        blocks = code.reshape(ZONES_Y * SUB_Y, h, ZONES_X * SUB_X, w)
        total = blocks.sum(axis=(1, 3), dtype=np.int64)
        self.sub_avg = total // (h * w)
        self.sub_max = blocks.max(axis=(1, 3)).astype(np.int64)

        def zones(x):
            return x.reshape(ZONES_Y, SUB_Y, ZONES_X, SUB_X)

        self.avg = zones(total).sum(axis=(1, 3)) // (h * w * SUB_X * SUB_Y)
        self.max = zones(self.sub_max).max(axis=(1, 3))
        lut = ((np.arange(256) / 255) ** GAMMA).astype(np.float32)
        self.linear = shrink(lut[code]).astype(np.float16)


# --- scenes ------------------------------------------------------------------------------------

def _rect(f, x, y, w, h, v):
    x, y = int(x), int(y)
    f[max(y, 0) : max(y + h, 0), max(x, 0) : max(x + w, 0)] = v


def _backdrop(shift: int, low: int, high: int) -> np.ndarray:
    """A smooth, slowly panning dim background."""
    x = (np.arange(W // 8) * 8 + shift) / 700
    y = np.arange(H // 8) * 8 / 500
    wave = 0.5 + 0.25 * np.sin(x[None, :] + 2 * np.sin(y[:, None])) + 0.25 * np.cos(
        1.7 * x[None, :] - y[:, None])
    small = (low + (high - low) * wave).astype(np.uint8)
    return np.repeat(np.repeat(small, 8, 0), 8, 1)


def highlight():
    """A small bright object crossing a near-black scene."""
    for i in range(90):
        f = patterns.blank(10)
        _rect(f, 500 + 24 * i, 500 + 11 * i, 60, 60, 255)
        yield f


def starfield():
    rng = np.random.default_rng(7)
    xs, ys = rng.integers(0, W, 160), rng.integers(0, H - 8, 160)
    sizes, vals = rng.choice([4, 6, 8, 16], 160, p=[0.5, 0.25, 0.2, 0.05]), rng.integers(150, 256,
                                                                                          160)
    for i in range(80):
        f = patterns.blank()
        for x, y, s, v in zip(xs, ys, sizes, vals):
            _rect(f, (x + 4 * i) % (W - 16), y, s, s, v)
        yield f


def subtitles():
    text = patterns.subtitle() > 0
    for i in range(120):
        f = _backdrop(6 * i, 8, 48)
        if (i // 30) % 2:
            f[text] = 235
        yield f


def game_hud():
    """Panning dim world, static HUD, a muzzle flash and an explosion."""
    for i in range(120):
        f = _backdrop(14 * i, 6, 90)
        _rect(f, 160, 1940, 700, 50, 220)  # health bar
        _rect(f, 160, 2020, 500, 30, 140)
        _rect(f, 3300, 120, 420, 420, 60)  # minimap
        _rect(f, 3440, 260, 30, 30, 255)
        _rect(f, 3600, 1960, 40, 90, 255)  # ammo digits
        _rect(f, 3660, 1960, 40, 90, 255)
        _rect(f, W // 2 - 30, H // 2 - 3, 60, 6, 255)  # crosshair
        _rect(f, W // 2 - 3, H // 2 - 30, 6, 60, 255)
        if i in (30, 31, 38, 39):
            _rect(f, 2100, 1400, 300, 220, 255)
        if 70 <= i < 100:
            side = 900 - 12 * (i - 70)
            _rect(f, 1200 - side // 2, 900 - side // 2, side, side, 255 - 6 * (i - 70))
        yield f


def fades():
    """A dim scene with lamps fading to black and back, over one second each way."""
    base = _backdrop(0, 20, 120)
    _rect(base, 800, 500, 260, 260, 255)
    _rect(base, 2900, 1400, 120, 120, 255)
    for i in range(180):
        k = np.clip(1 - (i - 10) / 60, 0, 1) if i < 90 else np.clip((i - 100) / 60, 0, 1)
        yield (base * float(k)).astype(np.uint8)


def cuts():
    """Cuts every half second: dark/bright, and left/right halves with the same frame mean."""
    dark = _backdrop(0, 4, 30)
    _rect(dark, 3000, 1500, 200, 200, 255)
    bright = _backdrop(900, 110, 220)
    left, right = patterns.blank(8), patterns.blank(8)
    _rect(left, 200, 300, 1400, 1500, 200)
    _rect(right, 2240, 300, 1400, 1500, 200)
    for f in (dark, bright, dark, left, right, left, right):
        for _ in range(30):
            yield f


def desktop():
    """Dark-theme desktop with two windows, text and a moving cursor."""
    base = patterns.blank(28)
    _rect(base, 0, 0, W, 60, 45)
    _rect(base, 300, 250, 1700, 1500, 18)
    _rect(base, 2200, 500, 1300, 1100, 50)
    rng = np.random.default_rng(9)
    for x0, y0, width, rows in ((380, 330, 1400, 24), (2280, 580, 1000, 14)):
        for r in range(rows):
            for x in range(x0, x0 + int(rng.integers(width // 3, width)), 22):
                _rect(base, x, y0 + 56 * r, 12, 24, 190)
    for i in range(120):
        f = base.copy()
        for k in range(48):  # arrow: a white triangle
            _rect(f, 200 + 28 * i, 1900 - 13 * i + k, 1 + k * 2 // 3, 1, 255)
        yield f


def bright_day():
    """A bright outdoor frame with small white glints: reaches the power budget."""
    for i in range(60):
        f = _backdrop(8 * i, 140, 215)
        _rect(f, 1000 + 10 * i, 500, 240, 240, 255)
        _rect(f, 2800, 1300, 100, 100, 255)
        yield f


def blink():
    """A box blinking at 15 Hz on dim grey."""
    a, b = (patterns.box(patterns.CX, patterns.CY, 120, 120, v, 40) for v in (255, 40))
    for _ in range(30):
        yield from (a, a, b, b)


SCENES = {f.__name__: f for f in (highlight, starfield, subtitles, game_hud, fades, cuts, desktop,
                                  bright_day, blink)}
LEAD_IN = 60


def build(name: str) -> list:
    out, last, frame = [], None, None
    for code in SCENES[name]():
        if code is not last:
            last, frame = code, VFrame(code)
        out.append(frame)
    return out


# --- playback and metrics ----------------------------------------------------------------------

def light_of(algo, stats, duty, optics: Optics) -> tuple:
    """(relative light, compensation gain in linear light or None) on the 768x432 grid."""
    light = backlight(duty, optics)
    gain = None
    if algo.compensation:
        estimate = backlight(duty, a_model)
        g = np.minimum(np.maximum(estimate, 1 / 1024) ** (-1 / GAMMA), algo.max_gain)
        gain = g**GAMMA
    return light, gain


a_model = Optics()  # what pixel compensation believes, whatever the real optics


def luminance(linear, light, gain, optics: Optics) -> np.ndarray:
    x = linear if gain is None else np.minimum(linear * gain, 1.0)
    leak = 1 / optics.contrast
    return optics.peak * light * np.where(linear > 0, leak + (1 - leak) * x, leak)


def play(cls, fw, frames: list, optics: Optics, latency: int = 1) -> dict:
    algo, still = cls(fw), cls(fw)
    seq = [frames[0]] * LEAD_IN + frames
    queue, rows, steady_cache = [], [], {}
    previous = None
    for i, f in enumerate(seq):
        queue.append(algo.step(f))
        duty = queue[max(len(queue) - 1 - latency, 0)]
        if i < LEAD_IN - 1:
            continue
        light, gain = light_of(algo, f, duty, optics)
        linear = f.linear.astype(np.float32)
        lum = luminance(linear, light, gain, optics)
        code_pq = pq(lum[1::3, 1::3])
        if i >= LEAD_IN:
            sub = lum[1::3, 1::3]
            lin = linear[1::3, 1::3]
            target = optics.peak * lin
            if id(f) not in steady_cache:
                d = still.steady(f)
                sl, sg = light_of(still, f, d, optics)
                steady_cache[id(f)] = pq(luminance(linear, sl, sg, optics)[1::3, 1::3])
            row = {"lag": float(np.abs(code_pq - steady_cache[id(f)]).mean()),
                   "error": float(np.abs(code_pq - pq(target)).mean()),
                   "power": float(duty.sum() / (duty.size * PWM_FULL))}
            bright = lin >= BRIGHT
            if bright.any():
                row["highlight"] = float(sub[bright].mean())
            seen = target > 1.0
            if seen.any():
                row["underlit"] = float((sub[seen] < 0.5 * target[seen]).mean())
            black = lin == 0
            dim = lin <= (32 / 255) ** GAMMA
            if black.any():
                row["black"] = float(sub[black].mean())
                row["black99"] = float(np.percentile(sub[black], 99))
            elif dim.any():
                row["black"] = float(sub[dim].mean())
            static = np.abs(lin - previous[0]) < 1e-4
            if static.any():
                jump = np.abs(code_pq - previous[1])[static]
                row["flicker"] = float(jump.mean())
                row["flicker99"] = float(np.percentile(jump, 99))
            rows.append(row)
        previous = linear[1::3, 1::3], code_pq
    keys = sorted({k for r in rows for k in r})
    out = {k: float(np.mean([r[k] for r in rows if k in r])) for k in keys}
    out["power_max"] = max(r["power"] for r in rows)
    return out


def step_response(cls, fw, optics: Optics, latency: int = 1) -> dict:
    """Black, then a 640x540 square (small enough to keep stock's filter on), then black."""
    on = VFrame(patterns.box(1920, 1080, 640, 540))
    off = VFrame(patterns.blank())
    algo, queue, seen = cls(fw), [], []
    for f in [off] * 3 + [on] * 180 + [off] * 180:
        queue.append(algo.step(f))
        duty = queue[max(len(queue) - 1 - latency, 0)]
        seen.append(float(backlight(duty, optics)[216, 384]))
    rise, fall = np.array(seen[3:183]), np.array(seen[183:])
    first = lambda c: int(np.flatnonzero(c)[0]) if c.any() else 180  # noqa: E731
    return {"rise_ms": first(rise >= 0.9 * rise[-1]) * 1000 / 60,
            "fall_ms": first(fall <= 0.1 * rise[-1]) * 1000 / 60}


def still_response(cls, fw, optics: Optics) -> dict:
    """Settled halo on black (a 100 px square; two lines of white text) and window luminance."""
    algo, out = cls(fw), {}
    pictures = {"dot": patterns.STILLS["dot100"](), "text": patterns.subtitle(),
                "w1": patterns.window(1), "w10": patterns.window(10),
                "w100": patterns.window(100)}
    for name, code in pictures.items():
        f = VFrame(code)
        duty = algo.steady(f)
        linear = f.linear.astype(np.float32)
        light, gain = light_of(algo, f, duty, optics)
        lum = luminance(linear, light, gain, optics)
        if name in ("dot", "text"):
            black = linear == 0
            out[f"{name}_halo"] = float(np.percentile(lum[black], 99.9))
            out[f"{name}_glow"] = float((lum[black] > 0.05).mean())
        else:
            out[name] = float(lum[linear >= BRIGHT].mean())
    return out


def job(spec) -> tuple:
    label, scene, optics, names = spec
    fw = firmware.load()
    if scene == "step":
        return label, scene, {n: step_response(IDEAS[n], fw, optics) for n in names}
    if scene == "stills":
        return label, scene, {n: still_response(IDEAS[n], fw, optics) for n in names}
    frames = build(scene)
    return label, scene, {n: play(IDEAS[n], fw, frames, optics) for n in names}


# (column, scene or None for the mean over scenes that have it, key, format)
COLUMNS = [
    ("rise ms", "step", "rise_ms", "{:.0f}"),
    ("fall ms", "step", "fall_ms", "{:.0f}"),
    ("lag PQ", None, "lag", "{:.1f}"),
    ("moving dot nits", "highlight", "highlight", "{:.0f}"),
    ("star nits", "starfield", "highlight", "{:.0f}"),
    ("star sky p99", "starfield", "black99", "{:.2f}"),
    ("subtitle nits", "subtitles", "highlight", "{:.0f}"),
    ("HUD nits", "game_hud", "highlight", "{:.0f}"),
    ("desktop text nits", "desktop", "highlight", "{:.0f}"),
    ("desktop flicker99", "desktop", "flicker99", "{:.2f}"),
    ("game flicker99", "game_hud", "flicker99", "{:.1f}"),
    ("sub flicker99", "subtitles", "flicker99", "{:.1f}"),
    ("blink flicker99", "blink", "flicker99", "{:.1f}"),
    ("dot halo p99.9", "stills", "dot_halo", "{:.2f}"),
    ("dot glow area", "stills", "dot_glow", "{:.1%}"),
    ("text halo p99.9", "stills", "text_halo", "{:.2f}"),
    ("text glow area", "stills", "text_glow", "{:.1%}"),
    ("1% window", "stills", "w1", "{:.0f}"),
    ("10% window", "stills", "w10", "{:.0f}"),
    ("full white", "stills", "w100", "{:.0f}"),
    ("below half target", None, "underlit", "{:.0%}"),
    ("PQ error", None, "error", "{:.0f}"),
    ("power", None, "power", "{:.1%}"),
    ("power max", None, "power_max", "{:.0%}"),
]


def value(results: dict, name: str, scene, key):
    if scene:
        return results[scene][name].get(key, float("nan"))
    got = [r[name][key] for s, r in results.items() if s not in ("step", "stills") and key in r[name]]
    return float(max(got) if key == "power_max" else np.mean(got))


def table(results: dict, names: list) -> str:
    lines = ["| idea | " + " | ".join(c[0] for c in COLUMNS) + " |",
             "|---" * (len(COLUMNS) + 1) + "|"]
    for n in names:
        cells = [fmt.format(value(results, n, s, k)) for _, s, k, fmt in COLUMNS]
        if n.startswith("sdr"):  # the targets assume the HDR peak
            cells = ["-" if c[0] in ("below half target", "PQ error")
                     or (n == "sdr-stock" and c[1] == "step") else v
                     for c, v in zip(COLUMNS, cells)]
        lines.append(f"| {n} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", choices=[[], *IDEAS], help="default: all")
    parser.add_argument("--quick", action="store_true", help="default optics only")
    parser.add_argument("--jobs", type=int, default=8)
    args = parser.parse_args()
    names = args.names or list(IDEAS)
    sweep = {"default": Optics()}
    if not args.quick:
        sweep["fitted"] = FITTED
    specs = [(label, s, o, names) for label, o in sweep.items() for s in ["step", "stills", *SCENES]]
    out = firmware.ROOT / "out/fald_sim"
    out.mkdir(parents=True, exist_ok=True)
    results = {label: {} for label in sweep}
    with ProcessPoolExecutor(args.jobs) as pool:
        for label, scene, rows in pool.map(job, specs):
            results[label][scene] = rows
    stem = "video-partial" if args.names else "video"
    (out / f"{stem}.json").write_text(json.dumps(results, indent=1))
    text = "\n\n".join(f"## {k}\n\n{table(r, names)}" for k, r in results.items())
    (out / f"{stem}.md").write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
