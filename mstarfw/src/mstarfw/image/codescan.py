"""Code in the application of any MStar image: where it lies, function starts, who uses a text or an address, and whether the
load address is right (the library behind `mstarfw code`).

The search is Rust (`emulator-rs/crates/mstar-codescan`, on the shared instruction decoder); there is no Python version of it, so
this module needs `mstar_native`. It reads the unpacked application and nothing else: no boot area, no 8051 program, no
partitions. Areas of the application that the protected-domain data lists as `hdcp` are blanked before the search and never
searched or named, and neither are the registers known to carry copy protection. Registers that are closed only as a
precaution are listed with that mark (`Code.precaution`). `image.leftout` says which they are; `Code.left_out`,
`Code.hidden` and `Code.hidden_calls` keep what a report has to say about them.

Addresses are run-time addresses: application offset + load address. Everything is found in the file itself; no address of
one monitor is used for another. Read only; nothing here prints.
"""

from __future__ import annotations

import re
from array import array
from bisect import bisect_right
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

from mstarfw.core import containers
from mstarfw.core.errors import MstarfwError, RefusedError, UnsupportedError
from mstarfw.image import identify, leftout
from mstarfw.image.model import FirmwareImage

try:
    from mstar_native import _core as _native
except ImportError:  # pragma: no cover - depends on the environment
    _native = None

BUILD = "poetry run maturin develop -m mstar-py/Cargo.toml --release --locked"
KINDS = ("called", "pointer", "guess")
KIND_TEXT = {"called": "called by code that was found", "pointer": "its address is in the data or built by code",
             "guess": "looks like a function behind other code; nothing found refers to it"}
USES = ("builds it", "reads", "writes")
LABEL_SHIFT = containers.PREFIX_LENGTH  # an index label is the run-time address minus this (`image.ghidra_prepare`)
ENOUGH = 8  # fewer landings than this prove nothing
LONGEST_EXAMPLE = 30  # characters
NOT_AN_EXAMPLE = re.compile(r"hdcp|ake_?send|cipher|crypt|secur|drm", re.I)
CLEAR = 2  # one load address must beat the other by this factor


@dataclass(frozen=True)
class Start:
    address: int
    end: int
    kind: str
    stack: bool

    @property
    def size(self) -> int:
        return self.end - self.address


@dataclass(frozen=True)
class Text:
    address: int
    text: str

    @property
    def end(self) -> int:
        return self.address + len(self.text)


@dataclass(frozen=True)
class Use:
    """An instruction (`how`: one of USES, `calls`, `jumps`) or a data word (`how`: `data word`) that refers to an address."""

    at: int
    target: int
    how: str
    via: int | None = None  # the list of addresses through which the code gets there


@dataclass(frozen=True)
class Fit:
    built: int
    texts: int
    hits: int
    other: int  # the best other load address
    other_hits: int

    @property
    def verdict(self) -> str:
        """fits | wrong | unclear."""
        if self.hits >= ENOUGH and self.hits >= CLEAR * self.other_hits:
            return "fits"
        if self.other_hits >= ENOUGH and self.other_hits >= CLEAR * max(self.hits, 1):
            return "wrong"
        return "unclear"


def native() -> Any:
    if not hasattr(_native, "code_scan"):
        raise UnsupportedError(f"`mstarfw code` needs the compiled module mstar_native, which is {'too old' if _native else 'not built'}. "
                               f"With Rust installed, build it in the repository folder: {BUILD}")
    return _native


def _rows(raw: bytes, width: int) -> list[tuple[int, ...]]:
    values = array("I", raw)
    return list(zip(*(values[i::width] for i in range(width)), strict=True))


