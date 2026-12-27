"""The output pictures of `picture.py`."""

import numpy as np
from PIL import Image, ImageDraw

from .layout import Layout
from .optics import SCALE

TILE = (480, 270)
SHADOW_WHITE = 2.0  # cd/m2 shown as white in the dark-parts picture


def encode(nits: np.ndarray, white: float) -> np.ndarray:
    return np.rint(np.clip(nits / white, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)


def image_of(channels: list, white: float) -> Image.Image:
    planes = [encode(c, white) for c in channels]
    return Image.fromarray(planes[0] if len(planes) == 1 else np.dstack(planes)).convert("RGB")


def zone_picture(duty: np.ndarray, layout: Layout) -> Image.Image:
    """Each zone as a rectangle, brightness for its LED level, with thin borders when there is room."""
    level = encode((duty >> 4).astype(np.float32), 100.0)
    xs, ys = (np.array(e) // SCALE for e in (layout.x_edges, layout.y_edges))
    out = np.repeat(np.repeat(level, np.diff(ys), axis=0), np.diff(xs), axis=1)
    image = Image.fromarray(out).convert("RGB")
    if layout.cols <= 64 and layout.rows <= 36:
        draw = ImageDraw.Draw(image)
        for x in xs[1:-1]:
            draw.line((int(x), 0, int(x), image.height), fill=(60, 30, 90))
        for y in ys[1:-1]:
            draw.line((0, int(y), image.width, int(y)), fill=(60, 30, 90))
    return image


def tile(image: Image.Image, label: str) -> Image.Image:
    out = image.resize(TILE, Image.Resampling.BOX)
    draw = ImageDraw.Draw(out)
    draw.rectangle((0, 0, TILE[0], 13), fill=(40, 0, 60))
    draw.text((3, 1), label, fill=(255, 220, 90))
    return out


def sheet(rows: list) -> Image.Image:
    gap = 4
    width = max(len(r) for r in rows)
    out = Image.new("RGB", (width * (TILE[0] + gap) - gap, len(rows) * (TILE[1] + gap) - gap), (90, 0, 90))
    for y, row in enumerate(rows):
        for x, item in enumerate(row):
            out.paste(item, (x * (TILE[0] + gap), y * (TILE[1] + gap)))
    return out
