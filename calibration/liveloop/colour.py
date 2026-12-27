"""PQ and ICtCp on whole arrays: the same numbers as model.py, fast enough to sit inside a fit."""

import numpy as np

from .model import BT2020

M1, M2, C1, C2, C3 = 2610 / 16384, 2523 / 32, 3424 / 4096, 2413 / 128, 2392 / 128
TO_2020 = np.linalg.inv(BT2020)
TO_LMS = np.array([[1688, 2146, 262], [683, 2951, 462], [99, 390, 3607]]) / 4096
TO_ITP = np.array([[2048, 2048, 0], [6610, -13613, 7003], [17933, -17390, -543]]) / 4096
ITP = np.array([720.0, 360.0, 720.0])  # ICtCp to delta E ITP: the difference times this, then its length


def pq_nits(code) -> np.ndarray:
    v = np.clip(code, 0, 1) ** (1 / M2)
    return 10000 * (np.maximum(v - C1, 0) / (C2 - C3 * v)) ** (1 / M1)


def pq_code(nits) -> np.ndarray:
    v = (np.clip(nits, 0, 10000) / 10000) ** M1
    return ((C1 + C2 * v) / (1 + C3 * v)) ** M2


def ictcp(xyz) -> np.ndarray:
    lms = pq_code(np.maximum(np.atleast_2d(xyz) @ TO_2020.T @ TO_LMS.T, 0))
    return lms @ TO_ITP.T


def itp(xyz) -> np.ndarray:
    """ICtCp scaled so that the length of a difference is delta E ITP; light below 1e-4 is black."""
    return ictcp(np.maximum(xyz, 1e-4)) * ITP
