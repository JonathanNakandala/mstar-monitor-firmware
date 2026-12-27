"""What may be read of an image's payloads, for `triage`, `components` and `check`.

A listed image (by sha256, in the protected-domain data) is read outside its protected spans: the hdcp ranges of the data and
the partitions whose id is in the family-neutral rule (0817 and 0827 are opened by `opened` where the file's record releases them),
and the start-up area is read around its recorded key areas (`bootareas`). An image that is not listed is read too, so that it can be explored,
except the partitions with a protected or sealed id (`closed_ids`: every reading command treats them as opaque) and, for string
searches, the 8051 standby program area (`standby_span`: where its key area lies is known for listed images only).
This is about reading: changing and flashing an unlisted image stays refused elsewhere.
"""

from __future__ import annotations

from dataclasses import dataclass

from mstarfw import protected
from mstarfw.codecs import deflate
from mstarfw.codecs.resources import detect
from mstarfw.core import containers
from mstarfw.core.errors import MstarfwError
from mstarfw.core.io import sha256
from mstarfw.image import bootareas, inputchip, opened
from mstarfw.image import layout as layout_mod

CLOSED_WHY = "protected, not opened"
STANDBY_FROM = 0x10000  # the 8051 standby program banks lie in [0x10000, application prefix)
# Closed in every image unless its record releases them (0817 and 0827: `opened`; 010F: `inputchip`). 0816/0826 are also in the id rule but are released read-side in the images that list them.
NEVER_OPEN = frozenset(containers.OPAQUE_IDS) | {0x010A, 0x010F}
MAYBE_MENU = frozenset({0x0816, 0x0826})


@dataclass(frozen=True)
class Access:
    family: str | None
    basis: str  # image (listed by sha256) | rule (not listed)
    spans: list[tuple[int, int, str]]

    @property
    def readable(self) -> bool:
        return self.basis != "rule"


def spans_of(data: bytes, lay: layout_mod.Layout, ranges: list[protected.Range]) -> list[tuple[int, int, str]]:
    """Protected [lo, hi) spans of an image: family flash ranges, partitions with a protected id (table read only), and a standby
    bank without a recorded key area where the other bank has one."""
    released = [r for r in ranges if inputchip.released_record(r)]  # 010F: input chip firmware, open but for its closed blocks
    out = [(*r.span(len(data)), r.id) for r in ranges if r.space == "flash" and r.domain == "hdcp" and r not in released]
    ids = protected.hdcp_partition_ids()
    if released:
        ids = ids - {inputchip.IDENT}
        out += [(r.start + int(a, 16), r.start + int(a, 16) + n, inputchip.CLOSED_BLOCK) for r in released for a, n in r.raw["closed_runs"]]
    for e in lay.entries:
        if e.ident in ids:
            out.append((e.address, e.address + e.length, f"partition {e.ident:04x}"))
    if lay.prefix is not None:
        out += [(c.start, c.end, c.what) for c in bootareas.bank_gaps(lay.prefix, ranges)]
    return sorted((max(lo, 0), min(hi, len(data)), why) for lo, hi, why in out)


def masked(data: bytes, spans: list[tuple[int, int, str]]) -> bytes:
    """`data` with zeros in the spans. A span may lie partly or wholly behind the end of a file that is cut short."""
    buf = bytearray(data)
    for lo, hi, _ in spans:
        lo, hi = max(lo, 0), min(hi, len(data))
        if lo < hi:
            buf[lo:hi] = bytes(hi - lo)
    return bytes(buf)


def image_access(data: bytes) -> Access:
    fam, rngs, basis = protected.ranges_for_image(sha256(data))
    if basis != "image":
        return Access(fam, "rule", [])
    return Access(fam, basis, spans_of(data, layout_mod.scan(data), rngs))


def is_menu(stored: bytes) -> bool:
    """Whether a compressed partition holds a menu picture or menu text container."""
    try:
        return detect(deflate.inflate(stored)[0]) in ("mst-bitmaps", "mst-strings")
    except (MstarfwError, ValueError):
        return False


def _menu_ids(data: bytes) -> frozenset[int]:
    """Those of MAYBE_MENU whose contents are a menu picture or menu text container (Samsung G5), so they can be explored."""
    return frozenset(e.ident for e in layout_mod.scan(data).entries if e.ident in MAYBE_MENU and e.flags & containers.FLAG_COMPRESSED
                     and is_menu(data[e.address : e.address + e.length]))


def closed_ids(data: bytes) -> frozenset[int]:
    """Partition ids whose contents the reading commands must not open: none beyond their usual opaque ones for a listed
    image (its release records apply); every protected and sealed id for an image that is not listed, but for menu containers."""
    if image_access(data).readable:
        return frozenset()
    return (protected.hdcp_partition_ids() | NEVER_OPEN) - _menu_ids(data)


def closed_spans(lay: layout_mod.Layout, ids: frozenset[int]) -> list[tuple[int, int, str]]:
    """The places of the partitions in `ids`, including those whose length is in their own header."""
    out = [(e.address, e.address + e.length, f"partition {e.ident:04x}") for e in lay.entries if e.ident in ids]
    out += [(q["stream_at"] - 16, q["stream_at"] + q["stream_length"], f"partition {q['id']}") for q in lay.quirks
            if q["kind"] == "header-length" and int(q["id"], 16) in ids]
    return sorted(out)


def standby_span(lay: layout_mod.Layout) -> list[tuple[int, int, str]]:
    return [] if lay.prefix is None or lay.prefix <= STANDBY_FROM else [(STANDBY_FROM, lay.prefix, "8051 standby program area")]


def close_parsed(img: containers.Image, data: bytes) -> containers.Image:
    """Make the closed partitions of a parsed image opaque, so no command shows, hashes or writes their contents."""
    ids = closed_ids(data)
    for ident, p in img.partitions.items():
        if ident in ids and not p.opaque_reason:
            p.opaque_reason, p.content, p.stream = CLOSED_WHY, None, None
    return img


def view_parsed(img: containers.Image, data: bytes) -> containers.Image:
    """`close_parsed`, plus what is opened for reading only (`image.opened`). Not for a command that changes or builds."""
    return opened.open_parsed(close_parsed(img, data), data, closed_ids(data))
