"""Synthetic firmware-shaped inputs for tests and examples. No vendor bytes: every byte is generated here.

`build_image` makes an image with the layout of the Dell flash image and of the Dough packages
(descriptor 0x10000, prefix 0x30080, table at prefix+0x2000, packed partitions, CRC-32 trailer). The Dough shape was
checked against the 13 real MStar Dough images: same descriptor and prefix, a gap of 1 to 7 bytes after
the application, no bytes after the trailer CRC, a raw 0x10F partition, compressed 0817/0827 and tight-stride fonts.
`build_dough_like` builds that shape.
"""

from __future__ import annotations

import random
import struct

from mstarfw.core import containers
from mstarfw.core.checksums import crc32_boot
from mstarfw.codecs import deflate
from mstarfw.codecs.resources import BYTES_PER_PIXEL, Bitmap, BitmapContainer, Font, StringContainer


def make_bitmaps(sizes=((8, 6, 1), (5, 5, 4), (7, 3, 2), (4, 4, 3)), align=8, seed=1) -> bytes:
    rnd = random.Random(seed)
    bms = [Bitmap(w, h, f, bytes(rnd.randrange(256) for _ in range(w * h * BYTES_PER_PIXEL[f]))) for w, h, f in sizes]
    return BitmapContainer(b"MST\0" + bytes(0x3C), bms, align).serialise()


def make_strings(languages=2, count=5, seed=2) -> bytes:
    rnd = random.Random(seed)
    langs = [[("".join(chr(rnd.randrange(0x41, 0x5A)) for _ in range(rnd.randrange(1, 8))) + "\0").encode("utf-16le")
              for _ in range(count)] for _ in range(languages)]
    gap = struct.pack(">3I", 0, 0, 0)
    return StringContainer(b"MST\0" + bytes(60), gap, 0, langs).serialise()


def make_font(glyphs=6, seed=3) -> bytes:
    rnd = random.Random(seed)
    n, gb = glyphs, 256
    header = (0x466F4E74, 2, n, 32, 32, 1, 0, 0, 0, 1, gb, 0, 0)
    f = Font(header, bytes(0x80 - 0x34), [(0, 32, 0, 32)] * n, [(0x41, 0x41 + n - 1, 0)],
             [bytes(rnd.randrange(256) for _ in range(gb)) for _ in range(n)])
    return f.serialise()


def make_tight_font(glyphs=6, seed=4) -> bytes:
    """A tNoF font as in Dough 0112 and the LG fonts: header field 6 is 1, glyphs are stored at the tight stride
    (18 rows x 3 bytes = 54) while the header says 56, and the last glyph is short."""
    rnd = random.Random(seed)
    n, stride = glyphs, 54
    header = (0x466F4E74, 1, n, 18, 18, 1, 1, 0, 0, 1, 56, 0, 0)
    gl = [bytes(rnd.randrange(256) for _ in range(stride)) for _ in range(n)]
    gl[-1] = gl[-1][:-9]
    f = Font(header, bytes(0x80 - 0x34), [(0, 8, 0, 18)] * n, [(0x41, 0x41 + n - 1, 0)], gl, b"", stride)
    return f.serialise()


def _compressible(n: int, seed: int) -> bytes:
    rnd = random.Random(seed)
    words = [bytes(rnd.randrange(256) for _ in range(rnd.randrange(2, 9))) for _ in range(40)]
    out = bytearray()
    while len(out) < n:
        out += rnd.choice(words)
    return bytes(out[:n])


