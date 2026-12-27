"""Patch anchoring: rebase a patch's edits by shingle fingerprint (`image/shingle.py`) when the
offset stored in `[[edit]]` no longer carries the recorded `old` bytes -- the image is a different build that
moved the code, or a different but related family. Pure functions on `PatchFile`/`Edit` values (`image/patchfile.py`)
and image content; nothing here writes an image, opens a monitor, or decides on its own to forge a signature.
`commands/patch.py` is the only caller.

An edit's stored offset is tried first, unchanged (so every patch written before this feature, and every edit
without an `anchor`, behaves exactly as before: `rebase` is then a no-op pass-through). Only when the old bytes are
*not* there, and the edit carries an `anchor`, is relocation attempted; even then the returned `PatchFile` still
goes through the ordinary old-bytes guard in `image/patchrun.py`, unchanged -- a wrong rebase is refused there like
any other mismatch, never silently applied.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace

from mstarfw.image import shingle
from mstarfw.image.model import FirmwareImage
from mstarfw.image.patchfile import Edit, PatchFile, refuse_addresses

DEFAULT_THRESHOLD = 0.6  # confidence floor below which apply/check refuse a relocation without --force
DEFAULT_RADIUS = 1 << 20  # search +/- 1 MiB around the stored offset before falling back to a full scan


@dataclass(frozen=True)
class Relocation:
    """What anchoring did for one edit whose stored offset did not hold `old`. `n` is the edit's 1-based position,
    matching `patchrun.EditRow.n` in a report."""

    n: int
    target: str
    stored_offset: int
    found_offset: int | None  # best candidate site, or None if anchoring found nothing at all
    score: float
    rebased: bool  # True: the edit now uses found_offset (passed threshold/force AND old bytes are there)
    reason: str


def content_of(img: FirmwareImage, target: str) -> bytes | None:
    """The decoded bytes of an edit's target ('app' or a 4-hex-digit partition id), or None if absent."""
    if target == "app":
        return img.app.content
    ident = int(target, 16)
    return img.part(ident).content if img.has_part(ident) else None


def make_anchor(content: bytes, e: Edit, *, before: int = shingle.WINDOW_BEFORE, after: int = shingle.WINDOW_AFTER) -> str:
    """The hex anchor for `e`, captured from `content` (the image the edit's `old` bytes come from). Caller's
    responsibility to have checked that `old` is actually at `e.offset` in `content`."""
    fp = shingle.fingerprint(content, e.offset, e.length, before=before, after=after)
    return fp.hex()


# -- window-hash anchors: for data edits (strings, config bytes) where an instruction-shape fingerprint means nothing.
# Text form: "win:<before>:<after>:<hash16>"; the hash is the first 16 hex digits of sha256 over the `before` bytes ahead of the
# edit followed by the `after` bytes behind it (the edit's own bytes are NOT part of the window, so an `old`/`new` swap keeps it).

WINDOW_PREFIX = "win:"
WINDOW_BEFORE = WINDOW_AFTER = 16


def is_window(anchor: str) -> bool:
    return anchor.startswith(WINDOW_PREFIX)


def parse_window(anchor: str) -> tuple[int, int, str]:
    """(before, after, hash16) of a window anchor; ValueError when malformed."""
    parts = anchor.split(":")
    if len(parts) != 4 or parts[0] != "win":
        raise ValueError("not a window anchor")
    before, after, h = int(parts[1]), int(parts[2]), parts[3]
    if before < 0 or after < 0 or before + after == 0 or len(h) != 16 or any(c not in "0123456789abcdef" for c in h):
        raise ValueError("malformed window anchor")
    return before, after, h


def window_hash(content: bytes, offset: int, length: int, before: int, after: int) -> str | None:
    """16-hex hash of the window around [offset, offset+length), or None when the window leaves `content`."""
    if offset < before or offset + length + after > len(content):
        return None
    return hashlib.sha256(content[offset - before:offset] + content[offset + length:offset + length + after]).hexdigest()[:16]


def make_window_anchor(content: bytes, e: Edit, *, before: int = WINDOW_BEFORE, after: int = WINDOW_AFTER) -> str:
    h = window_hash(content, e.offset, e.length, before, after)
    if h is None:
        raise ValueError("the window leaves the target content")
    return f"{WINDOW_PREFIX}{before}:{after}:{h}"


