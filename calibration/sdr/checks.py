"""Checks around the measurements: clipping, headroom and drift."""

import numpy as np
import structlog
from liveloop.cie import delta_e_2000, lab

from .monitor import Refused

log = structlog.stdlib.get_logger()

# -- clipping and headroom ----------------------------------------------------------------------


class Clipped(Refused):
    """Levels clipped or out of order: a lower Contrast may cure it."""

    def __init__(self, message: str, steps: frozenset = frozenset()):
        super().__init__(message)
        self.steps = steps


TOP_CODES = (235, 247, 251, 253, 255)  # single-code steps are too small to judge
BOTTOM_CODES = (0, 16, 32)
CHANNELS = {"red": (1, 0, 0), "green": (0, 1, 0), "blue": (0, 0, 1), "grey": (1, 1, 1)}
NOISE_RELATIVE, NOISE_FLOOR = 0.0015, 0.004  # assumed meter noise, if the repeats show less
MIN_STEP = 0.25  # of the step a 2.2 curve would give
HEADROOM = 1.02  # native white over the wanted luminance, before any white point correction
EXCESS = 1.5


def check_levels(meter, luminance: float, brightness: int | None = None) -> dict:
    """Run with identity stages. Raises Refused for clipped or reversed levels, or too little
    light; crushed near-black only warns, since the panel's black hides the darkest steps."""
    codes = sorted(set(TOP_CODES + BOTTOM_CODES))
    keys = [("grey", 0)]  # black is the same for every channel: read it once
    keys += [(name, code) for name in CHANNELS for code in codes if code]
    patches = np.array([np.multiply(CHANNELS[n], c / 255) for n, c in keys], dtype=float)
    # Twice, the second time backwards: cancels steady drift and shows the noise.
    xyz = meter.measure(np.vstack([patches, patches[::-1]]))
    passes = np.stack([xyz[: len(keys)], xyz[len(keys):][::-1]]).sum(axis=2)  # X+Y+Z, for blue
    mean = passes.mean(axis=0)
    value = dict(zip(keys, mean, strict=True))
    value.update({(name, 0): value["grey", 0] for name in CHANNELS})
    for name in CHANNELS:  # raw X+Y+Z of both passes, so that a refusal can be diagnosed
        readings = {str(c): [round(float(v), 3) for v in passes[:, keys.index(
            (name, c) if c else ("grey", 0))]] for c in codes}
        log.info("Level readings", channel=name, xyz_sum_by_code=readings)
    # Noise from how the passes differ once a steady drift is fitted out (bright patches only).
    bright = np.flatnonzero(mean > 0.01 * mean.max())
    difference = (passes[0] - passes[1])[bright] / mean[bright]
    residual = difference - np.polyval(np.polyfit(bright, difference, 1), bright)
    relative = max(float(residual.std(ddof=2)) / 2, NOISE_RELATIVE)

    def noise(key):
        return max(relative * value[key], NOISE_FLOOR)

    failures, warnings, failed_steps = [], [], set()
    for name in CHANNELS:
        black, full = value[name, 0], value[name, 255] - value[name, 0]
        for group, part in (("top", TOP_CODES), ("near-black", BOTTOM_CODES)):
            for low, high in zip(part, part[1:], strict=False):
                rise = value[name, high] - value[name, low]
                expected = full * ((high / 255) ** 2.2 - (low / 255) ** 2.2)
                sigma = float(np.hypot(noise((name, low)), noise((name, high))))
                where = f"{name} {low} to {high}"
                if rise < -3 * sigma:
                    failures.append(f"{where}: goes down")
                    failed_steps.add(where)
                elif expected < 4 * sigma:
                    if group == "top":
                        failures.append(f"{where}: too noisy or dim to judge")
                        failed_steps.add(where)
                elif rise < max(MIN_STEP * expected, 2 * sigma):
                    message = (f"{where}: not distinct ({value[name, low]:.3f} to "
                               f"{value[name, high]:.3f}, rise {rise:.3f}, expected {expected:.3f})")
                    (failures if group == "top" else warnings).append(message)
                    if group == "top":
                        failed_steps.add(where)
        log.debug("Levels measured", channel=name, black=float(black), full=float(full))
    white = float(xyz[keys.index(("grey", 255)), 1])
    black = float(xyz[keys.index(("grey", 0)), 1])
    for message in warnings:
        log.warning("Near-black levels crushed; check the input range and Contrast",
                    detail=message)
    if failures:
        raise Clipped("levels are clipped or out of order (Contrast too high, or the input range is not full): "
                      + "; ".join(failures), frozenset(failed_steps))
    now = "" if brightness is None else f" (now {brightness})"
    if white < luminance * HEADROOM:
        raise Refused(f"white is {white:.0f} cd/m2, too little for {luminance:.0f}: RAISE "
                      f"Brightness in the OSD{now}, or ask for less with --luminance")
    if white > luminance * EXCESS:
        log.warning("Much more light than needed; LOWER Brightness for a better black",
                    white_cdm2=round(white, 1), wanted_cdm2=luminance, brightness=brightness)
    log.info("Levels checked", white_cdm2=round(white, 1), black_cdm2=round(black, 3),
             warnings=len(warnings))
    return {"white_cdm2": white, "black_cdm2": black, "warnings": warnings}


