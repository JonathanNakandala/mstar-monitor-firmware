"""Minimal ICC v4 display profile (matrix/TRC model) from a primaries record plus a gamma table.

Tags: desc, cprt, wtpt, chad, rXYZ, gXYZ, bXYZ, rTRC, gTRC, bTRC. The three TRCs are the same curve (the firmware tables are
per-channel-identical). A 'curv' with n entries is sampled, not parametric, so a firmware table survives unchanged.
"""

from __future__ import annotations

import struct

from .. import references as ref
from ..model import Curve1D, Primaries
from .cube import resample

_DATE = (2026, 12, 17, 0, 0, 0)  # fixed: the same input gives the same bytes


def _s15(v: float) -> bytes:
    return struct.pack(">i", round(v * 65536))


def _xyz_tag(v: tuple[float, float, float]) -> bytes:
    return b"XYZ \0\0\0\0" + b"".join(_s15(x) for x in v)


def _mluc(text: str) -> bytes:
    s = text.encode("utf-16-be")
    return b"mluc\0\0\0\0" + struct.pack(">II", 1, 12) + b"enUS" + struct.pack(">II", len(s), 28) + s


def _curv(vals: list[float]) -> bytes:
    return b"curv\0\0\0\0" + struct.pack(">I", len(vals)) + b"".join(struct.pack(">H", min(65535, max(0, round(v * 65535)))) for v in vals)


def _pad(b: bytes) -> bytes:
    return b + b"\0" * (-len(b) % 4)


def decode_curve(t: Curve1D, n: int = 1024) -> list[float]:
    """The table as a decode curve (code -> linear): used as is for decode tables, inverted for encode tables."""
    xs, ys = t.xs(), list(t.values)
    if t.role == "encode":
        return resample(ys, xs, n)
    return ys if len(ys) <= n and t.inputs is None else resample(xs, ys, n)


def build_profile(p: Primaries, trc: Curve1D, description: str) -> bytes:
    pts = p.points()
    m = ref.rgb_to_xyz_matrix(pts)
    white = ref.xy_to_xyz(pts[3])
    cat = ref.bradford_adapt(white)
    adapted = ref.mat_mul(cat, m)
    curve = _curv(decode_curve(trc))
    tags = [(b"desc", _mluc(description)), (b"cprt", _mluc("Derived from firmware tables; no copyright claimed")),
            (b"wtpt", _xyz_tag(ref.D50_XYZ)),
            (b"chad", b"sf32\0\0\0\0" + b"".join(_s15(v) for row in cat for v in row)),
            (b"rXYZ", _xyz_tag(tuple(adapted[r][0] for r in range(3)))), (b"gXYZ", _xyz_tag(tuple(adapted[r][1] for r in range(3)))),
            (b"bXYZ", _xyz_tag(tuple(adapted[r][2] for r in range(3)))),
            (b"rTRC", curve), (b"gTRC", curve), (b"bTRC", curve)]
    offset = 128 + 4 + 12 * len(tags)
    table, data, shared = b"", b"", {}
    for sig, body in tags:
        if body in shared:  # identical data (the three TRCs) is stored once
            off, size = shared[body]
        else:
            off, size = offset + len(data), len(body)
            shared[body] = (off, size)
            data += _pad(body)
        table += sig + struct.pack(">II", off, size)
    total = offset + len(data)
    header = (struct.pack(">IIIII", total, 0, 0x04300000, 0x6D6E7472, 0x52474220) + b"XYZ " + struct.pack(">6H", *_DATE) + b"acsp"
              + b"\0" * 24 + struct.pack(">I", 0) + b"".join(_s15(v) for v in ref.D50_XYZ) + b"\0" * 4 + b"\0" * 16 + b"\0" * 28)
    assert len(header) == 128, len(header)
    return header + struct.pack(">I", len(tags)) + table + data


def read_profile(blob: bytes) -> dict:
    """Header fields and tags of a profile, enough to check what build_profile wrote."""
    size, = struct.unpack(">I", blob[:4])
    n, = struct.unpack(">I", blob[128:132])
    tags = {}
    for i in range(n):
        sig, off, sz = struct.unpack(">4sII", blob[132 + 12 * i:144 + 12 * i])
        tags[sig.decode()] = blob[off:off + sz]
    return {"size": size, "version": blob[8], "class": blob[12:16].decode(), "space": blob[16:20].decode(), "pcs": blob[20:24].decode(),
            "magic": blob[36:40].decode(), "tags": tags}


def xyz_of(tag: bytes) -> tuple[float, float, float]:
    return tuple(v / 65536 for v in struct.unpack(">3i", tag[8:20]))  # type: ignore[return-value]