def window_sites(content: bytes, e: Edit, *, radius: int | None) -> list[tuple[int, str | None]]:
    """Every site in `content` that carries `e.old`, nearest to the stored offset first, with its window hash for a window
    anchor (None when the edit has none or the window leaves the content)."""
    spec = parse_window(e.anchor) if is_window(e.anchor) else None
    lo, hi = (0, len(content)) if radius is None else (max(0, e.offset - radius), min(len(content), e.offset + radius + e.length))
    sites, at = [], content.find(e.old, lo, hi)
    while at != -1:
        sites.append(at)
        at = content.find(e.old, at + 1, hi)
    sites.sort(key=lambda a: (abs(a - e.offset), a))
    return [(a, window_hash(content, a, e.length, spec[0], spec[1]) if spec else None) for a in sites]


def _relocate_window(content: bytes, e: Edit, *, radius: int | None) -> Relocation:
    want = parse_window(e.anchor)[2]
    sites = window_sites(content, e, radius=radius)
    if not sites:
        return Relocation(0, e.target, e.offset, None, 0.0, False, "window anchor: no site in the search radius carries the old bytes")
    for at, h in sites:
        if h == want:
            return Relocation(0, e.target, e.offset, at, 1.0, True, "relocated by window-hash anchor (context equal)")
    return Relocation(0, e.target, e.offset, sites[0][0], 0.0, False,
                      f"the old bytes are present at {sites[0][0]:#x} but no site has the anchored context: needs review")


def _relocate_mismatched(content: bytes, e: Edit, *, threshold: float, force: bool, radius: int | None) -> Relocation:
    """`content[e.offset:e.offset + e.length] != e.old` is already established by the caller."""
    if not e.anchor:
        return Relocation(0, e.target, e.offset, None, 0.0, False,
                          "old bytes are not at the stored offset and this edit carries no anchor: nothing to relocate with")
    if is_window(e.anchor):
        return _relocate_window(content, e, radius=radius)
    fp = shingle.Fingerprint.from_hex(e.anchor)
    cands = shingle.locate(content, fp, near=e.offset, radius=radius, top=1)
    if not cands:
        cands = shingle.locate(content, fp, near=e.offset, top=1)  # fall back to a full scan, still nearest-first on ties
    if not cands:
        return Relocation(0, e.target, e.offset, None, 0.0, False, "anchor relocation found no candidate site at all")
    best = cands[0]
    found = best.offset + fp.point
    matched = 0 <= found <= len(content) - e.length and content[found:found + e.length] == e.old
    if not matched:
        return Relocation(0, e.target, e.offset, found, best.score, False,
                          f"best anchor match (score {best.score:.2f}) does not carry the old bytes at {found:#x}: cannot be applied there")
    if best.score < threshold and not force:
        return Relocation(0, e.target, e.offset, found, best.score, False,
                          f"anchor match scores {best.score:.2f}, below the {threshold:.2f} threshold; pass --force to use it anyway")
    return Relocation(0, e.target, e.offset, found, best.score, True, f"relocated by anchor (score {best.score:.2f})")


def rebase(pf: PatchFile, data: bytes, *, threshold: float = DEFAULT_THRESHOLD, force: bool = False,
          radius: int | None = DEFAULT_RADIUS) -> tuple[PatchFile, list[Relocation]]:
    """A copy of `pf` with any edit whose stored offset no longer holds `old` moved to its anchor-relocated offset,
    when that passes `threshold` (or `force`) and the old bytes are actually there. Edits whose stored offset
    already works are untouched and produce no `Relocation` (so an ordinary, non-anchored patch round-trips with
    an identical report: this is a pure pass-through for every patch written before this feature existed)."""
    img = FirmwareImage.parse(data)
    refuse_addresses(pf, img.desc)
    edits: list[Edit] = []
    relocations: list[Relocation] = []
    for i, e in enumerate(pf.edits, 1):
        content = content_of(img, e.target)
        if content is None or content[e.offset:e.offset + e.length] == e.old:
            edits.append(e)
            continue
        r = replace(_relocate_mismatched(content, e, threshold=threshold, force=force, radius=radius), n=i)
        relocations.append(r)
        edits.append(replace(e, offset=r.found_offset) if r.rebased and r.found_offset is not None else e)
    return replace(pf, edits=tuple(edits)), relocations
