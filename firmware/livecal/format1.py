"""The parts of one HDR mode's calibration data: its settings, matrix and packed table, and its curve.

`format2.py` puts them together. A mode's values, all optional:
  "matrix"     nine whole numbers, 1024 = 1.0
  "table_hex"  the 960 packed bytes of the final tables (hex)
  "contrast"   0..100, default 75
  "blend"      0..256, default 0: a zone aims at average + blend/256 x (maximum - average)
  "tone_peak"  0 (default: Normal's own table) or 100..10000 cd/m2: BT.2390 roll-off to that peak
  "curve"      65 values 0..65280: the PQ signal to hand on, for signals evenly spaced over 0..1
  "clip_nits"  hard clip, 100..10000, default none
A matrix or table that is left out stays the one from the factory.
"""

import struct

HAS_MATRIX, HAS_TABLE = 1, 2
TABLE_BYTES = 960
CURVE_POINTS, UNIT = 65, 0xFF00
CURVE_KEYS = {"curve", "clip_nits"}


def choice(spec: dict) -> bytes:
    unknown = set(spec) - {"matrix", "table_hex", "contrast", "blend", "tone_peak"} - CURVE_KEYS
    if unknown:
        raise ValueError(f"unknown keys: {sorted(unknown)}")
    matrix, table = spec.get("matrix"), bytes.fromhex(spec.get("table_hex", ""))
    contrast, blend, peak = spec.get("contrast", 75), spec.get("blend", 0), spec.get("tone_peak", 0)
    if not 0 <= contrast <= 100 or not 0 <= blend <= 256 or not (peak == 0 or 100 <= peak <= 10000):
        raise ValueError("contrast 0..100, blend 0..256, tone_peak 0 or 100..10000")
    if matrix is not None and (len(matrix) != 9 or not all(-4095 <= v <= 4095 for v in matrix)):
        raise ValueError("matrix: nine Q10 values in -4095..4095")
    if table and len(table) != TABLE_BYTES:
        raise ValueError(f"table: {TABLE_BYTES} bytes")
    flags = (HAS_MATRIX if matrix is not None else 0) | (HAS_TABLE if table else 0)
    return struct.pack("<4H9hH", flags, contrast, blend, peak, *(matrix or [0] * 9), 0) + (table or bytes(TABLE_BYTES))


def curve_of(values: list[int]) -> bytes:
    """A curve as the firmware takes it: 65 rising values within the signal range."""
    if len(values) != CURVE_POINTS or not all(0 <= v <= UNIT for v in values) or values != sorted(values):
        raise ValueError(f"a curve is {CURVE_POINTS} rising values in 0..{UNIT}")
    return struct.pack(f"<{CURVE_POINTS}H", *values)


def mode_curve(spec: dict) -> bytes:
    """A choice's curve and clip: 136 bytes, as the monitor's code reads them."""
    curve, clip = spec.get("curve"), spec.get("clip_nits", 0)
    if not (clip == 0 or 100 <= clip <= 10000):
        raise ValueError("clip_nits: 100..10000")
    packed = curve_of(curve) if curve else bytes(2 * CURVE_POINTS)
    return struct.pack("<HH", 1 if curve else 0, clip) + packed + bytes(2)
