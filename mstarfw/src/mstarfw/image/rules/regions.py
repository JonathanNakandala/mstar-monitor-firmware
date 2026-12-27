"""Rules `partition-size` and `region-overlap`: partition table sanity beyond the back-to-back check of `check`.

`partition-size`: a compressed partition is stored as stream, size field, BE EF, zero pad to 8 and CRC-16, so its stored
length is a multiple of 8 [C, `core.containers.build_partition_blob`]; an empty partition or an odd length on any other
partition is unusual [I] (a raw partition holds whatever its owner wrote; the real Dough 0109 and d000 are even).
`region-overlap`: two table entries that share bytes, a duplicate partition id, a partition that starts inside the
application or runs past the trailer position or the image. Offsets and lengths only; no bytes are read.
"""

from __future__ import annotations

from mstarfw.core import containers
from mstarfw.image.lint import Finding
from mstarfw.image.rules import Context, Rule, register


def check_size(ctx: Context) -> list[Finding]:
    out = []
    for e in sorted(ctx.layout.entries, key=lambda x: x.address):
        name = f"{e.ident:04x}"
        compressed = bool(e.flags & containers.FLAG_COMPRESSED) and e.ident not in containers.OPAQUE_IDS
        if e.length == 0:
            out.append(Finding("warn", "partition-size", f"partition {name} at {e.address:#x} is empty (length 0)", "[I]"))
        elif compressed and e.length % 8:
            out.append(Finding("warn", "partition-size", f"compressed partition {name} is {e.length} bytes, not a multiple of 8: "
                               "the writer pads the stored blob to 8 before the CRC-16", "[C]"))
        elif e.length % 2:
            out.append(Finding("warn", "partition-size", f"partition {name} is {e.length} bytes, an odd length", "[I]"))
    return out


def check_overlap(ctx: Context) -> list[Finding]:
    lay, out = ctx.layout, []
    if not lay.entries or lay.desc is None:
        return out
    ordered = sorted(lay.entries, key=lambda e: (e.address, e.ident))
    seen: dict[int, int] = {}
    for e in ordered:
        seen[e.ident] = seen.get(e.ident, 0) + 1
    out += [Finding("fail", "region-overlap", f"partition id {i:04x} appears {n} times in the table", "[C]") for i, n in sorted(seen.items()) if n > 1]
    for a, b in zip(ordered, ordered[1:]):
        if a.address + a.length > b.address:
            out.append(Finding("fail", "region-overlap", f"partition {a.ident:04x} [{a.address:#x}, {a.address + a.length:#x}) overlaps "
                               f"{b.ident:04x} starting at {b.address:#x}", "[C]"))
    app_end = lay.desc[3]
    for e in ordered:
        if e.address < app_end <= len(ctx.data) and e.address + e.length > e.address:
            out.append(Finding("fail", "region-overlap", f"partition {e.ident:04x} at {e.address:#x} starts inside the application "
                               f"(which ends at {app_end:#x})", "[C]"))
        if lay.trailer_at is not None and e.address + e.length > lay.trailer_at:
            out.append(Finding("fail", "region-overlap", f"partition {e.ident:04x} ends at {e.address + e.length:#x}, past the trailer "
                               f"position {lay.trailer_at:#x}", "[C]"))
    return out


register(Rule("partition-size", "warn", "A partition with an empty, odd or (compressed) non-multiple-of-8 stored length: a hand-edited table or a writer that did not pad.",
               "[C]", False, check_size))
register(Rule("region-overlap", "fail", "Table entries that share bytes, repeat a partition id, start inside the application or run past the trailer position.",
               "[C]", False, check_overlap))