def build_image(partitions: dict[int, bytes] | None = None, *, app_size=6000, secret=b"SECRET-PM-CODE", signature: bool = False,
                raw_partitions: dict[int, bytes] | None = None, gap: int = 4, tail: int = 64, app: bytes | None = None,
                load: int = containers.LOAD_ADDRESS) -> bytes:
    """An image. `partitions` maps id -> decoded content (compressed partitions); `raw_partitions` id -> stored bytes
    (flags 0, placed before d000); 0109 and d000 are always added. `gap` bytes sit after the application, `tail`
    zero bytes after the trailer CRC (the real Dough images have 1 to 7 and 0). `app` replaces the made-up application;
    `load` is the load address in the descriptor."""
    if partitions is None:
        partitions = {0x110: make_font(0), 0x111: make_font(6), 0x810: make_bitmaps(), 0x820: make_strings()}
    prefix, desc_at = 0x30080, 0x10000
    app = _compressible(app_size, 9) if app is None else app
    app_stream = deflate.compress(app, deflate.ZlibParams(9, 8))
    app_start = prefix + 0x3800
    end = app_start + len(app_stream) + 6
    blobs = [(0x109, 0, b"\xa5" * 0x108 + b"SECURE-R2-MARK" + bytes(0x20008 - 0x108 - 14))]
    for ident, content in sorted(partitions.items()):
        blobs.append((ident, 4, containers.build_partition_blob(deflate.compress(content, deflate.ZlibParams(9, 8)), len(content))))
    for ident, raw in sorted((raw_partitions or {}).items()):
        blobs.append((ident, 0, raw))
    blobs.append((0xD000, 0, b"\x55\xaa\xab\xcd\x00\x00\xbb\xb7"))
    first = end + gap
    entries, pos = [], first
    for ident, flags, blob in blobs:
        entries.append((ident, pos, len(blob), flags))
        pos += len(blob)
    trailer_at = pos
    data = bytearray(prefix)
    data[0:4] = bytes.fromhex("c2afe4f5")
    data[0x40:0x40 + len(secret)] = secret
    head = bytearray(0x3800)
    t = 0x2000
    head[t:t + 14] = containers.TABLE_MAGIC + bytes.fromhex("007b0000") + struct.pack(">H", len(entries))
    for i, e in enumerate(entries):
        struct.pack_into(">HIIB", head, t + 14 + 11 * i, *e)
    struct.pack_into(">I", head, t + 14 + 11 * len(entries), 0xF000CCCC)
    head[0x1147:0x114A] = b"\xbe\xad\xde"
    struct.pack_into("<I", head, 0x114A, end - prefix)
    body = bytes(head) + app_stream + struct.pack("<I", len(app)) + b"\0\0"
    struct.pack_into("<12I", data, desc_at, prefix, load, load + end - prefix, end, 0,
                     crc32_boot(body[:end - prefix]), 0, 0, trailer_at, desc_at, 0, 0)
    out = bytearray(data) + body + bytes(gap) + b"".join(b for _, _, b in blobs)
    assert len(out) == trailer_at
    out += crc32_boot(bytes(out)).to_bytes(4, "big")
    if signature:
        out += b"0123456789abcdef" * 16 + bytes(32)
    else:
        out += bytes(tail)
    return bytes(out)


def build_dough_like(seed: int = 6) -> bytes:
    """The shape of a real ES07D03 V108 package: empty fonts 0110/0111/0120/0121, tight-stride fonts 0112/0122,
    compressed opaque 0817/0827, raw 0x10F code, a 5-byte gap and nothing after the trailer CRC."""
    rnd = random.Random(seed)
    empty = Font((0x466F4E74, 2, 0, 32, 32, 1, 1, 128, 128, 0, 256, 128, 0), bytes(0x80 - 0x34), [], [], []).serialise()
    parts = {0x110: empty, 0x111: empty, 0x112: make_tight_font(8), 0x120: empty, 0x121: empty, 0x122: make_tight_font(5, 7),
             0x817: bytes(rnd.randrange(256) for _ in range(300)), 0x827: bytes(rnd.randrange(256) for _ in range(200))}
    return build_image(parts, raw_partitions={0x10F: bytes(rnd.randrange(256) for _ in range(4096))}, gap=5, tail=0)
