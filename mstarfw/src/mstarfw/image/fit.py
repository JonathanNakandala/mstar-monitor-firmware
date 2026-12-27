"""Fit an edited payload into a fixed slot, and report the slot budgets of an image.

Every compressed partition of a flash dump (and of an update package edited with `pack`) must stay in its slot: the
partition table and the descriptor are fixed, and a flash dump has no free space between partitions. The stock
compressor (`codecs.gzip133`, gzip 1.3.3 level 9) is the first choice because it reproduces every stored stream
byte for byte [C]. When an edit makes that stream a few bytes too long, `fit_stream` tries other valid DEFLATE
encodings of the SAME content (zlib at several levels and memory levels, `codecs.deflate.SEARCH_QUICK`) and keeps the
smallest one that fits. Any standard DEFLATE stream inflates to the same bytes; the device's inflater is not known to
reject non-gzip-1.3.3 streams, but that is untested on hardware [I]. Every candidate is inflated and compared with the
content before it is returned.

`slot_budgets` is plain arithmetic on a parsed image: stored size, slot size and free bytes per partition.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass, field

from mstarfw.codecs import deflate, gzip133
from mstarfw.core.errors import RefusedError
from mstarfw.image.model import FirmwareImage

OVERHEAD = 8  # u32 size + BE EF + CRC-16 around the stream inside a partition slot
LARGE = 1 << 20
_EXTRA = [deflate.ZlibParams(9, m, zlib.Z_FILTERED) for m in (8, 9)]


@dataclass
class Fit:
    stream: bytes
    method: str  # "gzip133-9" (stock) or a zlib description
    stock_size: int
    limit: int
    tried: list[tuple[str, int]] = field(default_factory=list)

    @property
    def fits(self) -> bool:
        return len(self.stream) <= self.limit


def _label(p: deflate.ZlibParams) -> str:
    return f"zlib level {p.level} mem {p.mem_level}" + (" filtered" if p.strategy == zlib.Z_FILTERED else "")


def fit_stream(content: bytes, limit: int, *, stock: bytes | None = None) -> Fit:
    """The best DEFLATE stream of `content` of at most `limit` bytes: the stock one when it fits, else the smallest
    alternative. Check `.fits`: when nothing fits the result is the smallest stream found."""
    stock = gzip133.compress(content, 9) if stock is None else stock
    best = Fit(stock, "gzip133-9", len(stock), limit, [("gzip133-9", len(stock))])
    if best.fits:
        return best
    cands = deflate.SEARCH_LARGE if len(content) > LARGE else deflate.SEARCH_QUICK + _EXTRA
    for p in cands:
        s = deflate.compress(content, p)
        best.tried.append((_label(p), len(s)))
        if len(s) < len(best.stream) and deflate.inflate(s, len(content))[0] == content:
            best.stream, best.method = s, _label(p)
        if best.fits:
            break
    return best


def require_fit(content: bytes, limit: int, what: str, *, stock: bytes | None = None) -> Fit:
    """`fit_stream` that raises RefusedError (naming `what` and the shortfall) when nothing fits."""
    f = fit_stream(content, limit, stock=stock)
    if not f.fits:
        raise RefusedError(f"{what} overflows its budget by {len(f.stream) - limit} bytes after trying {len(f.tried)} encodings "
                           f"(smallest stream {len(f.stream)}, limit {limit}; stock gzip 1.3.3 gave {f.stock_size})")
    return f


def slot_budgets(img: FirmwareImage) -> list[dict]:
    """One row per partition (and the application): stored bytes, slot, free bytes, largest same-slot edit.

    `max_stream` is the largest DEFLATE stream the slot takes without moving anything (slot - 8). `free` is the
    slack left now. Raw partitions must keep their size (`free` 0). The application's slot is its stream plus the
    gap before the first partition (partitions would move beyond that)."""
    rows = [{"id": "application", "stored": len(img.app.stream), "slot": len(img.app.stream) + len(img.gap),
             "free": len(img.gap), "max_stream": len(img.app.stream) + len(img.gap), "kind": "stream"}]
    for p in img.parts:
        if p.opaque:
            rows.append({"id": p.label(), "stored": p.length, "slot": p.length, "free": 0, "max_stream": None, "kind": "opaque"})
        elif p.compressed:
            used = len(p.stream or b"") + OVERHEAD
            rows.append({"id": p.label(), "stored": p.length, "slot": p.slot, "free": (p.slot or 0) - used,
                         "max_stream": (p.slot or 0) - OVERHEAD, "kind": "compressed"})
        else:
            rows.append({"id": p.label(), "stored": p.length, "slot": p.slot, "free": 0, "max_stream": None, "kind": "raw"})
    return rows
