"""Load a user's picture as linear light on the 3840 x 2160 canvas of the simulator.

PNG and JPEG. The result is three (or one, for grey) float32 arrays in cd/m2 with BT.709 / sRGB primaries, and a list
of sentences that say how the file was read. Nothing is guessed silently: whatever is not handled is an error or a
printed note. No third-party code beyond Pillow and NumPy; 16-bit colour PNGs are unfiltered with Pillow's zlib
decoder, because Pillow itself would cut them to 8 bits.
"""

import io
import re
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from .layout import PANEL_H, PANEL_W
from .png_read import PictureError, _png16, _png_chunks, _png_colour_chunks

MAX_FILE_BYTES = 200 * 1024 * 1024
MAX_SIDE, MAX_PIXELS = 16384, 40_000_000
SDR_WHITE = 203.0  # cd/m2: the reference white of ITU-R BT.2408, a usual SDR white inside an HDR picture
MAX_SEQUENCE = 300
SUFFIXES = (".png", ".jpg", ".jpeg")
# BT.2020 to BT.709 primaries, linear light
TO_709 = ((1.6605, -0.5876, -0.0728), (-0.1246, 1.1329, -0.0083), (-0.0182, -0.1006, 1.1187))


@dataclass
class Picture:
    light: list  # 1 (grey) or 3 (R, G, B) float32 arrays of 2160 x 3840, cd/m2
    notes: list  # how the file was read
    white: float  # cd/m2 of the source's white: SDR white, or for PQ the brightest value in the picture


def _check_size(width: int, height: int) -> None:
    if not (1 <= width <= MAX_SIDE and 1 <= height <= MAX_SIDE and width * height <= MAX_PIXELS):
        raise PictureError(f"the picture is {width} x {height}; at most {MAX_SIDE} a side and "
                           f"{MAX_PIXELS // 1_000_000} million pixels")


def _convert_icc(img: Image.Image, icc: bytes, notes: list, ignore: bool) -> Image.Image:
    """Turn an 8-bit picture with an embedded colour profile into sRGB."""
    if ignore:
        notes.append("embedded colour profile IGNORED (--ignore-profile): the numbers are read as sRGB")
        return img
    try:
        from PIL import ImageCms

        source = ImageCms.ImageCmsProfile(io.BytesIO(icc))
        name = ImageCms.getProfileDescription(source).strip()
        mode = "RGBA" if "A" in img.getbands() else "RGB"
        if img.mode in ("L", "LA"):
            raise PictureError(f"grey picture with the colour profile '{name}': not handled; use --ignore-profile")
        out = ImageCms.profileToProfile(img.convert(mode), source, ImageCms.createProfile("sRGB"), outputMode=mode)
    except PictureError:
        raise
    except Exception as exc:  # no littlecms in this Pillow, or a profile it cannot use
        raise PictureError(f"the embedded colour profile cannot be converted ({exc}); use --ignore-profile "
                           "to read the numbers as sRGB") from exc
    notes.append(f"embedded colour profile '{name}' converted to sRGB")
    return out


def _gain_map(data: bytes) -> bool:
    return any(mark in data for mark in (b"hdrgm:", b"HDRGainMap", b"urn:iso:std:iso:ts:21496"))


