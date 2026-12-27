"""Backlight for coloured patches: what the firmware pipeline would do under each guess of what
the statistics hardware measures. Offline; nothing was measured with it.

The CPU never sees colour. It reads one (average, maximum) byte pair per zone (`0x2d8c12`), so a
primary can only light a zone differently from a grey through the hardware statistic. A mode bit in
`2E:3E` (bit 7) suggests the brightest channel, which is not confirmed; this module runs the
firmware stages (blend, input curve, blur, strength, output curve, duty, optics) for that and for
three other statistics, so their predictions can be set beside the measured light.

    PYTHONPATH=simulators poetry run python -m fald_sim.colour
"""

from functools import lru_cache

import numpy as np

from . import firmware, patterns
from .algorithm import Params
from .algorithms import NORMAL
from .calibrate import FITTED
from .core import make_dimmer
from .optics import Optics, backlight

# What a statistic reduces one pixel's three panel codes (0..255) to. The hardware's real choice
# is unknown; "max" is the reading of the register name.
STATS = {
    "max": lambda c: np.max(c, axis=-1),
    "mean": lambda c: np.mean(c, axis=-1),
    "luma709": lambda c: c @ np.array([0.2126, 0.7152, 0.0722]),
    "luma2020": lambda c: c @ np.array([0.2627, 0.6780, 0.0593]),
}

# Measured HDR Normal white windows, request 10000 (`readings/white-windows-normal.csv`), cd/m2.
NORMAL_WINDOWS = {1: 280.2, 4: 647.5, 10: 857.8, 25: 1029.0, 50: 632.9, 100: 362.1}


def stat_code(rgb, stat: str = "max") -> int:
    """One pixel's statistic as the byte the hardware would store (truncated)."""
    return int(STATS[stat](np.asarray(rgb, float)))


@lru_cache(maxsize=None)
def _duty(value: int, window_pct: float, params: Params):
    fw = firmware.load()
    frame = np.where(patterns.window(window_pct) > 0, value, 0).astype(np.uint8)
    return make_dimmer(params, fw).steady(frame)[0]


def centre_backlight(value: int, window_pct: float = 10, params: Params = NORMAL,
                     optics: Optics = FITTED) -> float:
    """Relative backlight (1 = every zone at full duty) at the centre of a window whose pixels
    all have statistic `value`, on black, still picture."""
    light = backlight(_duty(int(value), float(window_pct), params), optics)
    h, w = light.shape
    return float(light[h // 2 - 2 : h // 2 + 2, w // 2 - 2 : w // 2 + 2].mean())


def patch_ratio(channel_code: float, stat: str, window_pct: float = 10, **kw) -> float:
    """Backlight of a single-channel patch divided by the backlight of a grey with the same code
    in that channel, under `stat`. 1.0 means the backlight cannot explain a difference."""
    primary = (channel_code, 0.0, 0.0)
    grey = (channel_code,) * 3
    return centre_backlight(stat_code(primary, stat), window_pct, **kw) / centre_backlight(
        stat_code(grey, stat), window_pct, **kw)


def window_series(value: int = 255, params: Params = NORMAL, optics: Optics = FITTED) -> dict:
    """Centre backlight of white windows, relative to the 10 % window."""
    base = centre_backlight(value, 10, params, optics)
    return {w: centre_backlight(value, w, params, optics) / base for w in NORMAL_WINDOWS}


def measured_windows() -> dict:
    base = NORMAL_WINDOWS[10]
    return {w: v / base for w, v in NORMAL_WINDOWS.items()}


def main():
    print("window series (relative to 10 %), stat 255, HDR Normal")
    model, data = window_series(), measured_windows()
    for w in NORMAL_WINDOWS:
        print(f"  {w:>3} %  model {model[w]:.3f}  measured {data[w]:.3f}")
    rms = np.sqrt(np.mean([np.log(model[w] / data[w]) ** 2 for w in model]))
    print(f"  rms log error {rms:.3f}")
    print("\nbacklight of a single-channel patch / backlight of a grey with the same channel code")
    print("  code   " + "  ".join(f"{s:>9}" for s in STATS))
    for code in (40, 80, 128, 145, 180, 230, 255):
        print(f"  {code:>4}   " + "  ".join(f"{patch_ratio(code, s):9.3f}" for s in STATS))


if __name__ == "__main__":
    main()
