"""Display P3 (D65) colours inside a BT.2020 PQ signal, as an HDR source sends them.

Pure functions and the patch list of `measure.py p3`; no hardware.

A P3 colour is linear P3 RGB times a white level in cd/m2. It goes to linear BT.2020 through XYZ
(both D65), then each channel through the PQ curve and to 10 bits. P3 red lies a hair outside
BT.2020 (blue -0.0012 of red); that negative is clipped to 0, which moves the x of pure red by 0.0012 (to 0.6788).
"""

from pq import nits_to_pq, pq_to_nits, quantise

D65 = (0.3127, 0.3290)
P3 = ((0.680, 0.320), (0.265, 0.690), (0.150, 0.060))
BT2020 = ((0.708, 0.292), (0.170, 0.797), (0.131, 0.046))


def xyz_of(xy, big_y=1.0):
    x, y = xy
    return (x / y * big_y, big_y, (1 - x - y) / y * big_y)


def mul(m, v):
    return tuple(sum(a * b for a, b in zip(row, v, strict=True)) for row in m)


def inverse(m):
    (a, b, c), (d, e, f), (g, h, i) = m
    co = ((e * i - f * h, c * h - b * i, b * f - c * e),
          (f * g - d * i, a * i - c * g, c * d - a * f),
          (d * h - e * g, b * g - a * h, a * e - b * d))
    det = a * co[0][0] + b * co[1][0] + c * co[2][0]
    return tuple(tuple(v / det for v in row) for row in co)


def rgb_to_xyz(primaries, white=D65):
    """Matrix from linear RGB to XYZ; (1,1,1) is the white point with Y = 1."""
    columns = tuple(zip(*(xyz_of(p) for p in primaries), strict=True))
    scale = mul(inverse(columns), xyz_of(white))
    return tuple(tuple(v * s for v, s in zip(row, scale, strict=True)) for row in columns)


P3_TO_XYZ = rgb_to_xyz(P3)
BT2020_TO_XYZ = rgb_to_xyz(BT2020)
XYZ_TO_BT2020 = inverse(BT2020_TO_XYZ)


def p3_to_bt2020(linear):
    """Linear P3 RGB to linear BT.2020 RGB (not clipped)."""
    return mul(XYZ_TO_BT2020, mul(P3_TO_XYZ, linear))


def signal(linear_p3, nits):
    """10-bit BT.2020 PQ signal (0..1 per channel) of linear P3 RGB at a white level of `nits`."""
    return tuple(quantise(nits_to_pq(min(max(v * nits, 0.0), 10000.0)))
                 for v in p3_to_bt2020(linear_p3))


def decode(codes, scale=1.0):
    """XYZ (cd/m2) that a BT.2020 PQ signal means, times `scale`."""
    return mul(BT2020_TO_XYZ, tuple(pq_to_nits(c) * scale for c in codes))


def srgb_eotf(v):
    """Display P3 uses the sRGB curve."""
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def patch(label, linear_p3, nits, window=10):
    """A measure.py patch: `code` is the largest channel, `channels` the fractions of it."""
    codes = signal(linear_p3, nits)
    top = max(codes)
    channels = tuple(c / top for c in codes) if top else (1, 1, 1)
    return {"label": label, "code": top, "window": window, "channels": channels}


# The levels are requests to macOS; with SDR white at 201 cd/m2 about twice this is sent.
GREYS = (0, 0.5, 2, 5, 10, 25, 50, 100, 200, 300, 400)
HUES = {"R": (1, 0, 0), "G": (0, 1, 0), "B": (0, 0, 1), "C": (0, 1, 1), "M": (1, 0, 1),
        "Y": (1, 1, 0)}
HUE_LEVELS = {"RGB": (10, 50, 200), "CMY": (50, 200)}
MIX_NITS = 100
MIXED = {  # Display P3 code values, 8 bit
    "skin_light": (224, 172, 145), "skin_mid": (188, 134, 103), "skin_dark": (115, 80, 64),
    "orange": (230, 126, 34), "lemon": (240, 220, 90), "foliage": (90, 122, 58),
    "lime": (150, 210, 60), "teal": (30, 150, 140), "sky": (110, 165, 230),
    "deep_blue": (40, 60, 160), "purple": (120, 60, 150), "pink": (235, 140, 180),
    "crimson": (180, 30, 60), "brown": (120, 70, 35), "pastel_green": (180, 225, 190),
    "pastel_blue": (185, 200, 240), "half_red": (255, 128, 128), "half_green": (128, 255, 128),
}


def series(window=10):
    """The p3 measurement set: greys (white), primaries, secondaries, mixed colours."""
    out = [patch(f"W{n:g}", (1, 1, 1), n, window) for n in GREYS]
    for letters, levels in HUE_LEVELS.items():
        out += [patch(f"{k}{n}", HUES[k], n, window) for n in levels for k in letters]
    out += [patch(name, tuple(srgb_eotf(v / 255) for v in rgb), MIX_NITS, window)
            for name, rgb in MIXED.items()]
    return out