# -- drift --------------------------------------------------------------------------------------

REFERENCE_EVERY = 12  # patches between reference white and black readings
WARN_DRIFT = 0.005
MAX_DRIFT = 0.02  # white luminance change within one set of patches
MAX_DRIFT_DE = 1.0  # white colour change within one set
MAX_BLACK_DRIFT = 0.05  # cd/m2, or a fifth of black if that is more


def measure_with_drift(meter, patches, every: int = REFERENCE_EVERY) -> tuple[np.ndarray, dict]:
    """Measure `patches` with reference white and black interleaved, and bring every reading to
    the state at the first reference. The panel settings must not change during one call.

    Like dispread -I bw: black is taken as an added offset and white as a gain (per X, Y, Z),
    both interpolated linearly by position between references."""
    patches = np.asarray(patches, dtype=float)
    sent, wanted, references = [], [], []
    for start in range(0, len(patches), every):
        references.append(len(sent))
        sent += [np.zeros(3), np.ones(3)]
        for patch in patches[start : start + every]:
            wanted.append(len(sent))
            sent.append(patch)
    references.append(len(sent))
    sent += [np.zeros(3), np.ones(3)]
    xyz = meter.measure(np.array(sent))
    blacks = np.array([xyz[i] for i in references])
    whites = np.array([xyz[i + 1] for i in references])

    change = whites[:, 1] / whites[0, 1] - 1
    colour = delta_e_2000(lab(whites, whites[0]), lab(whites[0], whites[0]))
    black_change = float(np.abs(blacks[:, 1] - blacks[0, 1]).max())
    info = {"white_drift": float(np.abs(change).max()), "white_drift_de2000": float(colour.max()),
            "black_drift_cdm2": black_change}
    black_limit = max(MAX_BLACK_DRIFT, 0.2 * float(blacks[:, 1].mean()))
    if (info["white_drift"] > MAX_DRIFT or info["white_drift_de2000"] > MAX_DRIFT_DE
            or black_change > black_limit):
        raise Refused(f"the readings drifted too much ({info['white_drift']:.1%} white, "
                      f"{info['white_drift_de2000']:.2f} dE2000, {black_change:.3f} cd/m2 black): "
                      "warm up for 30 minutes, keep the meter still, turn off automatic "
                      "brightness, and run again")
    report = log.warning if info["white_drift"] > WARN_DRIFT else log.info
    report("Drift within limits, compensated", **{k: round(v, 5) for k, v in info.items()})

    at = np.array(references, dtype=float)
    out = []
    for i in wanted:
        black = np.array([np.interp(i, at, blacks[:, k]) for k in range(3)])
        white = np.array([np.interp(i, at, whites[:, k]) for k in range(3)])
        gain = (whites[0] - blacks[0]) / np.maximum(white - black, 1e-9)
        out.append(np.maximum(blacks[0] + (xyz[i] - black) * gain, 0))
    return np.array(out), info
