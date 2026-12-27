"""CIE XYZ, Lab and delta E 2000."""

import numpy as np

D65 = (0.3127, 0.3290)
REC2020 = ((0.708, 0.292), (0.170, 0.797), (0.131, 0.046))


def xyz_of(xy, y: float = 1.0) -> np.ndarray:
    x, cy = xy
    return np.array([x / cy, 1.0, (1 - x - cy) / cy]) * y


def rgb_to_xyz(primaries, white) -> np.ndarray:
    """Matrix from linear RGB to XYZ with white Y = 1."""
    columns = np.array([xyz_of(p) for p in primaries]).T
    return columns * np.linalg.solve(columns, xyz_of(white))


def lab(xyz, white_xyz) -> np.ndarray:
    t = np.asarray(xyz, dtype=float) / white_xyz
    f = np.where(t > (6 / 29) ** 3, np.cbrt(np.maximum(t, 0)), t / (3 * (6 / 29) ** 2) + 4 / 29)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]),
                     200 * (f[..., 1] - f[..., 2])], axis=-1)


def delta_e_2000(lab1, lab2) -> np.ndarray:
    l1, a1, b1 = np.moveaxis(np.asarray(lab1, dtype=float), -1, 0)
    l2, a2, b2 = np.moveaxis(np.asarray(lab2, dtype=float), -1, 0)
    cbar = (np.hypot(a1, b1) + np.hypot(a2, b2)) / 2
    g = 0.5 * (1 - np.sqrt(cbar**7 / (cbar**7 + 25**7)))
    a1, a2 = a1 * (1 + g), a2 * (1 + g)
    c1, c2 = np.hypot(a1, b1), np.hypot(a2, b2)
    h1, h2 = np.degrees(np.arctan2(b1, a1)) % 360, np.degrees(np.arctan2(b2, a2)) % 360
    dh = h2 - h1
    dh = np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh))
    dh = np.where(c1 * c2 == 0, 0, dh)
    d_h = 2 * np.sqrt(c1 * c2) * np.sin(np.radians(dh / 2))
    l_m, c_m = (l1 + l2) / 2, (c1 + c2) / 2
    h_sum = h1 + h2
    h_m = np.where(np.abs(h1 - h2) <= 180, h_sum / 2,
                   np.where(h_sum < 360, (h_sum + 360) / 2, (h_sum - 360) / 2))
    h_m = np.where(c1 * c2 == 0, h_sum, h_m)
    t = (1 - 0.17 * np.cos(np.radians(h_m - 30)) + 0.24 * np.cos(np.radians(2 * h_m))
         + 0.32 * np.cos(np.radians(3 * h_m + 6)) - 0.2 * np.cos(np.radians(4 * h_m - 63)))
    s_l = 1 + 0.015 * (l_m - 50) ** 2 / np.sqrt(20 + (l_m - 50) ** 2)
    s_c = 1 + 0.045 * c_m
    s_h = 1 + 0.015 * c_m * t
    r_t = (-2 * np.sqrt(c_m**7 / (c_m**7 + 25**7))
           * np.sin(np.radians(60 * np.exp(-(((h_m - 275) / 25) ** 2)))))
    dc, dl = (c2 - c1) / s_c, (l2 - l1) / s_l
    d_h = d_h / s_h
    return np.sqrt(dl**2 + dc**2 + d_h**2 + r_t * dc * d_h)
