"""Comparison pictures: each variant as displayed, and with the dark end stretched."""

import numpy as np
from PIL import Image, ImageDraw

from .metrics import Frame, render
from .optics import Optics

TILE = (384, 216)


def _tile(lum: np.ndarray, white: float, label: str) -> Image.Image:
    grey = (np.clip(lum / white, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)
    img = Image.fromarray(grey).resize(TILE, Image.Resampling.BOX).convert("RGB")
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, TILE[0], 13), fill=(40, 0, 60))
    draw.text((3, 1), label, fill=(255, 220, 90))
    return img


def comparison(pattern: Frame, variants: list, firmware, optics: Optics, path) -> None:
    """Rows: variants. Left: 1200 cd/m2 = white. Right: 2 cd/m2 = white, to show halos."""
    sheet = Image.new("RGB", (TILE[0] * 2 + 4, (TILE[1] + 4) * len(variants)), (90, 0, 90))
    for row, v in enumerate(variants):
        make = v.dimmer(firmware)
        frame = v.host(pattern, make) if v.host else pattern
        lum, _ = render(frame, make().steady(frame)[0], optics, v.comp)
        y = row * (TILE[1] + 4)
        sheet.paste(_tile(lum, 1200, v.name), (0, y))
        sheet.paste(_tile(lum, 2, v.name + "  [shadows: 2 cd/m2 = white]"), (TILE[0] + 4, y))
    sheet.save(path)
