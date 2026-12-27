"""The stages of the flashing test ladder , decided from the bytes of a change.

  stage 1  the record-select clamp, and putting stock back over it: at most its three sectors, the
           decompressed application differing from the old one by exactly the clamp's two patches
  stage 2  every other change of what the boot loader checks (the fail-safe loader, fixes, ...)
  stage 3  installing a feature module (a module sector that starts with the module magic)

No file name, patch name or option decides a stage. gate.py says which records each one needs.
"""

import hashlib
import struct
from collections.abc import Sequence
from pathlib import Path

from . import layout, module
from .firmware import Descriptor, ImageError, app_stream
from .manifest import ManifestError, PatchSet

# patches/clamp_record_select.json, repeated here so that editing that file does not widen stage 1
# (fwtool/tests/test_fwtool_stages.py compares the two): (offset in the decompressed application, length,
# first 16 hex of the sha256 of the stock bytes, the same of the patched bytes).
CLAMP_PATCHES: tuple[tuple[int, int, str, str], ...] = (
    (398363, 5, "8448e14402a760f1", "ddc41664866edbb5"),
    (1513472, 173, "33c35642a71ce7d3", "dd134518643f28c0"),
)
CLAMP_SECTORS = frozenset({0x33000, 0x63000, 0xC9000})
# The part of the prefix that stage 1 may not change: all of it but the four bytes that carry the forced CRC.
_PREFIX_KEPT = layout.PREFIX_LENGTH - 4

LOADER_SECTOR = 0x30000
LOADER_MANIFEST = Path(__file__).parent / "patches" / "safe_loader.json"


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def _clamp_applied(plain: bytes, clamped: bytes) -> bool:
    """`clamped` is `plain` with the clamp's patches and nothing else."""
    if len(plain) != len(clamped):
        return False
    rest = bytearray(clamped)
    for offset, length, stock, patched in CLAMP_PATCHES:
        end = offset + length
        if end > len(plain) or _digest(plain[offset:end]) != stock or _digest(clamped[offset:end]) != patched:
            return False
        rest[offset:end] = plain[offset:end]
    return bytes(rest) == plain


def is_clamp_change(before: bytes, after: bytes, sectors: Sequence[int], *, forward_only: bool = False) -> bool:
    """Whether writing `sectors` to turn `before` into `after` adds the clamp (or, unless `forward_only`,
    takes it away again) and does nothing else. Anything that cannot be read is not."""
    if not sectors or not set(sectors) <= CLAMP_SECTORS:
        return False
    try:
        old, new = Descriptor.at(before, layout.DESCRIPTOR), Descriptor.at(after, layout.DESCRIPTOR)
        start = old.prefix
        if old != new or before[start : start + _PREFIX_KEPT] != after[start : start + _PREFIX_KEPT]:
            return False
        a, b = app_stream(before).data, app_stream(after).data
    except (ImageError, ValueError, IndexError, OverflowError, struct.error):
        return False
    return _clamp_applied(a, b) or (not forward_only and _clamp_applied(b, a))


def holds_loader(image: bytes) -> bool:
    """Whether the prefix of `image` carries every patch of the fail-safe loader (safe_loader.json)."""
    try:
        patches = PatchSet.load(LOADER_MANIFEST).patches
        start = Descriptor.at(image, layout.DESCRIPTOR).prefix
    except (ManifestError, ImageError, ValueError, IndexError, struct.error):
        return False
    return bool(patches) and all(
        p.target == "prefix" and image[start + p.offset : start + p.offset + len(p.replacement)] == p.replacement
        for p in patches)


def installs_module(after: bytes, sectors: Sequence[int]) -> bool:
    """A written module sector the loader would take. Zeros, erased flash and a cleared magic are removals."""
    return any(area in sectors and after[area : area + len(module.MAGIC)] == module.MAGIC
               for area in layout.MODULE_AREAS)
