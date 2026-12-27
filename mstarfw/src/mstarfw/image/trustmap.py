"""The trust map of an image: every checked range, who checks it, and which edits invalidate which check. Pure, read only.

`build(data)` returns a `TrustMap`; `affected(tm, start, length)` answers "what does an edit of these bytes break".
Static facts (checker, algorithm, failure, evidence) come from `data/trustmap/dell-up2718q.json`, one entry per
family; ranges, stored locations and values are computed from the image with `image.layout` and `image.fixcrc`.
Nothing here prints key material: opaque partitions give offset and length only, a signature tail gives offset,
length and a 16-hex hash prefix of the 256-byte signature (never the key block).

Stable API for preflight and the build tool: `build`, `affected`, `Check` (fields below), `TrustMap.as_dict`.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from importlib import resources
from typing import Any

from mstarfw.core import trailer
from mstarfw.image import fixcrc, layout, modelid
from mstarfw.image.lint import sum16

DEVICE_CHECKERS = ("stage 1", "stage 2", "application")
HP_SIG_LEN, HP_KEY_LEN = 256, 786
HP_TAIL = HP_SIG_LEN + HP_KEY_LEN  # [C]
DESCRIPTOR_SPAN = 0x80
Range = tuple[int, int]


@dataclass(frozen=True)
class Check:
    id: str
    kind: str
    title: str
    algorithm: str
    checker: str  # stage 1, stage 2, application, updater, nobody, unknown
    ranges: tuple[Range, ...]  # [lo, hi) the check reads
    stored_at: int | None  # file offset of the stored value (None when nothing is stored in the image)
    width: int
    big: bool
    stored: int | None
    computed: int | None
    state: str  # ok, stale, not-used, present, absent, unchecked, opaque, armed, not-armed, info
    on_failure: str
    tag: str
    source: str

    @property
    def enforced(self) -> str:
        """device (the monitor's own code), host (the vendor updater), none, or unknown."""
        return "device" if self.checker in DEVICE_CHECKERS else {"updater": "host", "nobody": "none"}.get(self.checker, "unknown")

    def reads(self) -> tuple[Range, ...]:
        """Ranges whose bytes this check reads or compares, including its own stored value."""
        own = () if self.stored_at is None else ((self.stored_at, self.stored_at + self.width),)
        return self.ranges + own

    def as_dict(self) -> dict[str, Any]:
        fmt = lambda v: None if v is None else f"{v:0{2 * self.width}x}"  # noqa: E731
        return {"id": self.id, "kind": self.kind, "title": self.title, "algorithm": self.algorithm, "checker": self.checker,
                "enforced": self.enforced, "ranges": [[lo, hi] for lo, hi in self.ranges], "stored_at": self.stored_at,
                "stored": fmt(self.stored), "computed": fmt(self.computed), "state": self.state, "on_failure": self.on_failure,
                "tag": self.tag, "source": self.source}


@dataclass
class TrustMap:
    family: str
    label: str
    note: str
    size: int
    checks: list[Check]
    zones: list[tuple[str, Range]] = field(default_factory=list)
    tail: dict[str, Any] = field(default_factory=dict)

    def coverage(self, enforced: tuple[str, ...]) -> list[Range]:
        """The byte ranges [lo, hi) of the image NOT read by any check whose `enforced` is in `enforced`."""
        spans = sorted(r for c in self.checks if c.enforced in enforced for r in c.ranges)
        gaps, pos = [], 0
        for lo, hi in spans:
            if lo > pos:
                gaps.append((pos, lo))
            pos = max(pos, hi)
        return gaps + ([(pos, self.size)] if pos < self.size else [])

    def as_dict(self) -> dict[str, Any]:
        return {"family": self.family, "label": self.label, "size": self.size, "tail": self.tail,
                "checks": [c.as_dict() for c in self.checks],
                "zones": [{"zone": n, "range": [lo, hi], "reads": [c.id for c in affected(self, lo, hi - lo) if c.checker != "nobody"],
                           "stale_unread": [c.id for c in affected(self, lo, hi - lo) if c.checker == "nobody" and c.stored_at is not None]}
                          for n, (lo, hi) in self.zones],
                "uncovered_by_device": [list(g) for g in self.coverage(("device",))],
                "uncovered_by_device_or_host": [list(g) for g in self.coverage(("device", "host"))]}


def _data() -> dict:
    return json.loads(resources.files("mstarfw").joinpath("data/trustmap/dell-up2718q.json").read_text(encoding="utf-8"))


def is_hp_shaped(rest: bytes) -> bool:
    """The 1,042-byte HP tail: 256-byte signature then a 786-byte key block whose zero fill is XORed with `mstar`, so it ends in a period-5 run of that alphabet [C]."""
    if len(rest) < HP_TAIL:
        return False
    end = rest[HP_TAIL - 25:HP_TAIL]
    return set(end) <= set(b"mstar") and all(end[i] == end[i - 5] for i in range(5, 25))


def affected(tm: TrustMap, start: int, length: int) -> list[Check]:
    """Every check that reads, or stores a value inside, [start, start+length). Order as in the map."""
    end = start + max(length, 1)
    return [c for c in tm.checks if any(lo < end and start < hi for lo, hi in c.reads())]


def _zones(lay: layout.Layout, size: int) -> list[tuple[str, Range]]:
    d0, d3, da, t = lay.desc[0], lay.desc[3], lay.descriptor_at, lay.trailer_at
    named = [("stage 1/2 and stub", (0, da)), ("descriptor", (da, da + DESCRIPTOR_SPAN)), ("PM banks and pad", (da + DESCRIPTOR_SPAN, d0)),
             ("prefix, partition table, application", (d0, d3))]
    named += [(f"partition {e.ident:04x}", (e.address, e.address + e.length)) for e in sorted(lay.entries, key=lambda e: e.address)]
    named += [("trailer CRC-32", (t, t + 4)), ("signature tail", (t + 4, size))]
    out, pos = [], 0
    for name, (lo, hi) in sorted(named, key=lambda z: z[1]):
        if lo > pos:
            out.append(("gap", (pos, lo)))
        if hi > lo:
            out.append((name, (lo, hi)))
        pos = max(pos, hi)
    return out


def _tail(data: bytes, t: int, hp: bool) -> dict[str, Any]:
    rest = data[t + 4:]
    if hp:
        return {"shape": "hp-rsa2048", "signature": {"offset": t + 4, "length": HP_SIG_LEN, "sha256_prefix16": hashlib.sha256(rest[:HP_SIG_LEN]).hexdigest()[:16]},
                "key_block": {"offset": t + 4 + HP_SIG_LEN, "length": HP_KEY_LEN}}
    body = rest.rstrip(b"\x00")
    return {"shape": "ascii-or-none" if not body or all(32 <= b < 127 for b in body) else "binary", "offset": t + 4, "length": len(body),
            "sha256_prefix16": hashlib.sha256(body).hexdigest()[:16] if body else None}


def build(data: bytes) -> TrustMap:
    """Raises FormatError (via fixcrc.inspect) when the image has no usable layout."""
    fields = fixcrc.inspect(data)
    lay = layout.scan(data)
    t = lay.trailer_at
    hp = is_hp_shaped(data[t + 4:])
    doc = _data()
    name = "hp-rsa2048" if hp else doc["default"]
    fam = doc["families"][name]
    if not hp and not modelid.is_up2718q(data):  # the same checks and names, worded for an image that is not the Dell
        neutral = doc["neutral"]
        name = neutral["name"]
        fam = {"label": neutral["label"], "note": neutral["note"],
               "checks": [{**c, **neutral["checks"].get(c["kind"], {}), "source": neutral["source"]} for c in fam["checks"]]}
    by_label = {f.label: f for f in fields}
    whole = by_label.get("whole file")
    tail = _tail(data, t, hp) if whole is None else {"shape": "no-signature", "offset": t + 4, "length": 0}
    size = len(data)
    checks: list[Check] = []
    for spec in fam["checks"]:
        static = {k: spec[k] for k in ("title", "algorithm", "checker", "on_failure", "tag", "source")}
        base = {"kind": spec["kind"], **static}
        k = spec["kind"]

        def mk(cid, ranges, state, stored_at=None, width=0, big=True, stored=None, computed=None, **over):
            checks.append(Check(**{**base, "id": cid, "ranges": tuple(ranges), "stored_at": stored_at, "width": width, "big": big,
                                   "stored": stored, "computed": computed, "state": state, **over}))

        def from_field(cid, f, ranges, **over):
            mk(cid, ranges, f.state.replace(" ", "-"), f.offset, f.width, f.big, f.stored, f.computed, **over)

        if k == "unchecked-prefix":
            mk(spec["id"], [(0, lay.desc[0])], "unchecked")
        elif k == "boot-crc32":
            from_field(spec["id"], by_label["descriptor"], [(lay.desc[0], lay.desc[3])])
        elif k == "second-slot":
            mk(spec["id"], [], "armed" if lay.desc[6] else "not-armed")
        elif k == "partition-crc16":
            for e in sorted(lay.entries, key=lambda e: e.address):
                f = by_label.get(f"partition {e.ident:04x}")
                if f is not None:
                    from_field(f"{spec['id']}:{e.ident:04x}", f, [(e.address, e.address + e.length - 2)])
        elif k == "opaque-partition":
            for e in sorted(lay.entries, key=lambda e: e.address):
                if e.ident in (0x109, 0x817, 0x827):
                    mk(f"{spec['id']}:{e.ident:04x}", [(e.address, e.address + e.length)], "opaque")
        elif k == "end-marker":
            for e in lay.entries:
                if e.ident == 0xD000:
                    mk(spec["id"], [(e.address, e.address + e.length)], "unchecked")
        elif k == "trailer-crc32":
            from_field(spec["id"], by_label["trailer"], [(0, t)])
        elif k == "sum16":
            mk(spec["id"], [(0, size)], "info", computed=sum16(data), width=2)
        elif k == "signature-tail":
            mk(spec["id"], [(0, t + 4)], "present" if tail["length"] else "absent")
        elif k == "rsa-slot":
            mk(spec["id"], [(0, t + 4)], "present" if hp else "absent")
    if whole is not None:
        checks.append(Check(id=trailer.WHOLE_FILE, kind=trailer.WHOLE_FILE, title="CRC-32 of the whole file, in its last four bytes",
                            algorithm="CRC-32 poly 04C11DB7, seed 0, MSB first, big-endian word in the last four bytes", checker="unknown", tag="[C]",
                            on_failure="not known: nobody has seen who checks it", source="computed from this image; no code that reads it was found",
                            ranges=((0, whole.offset),), stored_at=whole.offset, width=4, big=True, stored=whole.stored, computed=whole.computed, state=whole.state))
    return TrustMap(name, fam["label"], fam["note"], size, checks, _zones(lay, size), tail)


__all__ = ["Check", "TrustMap", "affected", "build", "is_hp_shaped"]
