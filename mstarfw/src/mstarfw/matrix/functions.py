"""Function-level similarity: where do the Dell's functions reappear in another firmware's application?

Input: the Dell application and a function index (a TSV with `address`, `size`, `name`, `subsystem` columns, for example
one exported from Ghidra), and another application.
Method [I]: each function is sampled at up to `samples` 8-byte windows (every 2nd offset, windows that are one repeated
byte skipped); every window is looked up at every offset of the other application; the hits vote for where the function
would start (hit offset minus the window's offset inside the function). A function is "matched" when one start gets at
least `min_votes` votes and `min_fraction` of the sampled windows. An 8-byte window that holds an absolute address or
a call target does not match once the code moved, so relocated references simply do not vote; this is the relocation
masking, done by voting instead of by decoding instructions. A match says "the same code is there, possibly edited";
the vote fraction is the similarity. Needs numpy (extra `analysis`).
"""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

from mstarfw.core.errors import MstarfwError

DELL_BASE = 0x200000  # application offset + this = the index label (run-time address minus 0x3800)


def _np():
    try:
        import numpy as np
    except ImportError as e:  # pragma: no cover
        raise MstarfwError("this command needs numpy: pip install 'mstarfw[analysis]'") from e
    return np


def load_index(path: str | Path, base: int = DELL_BASE, min_size: int = 24) -> list[dict]:
    """Functions of the index as dicts {offset, size, name, subsystem}; thunks and tiny functions are dropped."""
    out = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            try:
                addr, size = int(r["address"], 16), int(r["size"])
            except (KeyError, ValueError):
                continue
            if size >= min_size and not r["name"].startswith("thunk_"):
                out.append({"offset": addr - base, "size": size, "name": r["name"], "subsystem": r.get("subsystem", "")})
    return out


class WindowIndex:
    """Sorted `width`-byte windows (at most 8) of an application, for exact lookups at any offset."""

    def __init__(self, app: bytes, width: int = 8):
        np = _np()
        self.width = width
        a = np.frombuffer(app, dtype=np.uint8)
        n = len(a) - (width - 1)
        w = np.zeros(n, dtype=np.uint64)
        for i in range(width):
            w |= a[i : i + n].astype(np.uint64) << np.uint64(8 * i)
        self.order = np.argsort(w, kind="stable")
        self.sorted = w[self.order]
        self.np = np

    def lookup(self, value: int, limit: int = 8):
        np = self.np
        lo = np.searchsorted(self.sorted, np.uint64(value), "left")
        hi = np.searchsorted(self.sorted, np.uint64(value), "right")
        return None if hi - lo > limit else self.order[lo:hi]


def match_functions(dell_app: bytes, functions: list[dict], other: bytes | WindowIndex, samples: int = 24,
                    min_votes: int = 3, min_fraction: float = 0.25, width: int = 6) -> list[dict]:
    """One row per function: matched or not, where, and how strongly."""
    idx = other if isinstance(other, WindowIndex) else WindowIndex(other, width)
    width = idx.width
    rows = []
    for fn in functions:
        body = dell_app[fn["offset"] : fn["offset"] + fn["size"]]
        offs = [o for o in range(0, len(body) - width + 1, 2) if len(set(body[o : o + width])) > 2]
        if len(offs) > samples:
            step = len(offs) / samples
            offs = [offs[int(i * step)] for i in range(samples)]
        votes: Counter = Counter()
        for o in offs:
            hits = idx.lookup(int.from_bytes(body[o : o + width], "little"))
            if hits is not None:
                for h in hits:
                    votes[int(h) - o] += 1
        best = votes.most_common(1)[0] if votes else None
        ok = bool(best and best[1] >= min_votes and offs and best[1] / len(offs) >= min_fraction)
        weak = (not ok) and bool(best and best[1] >= 2 and offs and best[1] / len(offs) >= 0.12)
        rows.append({**fn, "matched": ok, "weak": weak, "other_offset": best[0] if ok else None, "votes": best[1] if best else 0,
                     "samples": len(offs), "similarity": round(best[1] / len(offs), 3) if best and offs else 0.0})
    return rows


def coverage(rows: list[dict], top: int = 12) -> dict:
    """Totals, per-subsystem coverage and the largest unmatched Dell functions."""
    by_sub: dict[str, list[int]] = {}
    for r in rows:
        s = by_sub.setdefault(r["subsystem"] or "?", [0, 0, 0, 0])
        s[0] += 1
        s[1] += r["matched"]
        s[2] += r["size"]
        s[3] += r["size"] if r["matched"] else 0
    total_b = sum(r["size"] for r in rows)
    matched_b = sum(r["size"] for r in rows if r["matched"])
    return {"functions": len(rows), "matched": sum(r["matched"] for r in rows), "bytes": total_b, "matched_bytes": matched_b,
            "matched_fraction_bytes": round(matched_b / total_b, 4) if total_b else 0.0,
            "by_subsystem": {k: {"functions": v[0], "matched": v[1], "bytes": v[2], "matched_bytes": v[3]} for k, v in sorted(by_sub.items())},
            "largest_unmatched": [{k: r[k] for k in ("name", "subsystem", "size", "offset")}
                                  for r in sorted((r for r in rows if not r["matched"]), key=lambda r: -r["size"])[:top]]}


def new_regions(rows: list[dict], other_size: int, min_bytes: int = 4096, top: int = 12) -> list[dict]:
    """Largest stretches inside the matched part of the other application that no matched Dell function covers: new or changed
    code and data between Dell-derived functions (a hint of what the newer SDK added; also holds ordinary data) [I]."""
    spans = sorted((r["other_offset"], r["other_offset"] + r["size"]) for r in rows if r["matched"] and r["other_offset"] is not None)
    gaps, pos = [], 0
    for s, e in spans:
        if s - pos >= min_bytes:
            gaps.append({"offset": pos, "length": s - pos})
        pos = max(pos, e)
    # the stretch after the last matched function is the data and string area at the end of the application, not new code: left out
    return sorted(gaps, key=lambda g: -g["length"])[:top]
