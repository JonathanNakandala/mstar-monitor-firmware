"""Reference glyphs for the Unicode discovery of the KTC / GP27U glyph store (`cjkdiscover`). Needs Pillow and numpy.

Two kinds of reference, both used locally for matching only (no font data is kept, only the derived mapping):

* outline fonts installed on the machine (macOS system CJK, Latin and Cyrillic fonts), rendered large and reduced to a
  16x16 feature grid, for every character of a candidate set (GB 2312, Big5, KS X 1001, JIS X 0208, kana, punctuation,
  Latin, Cyrillic) that the face really has (a face's `.notdef` picture is detected and skipped);
* the image's own tNoF fonts (Unicode keyed bitmaps: the Dell 0112 / 0122, the KTC 18x18 fonts), reduced the same way.

The feature of a glyph is its ink box cropped, reduced to 16x16, blurred, mean-centred and normalised, plus the box aspect
ratio. Both sides use the same function, so a 12x18 glyph and a 64 px outline compare on equal terms.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

GRID = 16
SIGMA = 1.0
RENDER = 64
FACES = (  # (path, ttc index); faces that are absent are skipped
    ("/Library/Fonts/Arial Unicode.ttf", 0), ("/System/Library/Fonts/Hiragino Sans GB.ttc", 0),
    ("/System/Library/Fonts/STHeiti Light.ttc", 0), ("/System/Library/Fonts/Supplemental/Songti.ttc", 0),
    ("/System/Library/Fonts/Supplemental/AppleGothic.ttf", 0), ("/System/Library/Fonts/Supplemental/AppleMyungjo.ttf", 0),
    ("/System/Library/Fonts/AppleSDGothicNeo.ttc", 0), ("/System/Library/Fonts/Helvetica.ttc", 0),
    ("/System/Library/Fonts/Supplemental/Arial.ttf", 0),
)


def _decode_set(enc: str, leads: range) -> set[int]:
    out: set[int] = set()
    for a in leads:
        for b in range(0x40, 0xFF):
            try:
                c = bytes([a, b]).decode(enc)
            except UnicodeDecodeError:
                continue
            if len(c) == 1:
                out.add(ord(c))
    return out


def charsets() -> dict[str, set[int]]:
    """Candidate characters by script and commonness (from the stdlib legacy codecs; level 1 = the common characters)."""
    kana = set(range(0x3041, 0x3100)) | set(range(0xFF61, 0xFF9F))
    punct = set(range(0x3000, 0x3040)) | set(range(0xFF01, 0xFF5F)) | set(range(0x2010, 0x2060)) | set(range(0x2190, 0x2200)) | set(range(0x25A0, 0x2600))
    latin = (set(range(0x21, 0x250)) | set(range(0x1E00, 0x1F00))) - set(range(0x7F, 0xA0))
    cyr = set(range(0x400, 0x500))
    ks = _decode_set("euc_kr", range(0xA1, 0xFE))
    return {"gb1": _decode_set("gb2312", range(0xB0, 0xD8)), "gb": _decode_set("gb2312", range(0xA1, 0xF8)),
            "jis1": _decode_set("shift_jis", range(0x81, 0x99)), "jis": _decode_set("shift_jis", range(0x81, 0xF0)),
            "big5": _decode_set("big5", range(0xA1, 0xFA)), "hangul": {c for c in ks if 0xAC00 <= c < 0xD7B0},
            "hanja_ks": {c for c in ks if 0x4E00 <= c < 0xA000}, "kana": kana, "punct": punct, "latin": latin, "cyrillic": cyr}


def feature(a: np.ndarray) -> tuple[np.ndarray, float, tuple[int, int]] | None:
    """(unit vector of 256, aspect w/h, (h, w) of the ink box) of a 2-D ink array in 0..1; None when it has no ink."""
    ys, xs = np.nonzero(a > 0.5)
    if len(ys) == 0:
        return None
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    im = Image.fromarray((a[y0:y1, x0:x1] * 255).astype(np.uint8))
    im = im.resize((GRID, GRID), Image.BOX if max(y1 - y0, x1 - x0) > GRID else Image.BILINEAR).filter(ImageFilter.GaussianBlur(SIGMA))
    v = np.asarray(im, np.float32).ravel() / 255
    v = v - v.mean()
    return v / (np.linalg.norm(v) + 1e-6), float((x1 - x0) / (y1 - y0)), (int(y1 - y0), int(x1 - x0))


@dataclass
class Pool:
    vecs: list[np.ndarray] = field(default_factory=list)
    cps: list[int] = field(default_factory=list)
    asp: list[float] = field(default_factory=list)
    face: list[str] = field(default_factory=list)
    faces_used: list[str] = field(default_factory=list)

    def add(self, cp: int, f, face: str) -> None:
        self.vecs.append(f[0]); self.cps.append(cp); self.asp.append(f[1]); self.face.append(face)  # noqa: E702

    def arrays(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        return np.array(self.vecs, np.float32), np.array(self.cps), np.array(self.asp)


def render_face(pool: Pool, path: str, index: int, chars: list[int]) -> bool:
    if not os.path.exists(path):
        return False
    ft = ImageFont.truetype(path, RENDER, index=index)
    box = (RENDER * 2, RENDER * 2)
    blank = Image.new("L", box, 0)
    ImageDraw.Draw(blank).text((RENDER // 2, RENDER // 4), "͸", font=ft, fill=255)  # unassigned: the .notdef picture
    nd = blank.tobytes()
    name = f"{os.path.basename(path)}#{index}"
    for cp in chars:
        im = Image.new("L", box, 0)
        try:
            ImageDraw.Draw(im).text((RENDER // 2, RENDER // 4), chr(cp), font=ft, fill=255)
        except Exception:  # layout failures on odd code points
            continue
        if im.tobytes() == nd:
            continue
        f = feature(np.asarray(im, np.float32) / 255)
        if f is not None:
            pool.add(cp, f, name)
    pool.faces_used.append(name)
    return True


def render_tnof(pool: Pool, font, name: str) -> None:
    """Add the Unicode-keyed glyphs of a tNoF font (bitmap reference)."""
    from mstarfw.formats.fontformats import code_map

    top = (1 << font.bpp) - 1
    for cp, gi in code_map(font).items():
        if cp < 0x21:
            continue
        f = feature(np.array(font.glyph_pixels(gi), np.float32) / top)
        if f is not None:
            pool.add(cp, f, name)
    pool.faces_used.append(name)


def build_pool(chars: set[int], tnof: dict[str, object] | None = None) -> Pool:
    pool = Pool()
    order = sorted(chars)
    for path, idx in FACES:
        render_face(pool, path, idx, order)
    for name, font in (tnof or {}).items():
        render_tnof(pool, font, name)
    return pool
