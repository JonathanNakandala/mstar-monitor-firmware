"""The colours that check a calibration, and the verdict on them. Errors are delta E 2000, not the delta E ITP used elsewhere
in this project: the two numbers cannot be compared."""

import numpy as np
from liveloop.cie import delta_e_2000, lab, xyz_of

from .targets import Target, xy_of

# (average, worst grey) that may be saved without --accept-errors, and the tighter pair of --strict.
LIMITS, STRICT_LIMITS = (1.5, 3.0), (1.0, 2.0)


def verification_patches() -> np.ndarray:
    greys = [(v, v, v) for v in (0, 8, 16, 24, 32, 48, 64, 96, 128, 160, 192, 224, 248, 252, 254, 255)]
    colours = [(r, g, b) for r in (0, 128, 255) for g in (0, 128, 255) for b in (0, 128, 255) if not r == g == b]
    soft = [(194, 150, 130), (98, 122, 157), (87, 108, 67), (133, 128, 177), (157, 188, 64), (224, 163, 46), (56, 61, 150),
            (70, 148, 73), (175, 54, 60), (231, 199, 31)]
    return np.array(greys + colours + soft, dtype=float) / 255


def report(patches, xyz, target: Target, luminance: float, panel=None) -> dict:
    """Errors against the target, white point included (reference white = wanted white)."""
    patches, xyz = np.asarray(patches, dtype=float), np.asarray(xyz, dtype=float)
    black = xyz[np.all(patches == 0, axis=1)].mean(axis=0)
    wanted = target.xyz(patches, black, luminance)
    white_ref = xyz_of(target.white, luminance)
    errors = delta_e_2000(lab(xyz, white_ref), lab(wanted, white_ref))
    grey = np.all(patches == patches[:, :1], axis=1)
    white = xyz[np.all(patches == 1, axis=1)].mean(axis=0)
    result = {
        "mean_de2000": float(errors.mean()), "max_de2000": float(errors.max()),
        "grey_max_de2000": float(errors[grey].max()),
        "worst_patch": [round(float(v) * 255) for v in patches[int(np.argmax(errors))]],
        "white_xy": [round(v, 4) for v in xy_of(white)], "white_cdm2": float(white[1]), "black_cdm2": float(black[1]),
        "contrast": float(white[1] / black[1]) if black[1] > 0 else None,
    }
    if panel is not None:
        amounts = panel.amounts(target.xyz(patches, panel.black, luminance))
        inside = np.all((amounts > -0.002) & (amounts < 1.002), axis=1)
        result["patches_outside_panel_gamut"] = int((~inside).sum())
        result["max_de2000_inside_gamut"] = float(errors[inside].max())
    return result


def acceptable(result: dict, strict: bool = False) -> bool:
    mean, grey = STRICT_LIMITS if strict else LIMITS
    return result["mean_de2000"] <= mean and result["grey_max_de2000"] <= grey
