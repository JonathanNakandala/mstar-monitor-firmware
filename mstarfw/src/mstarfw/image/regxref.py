"""Register cross-reference: which call sites of which firmware touch a register.

Data (`data/regs/`, facts only, our names): `refs.tsv` one row per constant reference found in a firmware listing,
`handles.tsv` handle -> spec id, `facts.json` named bits and sequence steps per spec id, `out_of_scope.tsv` the
sidecar (0x172c/0x172d panel DP transmitter PHY registers are not HDMI receiver registers). Pure functions.
A site is a constant built in a listing [C]; "touches" means the constant is built, the access direction is not known.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

from mstarfw.core.errors import FormatError

OUT_OF_SCOPE_BANKS = (0x172C, 0x172D)
FAMILIES = {"dell": "Dell UP2718Q", "ktc": "KTC", "gp27u": "GP27U", "lg": "LG 28MQ780"}
FAMILY_ORDER = ("dell", "d02_101", "d02_1167", "d102", "d104", "d106", "d108", "d1149", "d1169b3", "dc9_101", "ktc", "gp27u", "lg")


def family(fw: str) -> str:
    return FAMILIES.get(fw, f"Dough {fw}")


@dataclass(frozen=True)
class Site:
    fw: str
    addr: int
    handle: int
    kind: str
    callee: str
    args: str


@dataclass
class Data:
    sites: list[Site]
    spec_ids: dict[int, str]
    facts: dict[str, Any]
    sequences: dict[str, list[dict[str, Any]]]
    oos: dict[int, tuple[str, str]] = field(default_factory=dict)  # handle -> (family, reason)


@dataclass
class Query:
    text: str
    lo: int
    hi: int  # inclusive range of matched handles (a single handle, a `0x1702xx` bank, or a spec id's handle)
    spec_id: str = ""


def _tsv(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(text.splitlines(), delimiter="\t"))


def _read(root: Path | None, name: str) -> str:
    if root is not None:
        return (root / name).read_text(encoding="utf-8")
    return resources.files("mstarfw.data.regs").joinpath(name).read_text(encoding="utf-8")


def load(root: Path | None = None) -> Data:
    try:
        sites = [Site(r["fw"], int(r["insn_addr"], 16), int(r["handle"], 16), r["kind"], r["callee"], r["args"]) for r in _tsv(_read(root, "refs.tsv"))]
        spec_ids = {int(r["handle"], 16): r["spec_id"] for r in _tsv(_read(root, "handles.tsv")) if r["spec_id"]}
        oos = {int(r["register"], 16): (r["family"], r["reason"]) for r in _tsv(_read(root, "out_of_scope.tsv"))}
        j = json.loads(_read(root, "facts.json"))
    except (OSError, KeyError, ValueError) as e:
        raise FormatError(f"register data unreadable: {e}") from e
    return Data(sites, spec_ids, j["registers"], j["sequences"], oos)


def parse_query(text: str, d: Data) -> Query:
    """`0x173002` (one handle), `0x1702xx` (a whole bank, `x` digits are wildcards) or a spec id such as `hdmi.hpd`."""
    t = text.strip().lower()
    if "." in t and not t.startswith("0x"):
        for h, sid in d.spec_ids.items():
            if sid == t:
                return Query(text, h, h, sid)
        for h, regs in d.facts.items():
            if any(r["id"] == t for r in regs):
                return Query(text, int(h, 16), int(h, 16), t)
        raise FormatError(f"unknown register id {text!r}")
    body = t[2:] if t.startswith("0x") else t
    try:
        if "x" in body:
            return Query(text, int(body.replace("x", "0"), 16), int(body.replace("x", "f"), 16))
        v = int(body, 16)
    except ValueError:
        raise FormatError(f"not a register handle: {text!r} (use 0x173002, 0x1702xx or an id like hdmi.hpd)") from None
    return Query(text, v, v, d.spec_ids.get(v, ""))


def out_of_scope(h: int, d: Data) -> str:
    """The reason a handle is outside the HDMI census, or ''."""
    if h in d.oos:
        return d.oos[h][1].split(" [")[0]
    if h >> 8 in OUT_OF_SCOPE_BANKS:
        return "bank 0x172c/0x172d: panel DP transmitter PHY, not an HDMI receiver register (out_of_scope.tsv)"
    return ""


def touches(q: Query, d: Data) -> list[Site]:
    order = {f: i for i, f in enumerate(FAMILY_ORDER)}
    return sorted((s for s in d.sites if q.lo <= s.handle <= q.hi), key=lambda s: (order.get(s.fw, 99), s.handle, s.addr))


def spec_rows(q: Query, d: Data) -> list[dict[str, Any]]:
    out = []
    for h, regs in sorted(d.facts.items(), key=lambda kv: int(kv[0], 16)):
        if q.lo <= int(h, 16) <= q.hi:
            out += [{"handle": h, **r, "sequences": d.sequences.get(r["id"], [])} for r in regs]
    return out
