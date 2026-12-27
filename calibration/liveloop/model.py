"""The PQ curve on arrays, and the colour differences: delta E ITP (BT.2124) and delta E 2000."""

import numpy as np
from pq import nits_to_pq, pq_to_nits

from .cie import D65, REC2020, delta_e_2000, lab, rgb_to_xyz, xyz_of

BT2020 = rgb_to_xyz(REC2020, D65)  # linear RGB to XYZ, white Y = 1


def pq_nits(code) -> np.ndarray:
    return np.vectorize(pq_to_nits, otypes=[float])(np.clip(code, 0, 1))


def pq_code(nits) -> np.ndarray:
    return np.vectorize(nits_to_pq, otypes=[float])(np.clip(nits, 0, 10000))


def ictcp(xyz) -> np.ndarray:
    """Absolute XYZ (cd/m2) to ICtCp (BT.2100, PQ)."""
    rgb = np.atleast_2d(xyz) @ np.linalg.inv(BT2020).T
    to_lms = np.array([[1688, 2146, 262], [683, 2951, 462], [99, 390, 3607]]) / 4096
    lms = pq_code(np.maximum(rgb @ to_lms.T, 0))
    to_itp = np.array([[2048, 2048, 0], [6610, -13613, 7003], [17933, -17390, -543]]) / 4096
    return lms @ to_itp.T


def delta_e_itp(measured, wanted) -> np.ndarray:
    d = ictcp(measured) - ictcp(wanted)
    d[:, 1] *= 0.5
    return 720 * np.linalg.norm(d, axis=1)


def delta_e_2000_abs(measured, wanted, peak: float) -> np.ndarray:
    white = xyz_of(D65, peak)
    return np.atleast_1d(delta_e_2000(lab(measured, white), lab(wanted, white)))