class Code:
    """The scan of one application."""

    def __init__(self, app: bytes, base: int, areas: list[leftout.Area]):
        self.base, self.size, self.left_out = base, len(app), areas
        blank = leftout.blank(app, areas)
        raw = native().code_scan(blank, base, [(a.start, a.end) for a in areas])
        self.areas = [(base + a, base + b, reached) for a, b, reached in _rows(raw["areas"], 3)]
        self.starts = [Start(base + a, base + e, KINDS[k], bool(s)) for a, e, k, s in _rows(raw["starts"], 4)]
        self.texts = [Text(base + a, blank[a:e].decode("ascii")) for a, e in _rows(raw["texts"], 2)]
        self.calls = [Use(base + a, base + b, "jumps" if j else "calls") for a, b, j in _rows(raw["calls"], 3)]
        self.calls_outside: int = raw["calls_outside"]
        inward = raw.get("calls_closed")  # an older mstar_native does not give it
        self.calls_counted = inward is not None
        self._inward = [(base + a, why) for a, b, _ in _rows(inward or b"", 3) if (why := self.closed(base + b)) is not None]
        self.words = [Use(base + a, base + b, "data word", base + t) for a, b, t in _rows(raw["pointers"], 3)]
        rows = _rows(raw["refs"], 3)
        closed = {v: why for v in {r[1] for r in rows} if (why := self.closed(v)) is not None}
        self.refs = [Use(base + a, v, USES[k]) for a, v, k in rows if v not in closed]
        self.hidden = [(base + a, closed[v]) for a, v, _ in rows if v in closed]  # (instruction, (what, grade)): counted, never listed
        self.fit = Fit(*raw["fit"])
        self._places = [s.address for s in self.starts]

    def closed(self, address: int) -> tuple[str, str] | None:
        """(plain words, grade) of the left-out area or register at `address`; None when its uses are listed."""
        area = leftout.at(self.left_out, leftout.APPLICATION, address - self.base)
        if area is not None:
            return area.what, area.grade
        why = leftout.register(address)
        return why if why is not None and why[1] == leftout.COPY else None

    def precaution(self, address: int) -> str | None:
        """What the register at `address` is, where it is closed only as a precaution: its uses are listed, with that mark."""
        why = None if self.closed(address) else leftout.register(address)
        return None if why is None else why[0]

    def hidden_uses(self, start: int | None = None, end: int = 0) -> list[dict[str, Any]]:
        """The references that are not listed, counted: all, or those of the code in `[start, end)`."""
        return leftout.count_uses(why for at, why in self.hidden if start is None or start <= at < end)

    def hidden_calls(self, start: int | None = None, end: int = 0) -> list[dict[str, Any]]:
        """The calls and jumps into left-out areas, counted like `hidden_uses`. Empty with an older module (`calls_counted`)."""
        return leftout.count_uses(why for at, why in self._inward if start is None or start <= at < end)

    def inside(self, address: int) -> bool:
        return self.base <= address < self.base + self.size

    def function(self, address: int) -> Start | None:
        """The function that holds `address`, as far as its code was found."""
        i = bisect_right(self._places, address) - 1
        return self.starts[i] if i >= 0 and address < self.starts[i].end else None

    def text_at(self, address: int) -> Text | None:
        i = bisect_right(self._text_places, address) - 1
        return self.texts[i] if i >= 0 and address < self.texts[i].end else None

    @cached_property
    def _text_places(self) -> list[int]:
        return [t.address for t in self.texts]

    def uses(self, start: int, end: int) -> list[Use]:
        """Everything that refers to an address in `[start, end)`: code, calls, data words, and code that uses the list of
        addresses in which such a word stands."""
        for a in (start, end - 1):
            if (why := self.closed(a)) is not None:
                raise RefusedError(f"{a:#x} is left out by mstarfw and not searched: {why[1]} ({why[0]})")
        out = [u for u in (*self.refs, *self.calls) if start <= u.target < end]
        words = [w for w in self.words if start <= w.target < end]
        for w in words:
            assert w.via is not None
            out += [Use(r.at, w.target, r.how, w.via) for r in self.refs if w.via <= r.target <= w.at]
        return sorted({*out, *words}, key=lambda u: (u.target, u.how == "data word", u.at, u.via or 0))

    @cached_property
    def used_texts(self) -> set[int]:
        """Addresses of the texts that code uses directly."""
        found = (self.text_at(r.target) for r in self.refs)
        return {t.address for t in found if t is not None}

    def example_text(self) -> str | None:
        return example_text([t.text for t in self.texts if t.address in self.used_texts])

    def find_texts(self, wanted: str, ignore_case: bool = False) -> list[Text]:
        fold = str.lower if ignore_case else str
        return [t for t in self.texts if fold(wanted) in fold(t.text)]

    def index_tsv(self, kinds: tuple[str, ...] = KINDS) -> str:
        """The function starts as an index that `ghidra prepare --index` and `where --index` read. `address` is the index
        label (run-time address minus 0x3800). Each left-out area is a row of its own, which says so."""
        lines = ["address\tsize\tname\tsubsystem\tconfidence\tevidence\tdetail\truntime"]
        rank = {"called": "high", "pointer": "medium", "guess": "low"}
        lines += [f"{s.address - LABEL_SHIFT:#010x}\t{s.size}\tfn_{s.address:08x}\tunknown\t{rank[s.kind]}\t{s.kind}\t{KIND_TEXT[s.kind]}\t{s.address:#010x}"
                  for s in self.starts if s.kind in kinds]
        lines += [f"{a.start + self.base - LABEL_SHIFT:#010x}\t{a.size}\tleft_out_{a.start + self.base:08x}\tunknown\tnone\tleft-out\t{a.sentence()}\t"
                  f"{a.start + self.base:#010x}" for a in self.left_out]
        return "\n".join(lines) + "\n"


def header_base(img: FirmwareImage) -> int:
    """Where the image's own descriptor puts the application (`containers.app_base`)."""
    return containers.app_base(img.desc)


def example_text(texts: list[str]) -> str | None:
    """The text to suggest for a first `code refs`: a readable one, and not one about copy protection."""
    good = [t for t in texts if t.isprintable() and len(t) <= LONGEST_EXAMPLE and "0x" not in t and not NOT_AN_EXAMPLE.search(t)]
    return max(good, key=len, default=None)


def read(path: str | Path, member: str | None = None, base: int | None = None) -> tuple[Code, int]:
    """(the scan of a firmware file, the load address its descriptor gives). `base` replaces that address."""
    native()  # say so before a long read
    data = identify.read_firmware(path, member)
    img = FirmwareImage.view_of(data)
    stated = header_base(img)
    used = stated if base is None else base
    if not 0 <= used <= 0xFFFFFFFF - len(img.app.content):
        raise MstarfwError(f"{used:#x} is not a load address for an application of {len(img.app.content):#x} bytes")
    return Code(img.app.content, used, leftout.application(data, len(img.app.content), img.source_sha256)), stated
