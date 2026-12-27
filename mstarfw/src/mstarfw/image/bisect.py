"""Patch bisect: which edit of a patch set first breaks the emulated boot?

A candidate is the first k edits of the patch (in file order) applied to the original image; `breaks(k)` says whether the
emulator run of that candidate stops early (a fault, or the strict register table refusing an access). The search keeps two
measured facts, `lo` edits pass and `hi` edits break, and halves the gap, so a patch of n edits needs at most
ceil(log2 n) runs after the one run of the full set. The result is sound without any monotonicity assumption: edit `hi` is
the first one whose addition turns a passing prefix into a breaking one. When breakage needs an earlier edit as well (an
interaction), `alone` (one more run: the culprit by itself) tells the two cases apart.

Pure logic here; the run of one candidate is injected (the command builds it on `impact.trace`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

Breaks = Callable[[int], tuple[bool, str]]  # k edits applied -> (broken, one-line reason)


@dataclass
class Step:
    edits: int  # the first `edits` edits were applied
    broken: bool
    note: str
    purpose: str  # "full set" | "bisect" | "baseline" | "culprit alone"


@dataclass
class Result:
    n: int
    steps: list[Step] = field(default_factory=list)
    culprit: int | None = None  # 1-based index of the first breaking edit
    alone: bool | None = None  # the culprit breaks by itself (None: not asked)
    status: str = "clean"  # clean (full set passes) | found | baseline-broken

    @property
    def runs(self) -> int:  # runs of the search itself (baseline and the optional alone check are extra)
        return sum(s.purpose in ("full set", "bisect") for s in self.steps)

    @property
    def bound(self) -> int:
        return max(0, (self.n - 1).bit_length()) + 1  # ceil(log2 n) + 1


def search(n: int, breaks: Breaks, *, baseline: bool = True, alone: Callable[[int], tuple[bool, str]] | None = None) -> Result:
    """Find the first breaking edit among `n` ordered edits. `breaks(0)` is the unpatched image (checked first when `baseline`)."""
    res = Result(n)
    cache: dict[int, tuple[bool, str]] = {}

    def run(k: int, purpose: str) -> bool:
        if k not in cache:
            cache[k] = breaks(k)
            res.steps.append(Step(k, cache[k][0], cache[k][1], purpose))
        return cache[k][0]

    if baseline and run(0, "baseline"):
        res.status = "baseline-broken"
        return res
    if n < 1 or not run(n, "full set"):
        return res
    lo, hi = 0, n  # lo edits pass (0 = the unpatched image), hi edits break
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if run(mid, "bisect"):
            hi = mid
        else:
            lo = mid
    res.status, res.culprit = "found", hi
    if alone is not None:
        broken, note = alone(hi)
        res.alone = broken
        res.steps.append(Step(hi, broken, note, "culprit alone"))
    return res
