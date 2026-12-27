"""What a page of `mstarfw report` is made of: sections with rows, tables, texts and commands.

Plain data. Nothing here is HTML and nothing is escaped: `report_html` escapes every string it writes, so a text from a firmware file
can go into any field.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from mstarfw.core.errors import UnsupportedError

SHOWN, NOTHING, NOT_HERE, UNAVAILABLE, FAILED = "shown", "nothing found", "does not apply", "not available", "failed"
READ, INFERRED, UNKNOWN = "read from the file", "worked out", "not known"
SURE = {"[C]": READ, "[I]": INFERRED, "[U]": UNKNOWN}


class NotHere(Exception):
    """The section does not apply to this file. The message is one of this project's own sentences."""


class Nothing(Exception):
    """The section was looked for and there is nothing to show. Own sentence too."""


@dataclass(frozen=True)
class Row:
    name: str
    value: Any
    sure: str = ""


@dataclass
class Facts:
    rows: list[Row]


@dataclass
class Grid:
    caption: str
    columns: list[str]
    rows: list[list[Any]]
    anchors: str = ""  # row n gets the id `<anchors>-n`, for links from the map


@dataclass
class Text:
    text: str


@dataclass
class Lines:
    """Texts out of the file, one per line."""

    title: str
    lines: list[str]


@dataclass(frozen=True)
class Piece:
    """One stretch of the flash. `kind` is a key of `report_map.KINDS`."""

    kind: str
    name: str
    start: int
    size: int


@dataclass
class Map:
    pieces: list[Piece]
    size: int


@dataclass(frozen=True)
class Step:
    command: str
    why: str


@dataclass
class Section:
    ident: str
    title: str
    explain: str  # one or two sentences for a newcomer
    state: str = SHOWN
    message: str = ""
    items: list[Any] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)


@dataclass
class Page:
    title: str
    notes: list[str]
    sections: list[Section]


@dataclass(frozen=True)
class Spec:
    ident: str
    title: str
    explain: str
    build: Callable[[Any], list[Any]]
    steps: Callable[[Any], list[Step]] = lambda _src: []


def run(specs: Iterable[Spec], src: Any, *, details: bool) -> list[Section]:
    """Build every section by itself: one that fails says so, and the others follow. `details`: whether the page may repeat an
    error message, which can hold a path or a text from the file."""
    out = []
    for spec in specs:
        sec = Section(spec.ident, spec.title, spec.explain)
        try:
            sec.items = spec.build(src)
        except NotHere as e:
            sec.state, sec.message = NOT_HERE, str(e)
        except Nothing as e:
            sec.state, sec.message = NOTHING, str(e)
        except UnsupportedError as e:
            sec.state, sec.message = UNAVAILABLE, str(e) if details else "This computer lacks a part of the tool that the section needs."
        except Exception as e:  # noqa: BLE001 - the file may be damaged in any way, and the other sections must still be written
            sec.state = FAILED
            sec.message = "This section could not be made. The others are not affected." + (f" {type(e).__name__}: {e}" if details else "")
        try:
            sec.steps = spec.steps(src) if sec.state != NOT_HERE else []
        except Exception:  # noqa: BLE001 - advice only
            sec.steps = []
        out.append(sec)
    return out
