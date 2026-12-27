"""Low-level scan helpers and the finder context shared by every finder."""

from __future__ import annotations

import hashlib
import struct
from array import array

from mstarfw.core.errors import FormatError

from .model import Descriptor, Table, load_catalogue

_FMT = {"u8": "B", "u16": "H", "u32": "I", "s16": "h", "f32": "f"}
_SIZE = {"u8": 1, "u16": 2, "u32": 4, "s16": 2, "f32": 4}


def _read(app: bytes, off: int, dtype: str, n: int) -> tuple | None:
    if off < 0 or off + n * _SIZE[dtype] > len(app):
        return None
    return struct.unpack_from(f"<{n}{_FMT[dtype]}", app, off)


def _all_hits(app: bytes, pat: bytes, limit: int = 8) -> list[int]:
    hits, i = [], app.find(pat)
    while i >= 0 and len(hits) < limit:
        hits.append(i)
        i = app.find(pat, i + 1)
    return hits


def _sig_hits(app: bytes, d, limit: int = 8) -> list[int]:
    """Offsets where descriptor `d`'s signature occurs in `app`. A signature longer than 32 bytes is stored as its 32-byte prefix
    (`signature_hex`) plus the hash of the whole (`signature_sha256_16`, `signature_len`): prefix hits are kept only when the hash holds."""
    if not d.signature_hex:
        return []
    prefix = bytes.fromhex(d.signature_hex)
    if not d.signature_sha256_16:
        return _all_hits(app, prefix, limit)
    n = d.signature_len or len(prefix)
    ok = [h for h in _all_hits(app, prefix, 4096) if h + n <= len(app) and hashlib.sha256(app[h:h + n]).hexdigest()[:16] == d.signature_sha256_16]
    return ok[:limit]


def _monotone(v) -> bool:
    return all(a <= b for a, b in zip(v, v[1:]))


class _Ctx:
    def __init__(self, app: bytes, base: int):
        self.app, self.base = app, base
        self.found: dict[str, Table] = {}
        self.missing: dict[str, str] = {}
        self.cat = {d.id: d for d in load_catalogue()}
        self._u32: array | None = None

    def u32(self) -> array:
        if self._u32 is None:
            n = len(self.app) // 4
            a = array("I")
            a.frombytes(self.app[:n * 4])
            if a.itemsize != 4:  # pragma: no cover
                raise FormatError("platform unsigned int is not 32 bit")
            import sys

            if sys.byteorder != "little":  # pragma: no cover
                a.byteswap()
            self._u32 = a
        return self._u32

    def add(self, d: Descriptor, tid: str, off: int, raw, found_by: str, confidence: str, note: str = "", *, shape=None, xs=None,
            values=None, extra=None, dtype=None, scale=None) -> Table:
        sc = d.scale if scale is None else scale
        vals = tuple(values) if values is not None else tuple(float(x) / sc for x in raw)
        t = Table(id=tid, group=d.group, title=d.title if d.instances <= 1 else f"{d.title} [{tid}]", dtype=dtype or d.dtype,
                  shape=tuple(shape) if shape else (len(vals),), offset=off, ram=off + self.base, raw=tuple(raw), values=vals, scale=sc,
                  units=d.units, found_by=found_by, confidence=confidence, note=note, xs=tuple(xs) if xs else None, reference=d.reference,
                  extra=extra or {})
        self.found[tid] = t
        return t

    def miss(self, tid: str, why: str) -> None:
        self.missing[tid] = why
