"""Partition 010F: the firmware of an external input front-end chip on KTC M27P20P, Cooler Master GP27U and Dough Spectrum One.

It holds the products' EDIDs, so the reading commands open it. The release is per listed image (by sha256),
from its record in the protected-domain data: class G6, state general, with the blocks that stay closed (`closed_runs`,
offsets from the start of the partition; dense blocks that could be key material, not read). On any other image the same id
is only "probably" that, and is not opened. This is about reading only: the record stays in the `hdcp` domain, so every
change, build and pin that touches 010F is refused (`protected.check_change`).
"""

from __future__ import annotations

from functools import lru_cache

from mstarfw import protected

IDENT = 0x010F
LABEL = "input front-end chip firmware"
PROBABLY = "probably input chip firmware"
CLOSED_BLOCK = "010f closed block (dense data, not read)"


def released_record(r: protected.Range) -> bool:
    c = r.classification
    return r.kind == "partition" and r.id == "010f" and c is not None and c.klass == "G6" and c.state == "general" and "closed_runs" in r.raw


@lru_cache(maxsize=None)
def _runs(sha256: str) -> tuple[int, int, tuple[tuple[int, int], ...]] | None:
    hit = protected.find_image(sha256)
    if hit is None:
        return None
    for r in hit[1].ranges:
        if released_record(r):
            runs = tuple((int(a, 16), int(a, 16) + n) for a, n in r.raw["closed_runs"])
            return r.start or 0, r.end or 0, runs
    return None


def is_released(sha256: str | None) -> bool:
    return sha256 is not None and _runs(sha256) is not None


def closed_spans(sha256: str) -> list[tuple[int, int, str]]:
    """The closed blocks of a released image as file offsets; empty when the image is not released."""
    hit = _runs(sha256)
    return [] if hit is None else [(hit[0] + a, hit[0] + b, CLOSED_BLOCK) for a, b in hit[2]]


def blank(content: bytes, sha256: str) -> bytes:
    """The partition's bytes with its closed blocks zeroed. Only for a released image (`is_released`)."""
    hit = _runs(sha256)
    if hit is None:
        raise ValueError("partition 010f is not released on this image")
    out = bytearray(content)
    for a, b in hit[2]:
        out[a:b] = bytes(b - a)
    return bytes(out)


def label(sha256: str | None) -> str:
    return LABEL if is_released(sha256) else f"{PROBABLY} (not a listed image)"