def _decode(path: Path, transfer: str, ignore: bool, notes: list) -> tuple:
    """(samples (h, w, c) uint8 or uint16 with c = 1, 2, 3 or 4; primaries 9 or 1)."""
    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise PictureError(f"{path.name} is {size // 2**20} MiB; at most {MAX_FILE_BYTES // 2**20}")
    data = path.read_bytes()
    try:
        img = Image.open(io.BytesIO(data))
        kind = img.format
        if kind == "MPO":
            kind = "JPEG"
        if kind not in ("PNG", "JPEG"):
            raise PictureError(f"{path.name} is {kind or 'not a known picture'}; only PNG and JPEG are read")
        _check_size(*img.size)
        primaries = 9 if transfer == "pq" else 1
        chunks, depth, colour = [], 8, None
        if kind == "PNG":
            chunks = list(_png_chunks(data))
            head = dict(chunks).get(b"IHDR", b"")
            width, height, depth, colour, _, _, interlace = struct.unpack(">IIBBBBB", head)
            _check_size(width, height)
            primaries = _png_colour_chunks(dict(chunks), transfer, ignore, notes, primaries)
        if transfer == "pq" and kind != "PNG":
            raise PictureError("--transfer pq needs a PNG (16-bit, BT.2020 PQ); a JPEG is read as sRGB")
        if _gain_map(data):
            notes.append("the file holds an HDR gain map, which is NOT applied: only the ordinary SDR base picture "
                         "is read")
        icc = img.info.get("icc_profile")
        if depth == 16:
            if icc and not ignore:
                raise PictureError("16-bit picture with an embedded colour profile: not handled; use "
                                   "--ignore-profile to read the numbers as they are")
            if icc:
                notes.append("embedded colour profile IGNORED (--ignore-profile)")
            if interlace:
                raise PictureError("interlaced 16-bit PNG is not handled; save it without interlacing")
            if b"tRNS" in dict(chunks):
                notes.append("the single transparent colour of this 16-bit PNG is ignored")
            samples = _png16(chunks, width, height, colour)
        else:
            if kind == "JPEG" and img.mode == "CMYK":
                raise PictureError("CMYK JPEG is not handled; convert it to RGB")
            turned = ImageOps.exif_transpose(img)
            if turned.size != img.size or img.getexif().get(0x0112, 1) not in (0, 1):
                notes.append("turned upright as its EXIF orientation says")
            img = turned
            if img.mode in ("P", "1"):
                img = img.convert("RGBA" if "transparency" in img.info else "RGB")
            elif "transparency" in img.info and img.mode in ("L", "RGB"):
                img = img.convert("LA" if img.mode == "L" else "RGBA")
            if icc:
                img = _convert_icc(img, icc, notes, ignore)
            if img.mode not in ("L", "LA", "RGB", "RGBA"):
                raise PictureError(f"picture mode {img.mode} is not handled; save it as 8-bit RGB or grey")
            samples = np.asarray(img)
        if samples.ndim == 2:
            samples = samples[..., None]
    except PictureError:
        raise
    except Exception as exc:  # Pillow, zlib and struct each raise their own kinds for a broken file
        raise PictureError(f"{path.name} cannot be read, it looks broken: {type(exc).__name__}: {exc}") from exc
    bits = 16 if samples.dtype == np.uint16 else 8
    layout = {1: "grey", 2: "grey with alpha", 3: "RGB", 4: "RGB with alpha"}[samples.shape[2]]
    notes.insert(0, f"{path.name}: {samples.shape[1]} x {samples.shape[0]} {kind}, {bits}-bit {layout}")
    return samples, primaries


def _to_linear(transfer: str, bits: int, white: float) -> np.ndarray:
    """Code value to cd/m2, as a table."""
    v = np.arange(2**bits, dtype=np.float64) / (2**bits - 1)
    if transfer == "pq":  # SMPTE ST 2084
        m1, m2 = 2610 / 16384, 2523 / 4096 * 128
        c1, c2, c3 = 3424 / 4096, 2413 / 4096 * 32, 2392 / 4096 * 32
        p = v ** (1 / m2)
        return (10000 * (np.maximum(p - c1, 0) / (c2 - c3 * p)) ** (1 / m1)).astype(np.float32)
    lin = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
    return (white * lin).astype(np.float32)


def _placement(width: int, height: int, fit: str) -> tuple:
    """(scaled width, scaled height) of the whole picture on the canvas."""
    pick = min if fit == "fit" else max
    scale = pick(PANEL_W / width, PANEL_H / height)
    return max(1, round(width * scale)), max(1, round(height * scale))


