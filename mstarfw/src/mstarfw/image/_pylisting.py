"""The original pure-Python `Listing`, kept unchanged as the oracle for the faster implementations.

The constants it reads are imported from `transfer.py`. The tests compare the memoised Python `Listing` and the Rust core against it:
`mstarfw/tests/test_listing_core.py`. It is not used by the tools.
"""

from __future__ import annotations

import bisect
import re
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path

N = 4
BRANCH = re.compile(r"^(j|jal|jr|jalr|bf|bnf|b(eq|ne|gt|ge|lt|le|gtu|geu|ltu|leu)\w*)$")
MEM = re.compile(r"^(-?0x[0-9a-f]+)\((r\d+)\)$")
HEXI = re.compile(r"^-?0x[0-9a-f]+$")


class PyListing:
    """Parsed listing: parallel arrays of address, mnemonic (width prefix dropped) and operands; nops dropped."""

    def __init__(self, lines: Iterable[str]):
        self.addr: list[int] = []
        self.mn: list[str] = []
        self.ops: list[list[str]] = []
        for line in lines:
            a, _, text = line.partition(": ")
            mn, _, rest = text.strip().partition(" ")
            if mn[:3] in ("bt.", "bn.", "bg."):
                mn = mn[3:]
            if not mn or mn.startswith("nop"):
                continue
            try:
                self.addr.append(int(a, 16))
            except ValueError:
                continue
            self.mn.append(mn)
            self.ops.append(rest.strip().split(",") if rest.strip() else [])
        self.hash = [self._h(i) for i in range(len(self.addr))]

    @classmethod
    def read(cls, path: str | Path) -> "PyListing":
        with open(path, encoding="utf-8", errors="replace") as f:
            return cls(f)

    def _h(self, i: int) -> int:
        mn, toks = self.mn[i], []
        for o in self.ops[i]:
            m = MEM.match(o)
            if m:
                toks.append(("M", int(m[1], 16) if abs(int(m[1], 16)) <= 0xFF else "K", m[2]))
            elif HEXI.match(o):
                toks.append(int(o, 16) if abs(int(o, 16)) <= 0xFF else "I")
            elif BRANCH.match(mn) and re.fullmatch(r"[0-9a-f]+", o) and not re.fullmatch(r"r\d+", o):
                toks.append("T")
            else:
                toks.append(o)
        return hash((mn, tuple(toks)))

    def __len__(self) -> int:
        return len(self.addr)

    def index_of(self, addr: int) -> int | None:
        i = bisect.bisect_left(self.addr, addr)
        return i if i < len(self.addr) and self.addr[i] == addr else None

    def ngram_index(self, cap: int = 6) -> dict[int, list[int]]:
        d: dict[int, list[int]] = defaultdict(list)
        h = self.hash
        for i in range(len(h) - N + 1):
            lst = d[hash(tuple(h[i:i + N]))]
            if len(lst) <= cap:
                lst.append(i)
        return {k: v for k, v in d.items() if len(v) <= cap}
