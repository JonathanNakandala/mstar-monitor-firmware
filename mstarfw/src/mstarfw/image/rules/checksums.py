"""Rule `stale-checksum`: every stored checksum field that no longer matches the bytes it covers.

Uses `mstarfw.image.fixcrc.inspect`, so the offsets and values are the ones `mstarfw fixcrc` would rewrite. The
field kinds: partition CRC-16 (compressed, non-opaque partitions), the boot-range CRC-32 (never fixable here: a stale
value means the loader loops, and rewriting it would hide a change), the trailer CRC-32 and, in the files that have one, the
CRC-32 of the whole file. Opaque partitions are never
read. The finding names the field, its offset and both values (checksums, not partition bytes).
"""

from __future__ import annotations

from mstarfw.core.errors import FormatError
from mstarfw.image import fixcrc
from mstarfw.image.lint import Finding
from mstarfw.image.rules import Context, Rule, register

_SEV = {"boot-crc32": "fail", "partition-crc16": "fail", "trailer-crc32": "warn", "whole-file-crc32": "warn"}


def check(ctx: Context) -> list[Finding]:
    try:
        fields = fixcrc.inspect(ctx.data)
    except FormatError:
        return []
    out = []
    for f in fields:
        if f.ok:
            continue
        how = "`mstarfw fixcrc` can rewrite it" if f.fixable else "not fixable by fixcrc (a stale boot CRC means the loader loops)"
        out.append(Finding(_SEV[f.name], "stale-checksum",
                           f"{f.name} of {f.label} at {f.offset:#x}: stored {f.stored:#0{2 + 2 * f.width}x}, computed "
                           f"{f.computed:#0{2 + 2 * f.width}x}; {how}", "[C]"))
    return out


register(Rule("stale-checksum", "fail", "A stored checksum (partition CRC-16, boot CRC-32, trailer CRC-32) that no longer matches the bytes it covers: "
               "an edit that was not followed by a checksum update.", "[C]", False, check))
