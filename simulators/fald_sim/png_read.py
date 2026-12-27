"""The PNG parts of `pictures.py`: chunks, 16-bit pixels, and what the file says about its colour."""

import struct
import zlib

import numpy as np
from PIL import Image


class PictureError(ValueError):
    """The file cannot be read faithfully; the message says why and what to do."""


def _png_chunks(data: bytes):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise PictureError("not a PNG file")
    at = 8
    while at + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[at : at + 8])
        if at + 12 + length > len(data):
            raise PictureError("the PNG file is cut off or broken")
        yield kind, data[at + 8 : at + 8 + length]
        if kind == b"IEND":
            return
        at += 12 + length
    raise PictureError("the PNG file is cut off or broken (no end chunk)")


def _png16(chunks: list, width: int, height: int, colour: int) -> np.ndarray:
    """(height, width, channels) uint16 from the IDAT chunks of a non-interlaced 16-bit PNG."""
    channels = {0: 1, 2: 3, 4: 2, 6: 4}[colour]
    need = height * (1 + width * channels * 2)
    stream = b"".join(body for kind, body in chunks if kind == b"IDAT")
    inflater = zlib.decompressobj()
    raw = inflater.decompress(stream, need + 1)
    if len(raw) != need or not inflater.eof:
        raise PictureError("the PNG pixel data is cut off or does not match its size")

    def unfilter(mode: str, rawmode: str) -> np.ndarray:
        return np.asarray(Image.frombytes(mode, (width, height), stream, "zip", rawmode))

    if channels <= 2:  # 2 or 4 bytes a pixel: read the bytes as they are
        mode = "LA" if channels == 1 else "RGBA"
        pairs = unfilter(mode, mode).reshape(height, width, channels, 2)
        return (pairs[..., 0].astype(np.uint16) << 8) | pairs[..., 1]
    mode = "RGB" if channels == 3 else "RGBA"
    out = unfilter(mode, f"{mode};16B").astype(np.uint16) << 8
    out |= unfilter(mode, f"{mode};16L")  # the second byte of each big-endian sample
    return out


def _png_colour_chunks(chunks: dict, transfer: str, ignore: bool, notes: list, primaries: int) -> int:
    """Check what the PNG says about its colour against how the user asked to read it."""
    if b"cICP" in chunks and len(chunks[b"cICP"]) >= 2:
        prim, curve = chunks[b"cICP"][0], chunks[b"cICP"][1]
        notes.append(f"the file is tagged cICP primaries {prim}, transfer {curve}")
        if curve == 18:
            raise PictureError("the file is HLG, which is not handled; convert it to BT.2020 PQ or sRGB")
        if curve == 16 and transfer != "pq":
            raise PictureError("the file says it is PQ; add --transfer pq")
        if curve != 16 and transfer == "pq" and not ignore:
            raise PictureError(f"--transfer pq, but the file says transfer {curve}; drop the option, or add "
                               "--ignore-profile to force it")
        if prim not in (1, 9) and not ignore:
            raise PictureError(f"colour primaries {prim} are not handled (only BT.709 and BT.2020)")
        return prim if prim in (1, 9) else primaries
    gamma = chunks.get(b"gAMA")
    if transfer == "srgb" and gamma and b"sRGB" not in chunks and b"iCCP" not in chunks:
        value = struct.unpack(">I", gamma)[0] / 100000
        if abs(value - 1 / 2.2) > 0.01:
            if not ignore:
                raise PictureError(f"the file declares gamma {value:.3f}, not sRGB; save it as sRGB, or add "
                                   "--ignore-profile to read it as sRGB")
            notes.append(f"declared gamma {value:.3f} IGNORED (--ignore-profile)")
    return primaries
