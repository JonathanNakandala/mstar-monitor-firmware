"""Where the protected ranges are in a base image that is not listed by its sha256 (the same rules as
`fwtool.protected_guard`).

A patched base, a later dump of the same chip or another version takes the ranges of every listed image with its layout: same
partition table offset and the listed partitions at the same places. With no such image, `mstarfw.protected.check_change`
refuses any change. A change of the application is also refused unless the base application still holds, at every hashed
dangerous range of one of those images, the bytes that were listed; otherwise the offsets prove nothing about it.

Only table fields, offsets and the hashes of non-secret dangerous ranges are used. Nothing here touches a device.
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from mstarfw.image import layout as layout_mod

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mstarfw.core.containers import Entry
    from mstarfw.protected import FamilyData, ImageEntry, Range

IMAGE_SPACES = ("flash", "app-offset", "ap-code")


def layout_docs() -> tuple[FamilyData, ...]:
    """The data searched for a layout match (a function of its own so tests can list a synthetic image)."""
    from mstarfw import protected

    return protected.load_all()


def _same_layout(table_at: int, entries: set[tuple[int, int, int]], im: ImageEntry) -> bool:
    listed = {(int(r.id, 16), r.start, r.end - r.start) for r in im.ranges if r.kind == "partition"}
    return bool(listed) and table_at == im.table and listed <= entries


def match(base: bytes) -> tuple[str | None, list[Range], list[ImageEntry]]:
    """(family, image-space ranges, matching images). family is None unless all matches agree on one (no approval can then
    hold); no matches means the layout is unknown."""
    lay = layout_mod.scan(base)
    return match_table(lay.table_at, lay.entries)


def match_table(table_at: int | None, rows: Iterable[Entry]) -> tuple[str | None, list[Range], list[ImageEntry]]:
    """`match` from the partition table alone."""
    if table_at is None:
        return None, [], []
    entries = {(e.ident, e.address, e.length) for e in rows}
    ranges: list[Range] = []
    seen: set[tuple] = set()
    images: list[ImageEntry] = []
    families: set[str] = set()
    for doc in layout_docs():
        for im in doc.images:
            if not _same_layout(table_at, entries, im):
                continue
            images.append(im)
            families.add(doc.family)
            for r in im.ranges + doc.family_ranges:
                key = (r.family, r.domain, r.space, r.id, r.start, r.end, r.catalogue_row)
                if r.space in IMAGE_SPACES and key not in seen:
                    seen.add(key)
                    ranges.append(r)
    return families.pop() if len(families) == 1 else None, ranges, images


def other_version(table_at: int | None, rows: Iterable[Entry]) -> tuple[str, ...]:
    """The families with a listed file that has its table at the same place and the same partition ids: `rows` may then come from
    another version of that monitor. Its closed areas are not known, so this only ever closes more (`image.bootareas`)."""
    have = (table_at, frozenset(e.ident for e in rows))
    return tuple(doc.family for doc in layout_docs() if have in doc.partition_tables)


def app_is_listed(app: bytes, images: list[ImageEntry]) -> bool:
    """True when one image has hashed dangerous ranges and `app` holds the listed bytes at all of them."""
    for im in images:
        hashed = [r for r in im.ranges if r.domain == "dangerous" and r.space == "app-offset" and r.sha256_16 and r.end]
        if hashed and all(hashlib.sha256(app[r.start:r.end]).hexdigest()[:16] == r.sha256_16 for r in hashed):
            return True
    return False
