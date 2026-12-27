"""The sealed regions of a build (Secure R2, key partitions, boot area, signature text): copied from the base image, never written to a file of their own.

A sealed region is carried, never decoded and never printed. `FromBase` finds it in the base image by the hash the manifest
names, and `SealedRef` is the only handle: it has `write_into` and no accessor that returns bytes, and its repr, str, pickle
and JSON are redacted. Without a base image a manifest with sealed regions cannot be built. Nothing here creates, edits or
recomputes a signature: a signature tail is just another opaque region, copied byte for byte.
"""

from __future__ import annotations

import hashlib

from mstarfw.build import regions as reg
from mstarfw.core.errors import FormatError, RefusedError

REDACTED = "<sealed region: redacted>"


class SealedRef:
    """A handle on one sealed region. The ONLY way out is `write_into`; every textual form is redacted."""

    __slots__ = ("_image", "_start", "_sha", "length")

    def __init__(self, image: bytes, start: int, length: int, sha256: str) -> None:
        self._image, self._start, self.length, self._sha = image, start, length, sha256

    @property
    def sha16(self) -> str:
        return self._sha[:16]

    def write_into(self, buf: bytearray, offset: int) -> None:
        """Copy the region into `buf` at `offset`; the caller never sees the bytes."""
        if offset < 0 or offset + self.length > len(buf):
            raise FormatError(f"sealed region {self.sha16} ({self.length} bytes) does not fit at {offset:#x} in a {len(buf):#x} byte buffer")
        buf[offset:offset + self.length] = memoryview(self._image)[self._start:self._start + self.length]

    def __repr__(self) -> str:
        return f"SealedRef({REDACTED}, length={self.length}, sha256_16={self.sha16})"

    __str__ = __repr__

    def __bytes__(self) -> bytes:
        raise RefusedError("a sealed region has no bytes accessor; use write_into")

    def __reduce__(self):
        raise RefusedError("a sealed reference is not serialisable")

    def to_json(self) -> dict:
        return {"sealed": REDACTED, "length": self.length, "sha256_16": self.sha16}


def sealable(data: bytes) -> list[reg.Region]:
    """The regions the layout policy lists as sealed: kind `sealed` and nothing else."""
    return [r for r in reg.regions_of(data) if r.kind == reg.SEALED]


class FromBase:
    """The sealed regions of the base image, found by hash."""

    def __init__(self, base: bytes | None) -> None:
        self._refs: dict[str, SealedRef] = {}
        for r in sealable(base) if base is not None else []:
            sha = hashlib.sha256(memoryview(base)[r.start:r.end]).hexdigest()
            self._refs[sha] = SealedRef(base, r.start, r.length, sha)
        self._have_base = base is not None

    def ref(self, sha16: str) -> SealedRef:
        hits = [v for k, v in self._refs.items() if k.startswith(sha16)]
        if len(hits) != 1:
            raise RefusedError(f"the base image has no sealed region with hash {sha16}" if self._have_base else
                               f"sealed region {sha16} comes from the base image; pass it with --base")
        return hits[0]
