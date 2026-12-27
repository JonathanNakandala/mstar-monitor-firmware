"""gate.py: warn when a patch changes stock code that no standard scenario or test executes .

The list of unrun code is `unrun_dell.json`, measured once with every scenario and test of this project (address ranges only;
protected functions are not in it). It is a warning, never a verdict: the exit code does not change.
"""
from __future__ import annotations

import bisect
import hashlib
import json
from pathlib import Path

import compare

BASELINE = Path(__file__).resolve().parent / "unrun_dell.json"


def changed_runs(edits: list) -> list[tuple[int, int, str]]:
    """(start, end, source) at run-time addresses of the bytes each edit really changes."""
    runs: list[tuple[int, int, str]] = []
    for off, old, new, source in edits:
        at = [i for i in range(len(new)) if i >= len(old) or old[i] != new[i]]
        for i in at:
            a = compare.APP_BASE + off + i
            if runs and runs[-1][1] == a and runs[-1][2] == source:
                runs[-1] = (runs[-1][0], a + 1, source)
            else:
                runs.append((a, a + 1, source))
    return runs


def check(edits: list, baseline: Path = BASELINE, app: Path | None = None) -> dict:
    """{"status": "ok" | "no baseline" | "stale baseline", "ranges": [{addr, length, unrun_bytes, source}]}."""
    try:
        data = json.loads(baseline.read_text())
    except (OSError, json.JSONDecodeError):
        return {"status": "no baseline", "ranges": []}
    if hashlib.sha256((app or compare.APP).read_bytes()).hexdigest() != data["app_sha256"]:
        return {"status": "stale baseline", "ranges": []}
    unrun = data["unrun"]
    starts = [lo for lo, _ in unrun]
    out = []
    for lo, hi, source in changed_runs(edits):
        i = max(bisect.bisect_right(starts, lo) - 1, 0)
        total = 0
        while i < len(unrun) and unrun[i][0] < hi:
            total += max(0, min(hi, unrun[i][1]) - max(lo, unrun[i][0]))
            i += 1
        if total:
            out.append({"addr": hex(lo), "length": hi - lo, "unrun_bytes": total, "source": source})
    return {"status": "ok", "ranges": out}


def show(found: dict) -> None:
    if found["status"] != "ok":
        print(f"  warning: unrun-code check skipped ({found['status']})")
    for r in found["ranges"]:
        print(f"  WARNING untested code: {r['addr']} +{r['length']} ({r['source']}) changes {r['unrun_bytes']} bytes of stock code "
              "that no standard scenario or test executes")
