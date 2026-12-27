"""Fit the light-spread assumptions to the measured window series (HDR Vivid, contrast 75).

    PYTHONPATH=simulators poetry run python -m fald_sim.calibrate

The measured values are colorimeter readings of one Dell UP2718Q (i1Display Pro, centre of a white window, 3 s settled). The fit uses the simulated stock Vivid
pipeline, so it absorbs any error in that pipeline as well as in the optics: it is a consistency
check and a second set of assumptions, not a measurement of the light spread.
"""

from itertools import product

import numpy as np

from . import firmware, patterns
from .algorithms import VIVID
from .core import make_dimmer
from .optics import Optics, backlight

WINDOWS = (1, 4, 10, 25, 50, 100)
MEASURED_C75 = (532, 921, 1042, 935, 513, 387)  # cd/m2
MEASURED_C50 = (282, 515, 594, 584, 322, 229)

# the result of the fit below, rounded
FITTED = Optics(sigma=1.0, tail_weight=0.8, tail_sigma=3.0, peak=1320.0)


def duties(fw) -> list:
    dimmer = make_dimmer(VIVID, fw)
    return [dimmer.steady(patterns.window(p))[0] for p in WINDOWS]


def predict(duty_maps, optics: Optics) -> np.ndarray:
    out = []
    for duty in duty_maps:
        light = backlight(duty, optics)
        h, w = light.shape
        out.append(optics.peak * light[h // 2 - 2 : h // 2 + 2, w // 2 - 2 : w // 2 + 2].mean())
    return np.array(out)


def error(predicted, measured) -> float:
    return float(np.sqrt(np.mean(np.log(predicted / np.array(measured)) ** 2)))


def fit(duty_maps, measured=MEASURED_C75):
    best = None
    for sigma, tail, tail_sigma in product((0.6, 0.8, 1.0, 1.2, 1.4, 1.6),
                                           (0.0, 0.2, 0.4, 0.6, 0.8), (2.0, 3.0, 4.0, 6.0)):
        unit = predict(duty_maps, Optics(sigma, tail, tail_sigma, peak=1.0))
        peak = float(np.exp(np.mean(np.log(np.array(measured) / unit))))
        e = error(unit * peak, measured)
        if best is None or e < best[0]:
            best = e, sigma, tail, tail_sigma, peak
    return best


def main():
    maps = duties(firmware.load())
    print("window %      ", WINDOWS)
    print("measured c75  ", MEASURED_C75)
    print("default optics", np.rint(predict(maps, Optics())).astype(int),
          f"rms log error {error(predict(maps, Optics()), MEASURED_C75):.2f}")
    e, sigma, tail, tail_sigma, peak = fit(maps)
    o = Optics(sigma, tail, tail_sigma, peak=peak)
    print("best fit      ", np.rint(predict(maps, o)).astype(int),
          f"rms log error {e:.2f}; sigma {sigma}, tail {tail} x {tail_sigma}, peak {peak:.0f}")
    print("FITTED        ", np.rint(predict(maps, FITTED)).astype(int),
          f"rms log error {error(predict(maps, FITTED), MEASURED_C75):.2f}")


if __name__ == "__main__":
    main()
