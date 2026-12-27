"""Changed regions and function-index overlap, derived from the shared runs of `image.compare_runs`.

Pure functions over run lists (`{"a_offset", "b_offset", "length"}`, as `shared_runs` returns them); no byte scanning
of their own, so the numbers always agree with `mstarfw compare runs`. Offsets are into the inflated application of A.
"""

from __future__ import annotations

from bisect import bisect_right


def changed_regions(runs: list[dict], a_size: int) -> list[dict]:
    """The stretches of A (offset, length) that are NOT covered by a shared run: what differs from B (or is too short to count)."""
    out, pos = [], 0
    for r in sorted(runs, key=lambda r: r["a_offset"]):
        if r["a_offset"] > pos:
            out.append({"offset": pos, "length": r["a_offset"] - pos})
        pos = max(pos, r["a_offset"] + r["length"])
    if pos < a_size:
        out.append({"offset": pos, "length": a_size - pos})
    return out


def coverage(runs: list[dict], start: int, length: int) -> int:
    """How many bytes of [start, start+length) lie inside a shared run of A (runs are disjoint on the A side)."""
    rs = sorted(runs, key=lambda r: r["a_offset"])
    starts = [r["a_offset"] for r in rs]
    end, got = start + length, 0
    i = max(0, bisect_right(starts, start) - 1)
    while i < len(rs) and rs[i]["a_offset"] < end:
        lo, hi = max(start, rs[i]["a_offset"]), min(end, rs[i]["a_offset"] + rs[i]["length"])
        got += max(0, hi - lo)
        i += 1
    return got


def function_overlap(functions: list[dict], runs: list[dict], a_size: int) -> dict:
    """Classify index functions ({offset, size, name, subsystem}) by how much of their body is a shared run.

    `shared`: every byte covered; `partial`: some; `changed`: none. Functions outside the application are skipped.
    """
    rows, by_sub = [], {}
    for fn in functions:
        if fn["offset"] < 0 or fn["offset"] + fn["size"] > a_size:
            continue
        c = coverage(runs, fn["offset"], fn["size"])
        status = "shared" if c == fn["size"] else ("partial" if c else "changed")
        rows.append({**fn, "covered": c, "status": status})
        sub = by_sub.setdefault(fn.get("subsystem") or "-", {"shared": 0, "partial": 0, "changed": 0})
        sub[status] += 1
    counts = {s: sum(1 for r in rows if r["status"] == s) for s in ("shared", "partial", "changed")}
    return {"considered": len(rows), "skipped": len(functions) - len(rows), "counts": counts, "by_subsystem": by_sub, "rows": rows}