def _place(channel: np.ndarray, size: tuple, fit: str) -> np.ndarray:
    """Resize one linear channel and centre it on the black canvas (cropping for `fill`)."""
    height, width = channel.shape
    sw, sh = size
    box = None
    if fit == "fill":  # cut the source first, so a long thin picture is never scaled up whole
        cw, ch = width * PANEL_W / sw, height * PANEL_H / sh
        box = ((width - cw) / 2, (height - ch) / 2, (width + cw) / 2, (height + ch) / 2)
        sw, sh = PANEL_W, PANEL_H
    how = Image.Resampling.BOX if sw < width or sh < height else Image.Resampling.BILINEAR
    scaled = np.asarray(Image.fromarray(channel).resize((sw, sh), how, box=box))
    canvas = np.zeros((PANEL_H, PANEL_W), np.float32)
    x, y = (PANEL_W - sw) // 2, (PANEL_H - sh) // 2
    canvas[y : y + sh, x : x + sw] = scaled
    return canvas


def load(path, transfer: str = "srgb", white: float = SDR_WHITE, fit: str = "fit",
         ignore_profile: bool = False) -> Picture:
    """Read one picture. `transfer`: "srgb" (SDR, white at `white` cd/m2) or "pq" (BT.2020 PQ, absolute)."""
    path = Path(path)
    if transfer not in ("srgb", "pq") or fit not in ("fit", "fill"):
        raise PictureError("transfer is srgb or pq, fit is fit or fill")
    if not path.is_file():
        raise PictureError(f"no such file: {path}")
    if not 1 <= white <= 10000:
        raise PictureError("the SDR white is 1 to 10000 cd/m2")
    notes: list = []
    samples, primaries = _decode(path, transfer, ignore_profile, notes)
    bits = 16 if samples.dtype == np.uint16 else 8
    table = _to_linear(transfer, bits, white)
    if transfer == "pq":
        notes.append("read as BT.2020 PQ: every value is an absolute brightness" + (
            "" if bits == 16 else " (8-bit PQ: expect banding in dark parts)"))
    else:
        notes.append(f"read as sRGB (SDR), white at {white:g} cd/m2")
    count = samples.shape[2]
    alpha = samples[..., -1] if count in (2, 4) else None
    if alpha is not None:
        if (alpha == 2**bits - 1).all():
            alpha = None
        else:
            notes.append("transparent parts put over black")
    height, width = samples.shape[:2]
    size = _placement(width, height, fit)
    light = []
    for c in range(3 if count >= 3 else 1):
        channel = table[samples[..., c]]
        if alpha is not None:
            channel *= alpha.astype(np.float32) / (2**bits - 1)
        light.append(_place(channel, size, fit))
    if fit == "fit":
        bars = (PANEL_W - size[0], PANEL_H - size[1])
        notes.append(f"scaled to {size[0]} x {size[1]} and centred on 3840 x 2160" + (
            f", black bars of {bars[0]} px across and {bars[1]} px down in total" if any(bars) else ""))
    else:
        notes.append(f"scaled to fill 3840 x 2160 and cropped (the whole picture would be {size[0]} x {size[1]})")
    if len(light) == 3 and primaries == 9:
        r, g, b = light
        out = [TO_709[i][0] * r + TO_709[i][1] * g + TO_709[i][2] * b for i in range(3)]
        outside = np.minimum(np.minimum(out[0], out[1]), out[2]) < -0.5
        light = [np.maximum(o, 0).astype(np.float32) for o in out]
        notes.append(f"BT.2020 converted to BT.709 colours; {outside.mean():.1%} of pixels were outside and clipped")
    top = white if transfer == "srgb" else float(max(c.max() for c in light))
    return Picture(light, notes, top)


def sequence_files(path) -> list:
    """The pictures of a folder, or of a numbered pattern such as `frames/f_*.png`, in number order."""
    path = Path(path)
    if path.is_file():
        return [path]
    if path.is_dir():
        files = [p for p in path.iterdir() if p.suffix.lower() in SUFFIXES and not p.name.startswith(".")]
    elif any(c in path.name for c in "*?["):
        files = [p for p in path.parent.glob(path.name) if p.suffix.lower() in SUFFIXES]
    else:
        raise PictureError(f"no such file or folder: {path}")
    if not files:
        raise PictureError(f"no PNG or JPEG files in {path}")
    if len(files) > MAX_SEQUENCE:
        raise PictureError(f"{len(files)} pictures; a sequence is at most {MAX_SEQUENCE}")
    return sorted(files, key=lambda p: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", p.name)])
