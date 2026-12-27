"""The report for other people: `mstarfw report --share`.

An allow list, not a clean-up. The page is made from `Safe` alone, and `Safe` takes a value only under a name listed here and only
when it passes that name's check: a number, a word from a fixed list, a chip name, the hash of an update file. There is no name for a
text from the firmware, a file name, a path, a date or a serial number, so none can get in, whatever a file holds. An error message
is never repeated, because it can hold a path.

The hash is given for a file that is proven to be an update file, by its own bytes or by the public catalogue (`report_source.kind_of`). A copy of a flash chip has a hash that
belongs to one monitor, so for a copy, and for a file nobody can be sure about, there is none.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from typing import Any

from mstarfw.core.errors import MstarfwError
from mstarfw.formats import edid
from mstarfw.image import anatomy, codescan, ddcref, flashmap, guide, leftout, report_map
from mstarfw.image import report_sections as full
from mstarfw.image.facts import capability
from mstarfw.image.report_page import Facts, Grid, Map, Nothing, Piece, Row, Spec, Step, Text
from mstarfw.image.report_source import UPDATE, Source

CASES = {"known-monitor": "a whole MStar firmware image", "unknown-monitor": "a whole MStar firmware image", "partial": "part of an MStar image, or a damaged one",
         "package": "a package", "resource": "one part taken out of an MStar image", "old-mstar": "a program for an 8051 processor",
         "other-maker": "firmware for another maker's chip", "unknown": "not recognised", guide.NOT_FIRMWARE: "not firmware"}
MONITORS = ("cooler-master-gp27u", "dell-s718ql", "dell-up2718q", "dell-up3218k", "dough-spectrum-one", "hp-u28", "ktc-m27p20p", "lg", "samsung-odyssey-g5")
CONDITIONS = ("whole", "warnings", "damaged")
HOLDS = {"mst-bitmaps": "menu pictures", "mst-strings": "menu texts", "tnof-font": "font"}
PLACES = {leftout.APPLICATION: "main program, unpacked", leftout.FILE: "file"}
VERDICTS = {"fits": "yes", "wrong": "no", "unclear": "cannot tell"}


def number(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 1 << 32


def maybe(check: Callable[[Any], bool]) -> Callable[[Any], bool]:
    return lambda v: v is None or check(v)


def one_of(words: Any) -> Callable[[Any], bool]:
    known = frozenset(words)
    return lambda v: isinstance(v, str) and v in known


def shaped(pattern: str) -> Callable[[Any], bool]:
    return lambda v: isinstance(v, str) and re.fullmatch(pattern, v) is not None


part_id = shaped(r"[0-9a-f]{4}")
VALUES: dict[str, Callable[[Any], bool]] = {
    "case": one_of(CASES), "size": number, "sha256": shaped(r"[0-9a-f]{64}"), "condition": one_of(CONDITIONS), "warnings": number, "failures": number,
    "chip": shaped(r"MST9U\d{0,2}"), "edids": number, "edids_distinct": number, "text_parts": number, "text_languages": number, "text_tables": number,
    "coded_texts": number, "codes": number, "family": one_of(ddcref.FAMILIES), "zones_across": number, "zones_down": number,
    "program": number, "address_fits": one_of(VERDICTS), "texts": number, "areas": number,
}
TABLES: dict[str, tuple[Callable[[Any], bool], ...]] = {
    "map": (one_of(report_map.KINDS), maybe(part_id), number, number, maybe(number), maybe(one_of(HOLDS)), number),
    "messages": (one_of(ddcref.SAFETY), number),
    "starts": (one_of(codescan.KINDS), number),
    "monitors": (one_of(MONITORS), one_of(full.LEVELS)),
    "left_out": (one_of(PLACES), maybe(part_id), number, number, one_of(leftout.GRADES)),
}


class Safe:
    """Everything that may be on the page. A value that is not on the list is refused, and with it its section."""

    def __init__(self) -> None:
        self.values: dict[str, Any] = {}
        self.tables: dict[str, list[tuple[Any, ...]]] = {}

    def put(self, **values: Any) -> None:
        for name, v in values.items():
            if name not in VALUES or not VALUES[name](v):
                raise ValueError("not on the list of what may be shared")
            self.values[name] = v

    def add(self, table: str, *row: Any) -> None:
        checks = TABLES.get(table)
        if checks is None or len(row) != len(checks) or not all(check(v) for check, v in zip(checks, row, strict=True)):
            raise ValueError("not on the list of what may be shared")
        self.tables.setdefault(table, []).append(row)

    def rows(self, table: str) -> list[tuple[Any, ...]]:
        return self.tables.get(table, [])


# -- reading: from the file into `Safe` ---------------------------------------------------------------------------------------


def _what(src: Source, safe: Safe) -> None:
    safe.put(case=src.case, size=len(src.data))
    if src.kind == UPDATE:
        safe.put(sha256=src.digest)
    if src.case in (*guide.IMAGE_CASES, "partial"):
        levels = Counter(f.level for f in src.check.findings)
        safe.put(warnings=levels["warn"], failures=levels["fail"], condition="damaged" if levels["fail"] else "warnings" if levels["warn"] else "whole")


def _map(src: Source, safe: Safe) -> None:
    held = {r["part"]: r for r in src.entry["layout"]}
    safe.put(size=len(src.data))
    for e in flashmap.extents(src.parsed):
        after = e["name"] == "after trailer"  # in a copy of a chip, a monitor's own settings lie there: not even whether it is empty
        r = held.get(e["part"], {})
        holds = r.get("kind") if r.get("kind") in HOLDS else None
        safe.add("map", "other" if after else report_map.kind_of(e), None if e["part"] == "application" else e["part"], e["offset"], e["length"], e["inflated"],
                 holds, r.get("items", 0) if holds else 0)


def _chip(src: Source, safe: Safe) -> None:
    chip = src.entry["soc"]["guess"]
    if not VALUES["chip"](chip):
        raise Nothing("The start-up code does not name the chip.")
    safe.put(chip=chip)


def _edids(src: Source, safe: Safe) -> None:
    _, found = src.edids
    safe.put(edids=len(found), edids_distinct=len(edid.summary([h.edid for h in found])))


def _menu(src: Source, safe: Safe) -> None:
    own = [r for r in src.entry["layout"] if r["kind"] == "mst-strings"]
    text = anatomy.app_text(src.application, src.base)
    safe.put(text_parts=len(own), text_tables=text["language_tables"], coded_texts=text["coded_strings"], text_languages=len(text["languages"]))


def _codes(src: Source, safe: Safe) -> None:
    safe.put(codes=len(capability(src.application).get("vcp_codes", [])))
    try:
        family = ddcref.detect_family(src.image)[0]
    except MstarfwError:  # it cannot tell
        return
    safe.put(family=family)
    for kind, n in Counter(r["safety"] for r in ddcref.rows(family)).items():
        safe.add("messages", kind, n)


def _dimming(src: Source, safe: Safe) -> None:
    found = src.zones
    if not found:
        raise Nothing("No settings for backlight zones were found.")
    safe.put(zones_across=found[0].led[0], zones_down=found[0].led[1])


def _code(src: Source, safe: Safe) -> None:
    c = src.code
    safe.put(program=c.size, address_fits=c.fit.verdict, texts=len(c.texts))
    kinds = Counter(s.kind for s in c.starts)
    for k in codescan.KINDS:
        safe.add("starts", k, kinds[k])


def _project(src: Source, safe: Safe) -> None:
    for board in src.boards:
        page = guide.monitor_page(src.repo, board) or ""
        name = "dell-up2718q" if page == "docs/dell-up2718q/index.md" else page.removeprefix("docs/monitors/").removesuffix(".md")
        if name in MONITORS:  # a description of the user's own can have any name
            safe.add("monitors", name, src.board_level(board)[0])


def _not_read(src: Source, safe: Safe) -> None:
    areas = leftout.of_file(src.image)
    safe.put(areas=len(areas))
    for a in areas:
        ident = re.match(r"partition ([0-9a-f]{4}),", a.what)
        safe.add("left_out", a.space, ident[1] if ident else None, a.start, a.size, a.grade)


# -- writing: from `Safe` onto the page ---------------------------------------------------------------------------------------


def _facts(safe: Safe, **names: str) -> Facts:
    return Facts([Row(label, safe.values[name]) for name, label in names.items() if name in safe.values])


def _show_what(safe: Safe) -> list[Any]:
    v = safe.values
    rows = [Row("Kind", CASES[v["case"]]), Row("Size in bytes", v["size"])]
    if "sha256" in v:
        rows.append(Row("SHA-256", v["sha256"]))
    if "condition" in v:
        rows += [Row("Condition", v["condition"]), Row("Warnings", v["warnings"]), Row("Failures", v["failures"])]
    why = [] if "sha256" in v else [Text("No hash is given. This may be a copy of a flash chip, or cannot be told from one, and the hash of such a copy belongs to one monitor.")]
    return [Facts(rows), *why]


def _show_map(safe: Safe) -> list[Any]:
    pieces, rows = [], []
    for kind, ident, start, size, unpacked, holds, items in safe.rows("map"):
        name = ident or report_map.KINDS[kind]
        pieces.append(Piece(kind, name, start, size))
        rows.append([name, report_map.KINDS[kind], f"{start:#x}", size, unpacked, HOLDS.get(holds), items or None])
    return [Map(pieces, safe.values["size"]), Grid("Every stretch", ["name", "kind", "from", "bytes", "unpacked", "holds", "how many"], rows, "stretch")]


def _show_codes(safe: Safe) -> list[Any]:
    items: list[Any] = [_facts(safe, codes="Codes the file lists", family="Family of the factory messages")]
    if rows := safe.rows("messages"):
        items.append(Grid("Factory messages known for this family", ["what they do", "messages"], [[full.SAFETY[s], n] for s, n in rows]))
    return items


def _show_code(safe: Safe) -> list[Any]:
    rows = [Row("Main program, bytes", safe.values["program"]), Row("Its load address fits", VERDICTS[safe.values["address_fits"]]), Row("Texts", safe.values["texts"])]
    return [Facts(rows), Grid("Function starts", ["starts", "how they were found"], [[n, codescan.KIND_TEXT[k]] for k, n in safe.rows("starts")])]


def _show_project(safe: Safe) -> list[Any]:
    if not safe.rows("monitors"):
        return [Text("No description that comes with the project matches this file.")]
    return [Grid("Descriptions of this monitor in the project", ["monitor", "how far it got"], [[m, full.LEVELS[n]] for m, n in safe.rows("monitors")])]


def _show_not_read(safe: Safe) -> list[Any]:
    rows = [[PLACES[s], p, f"{at:#x}", size, grade, leftout.GRADES[grade]] for s, p, at, size, grade in safe.rows("left_out")]
    return [_facts(safe, areas="Areas left out")] + ([Grid("Left out by mstarfw", ["in", "partition", "from", "bytes", "grade", "meaning"], rows)] if rows else [])


Read, Show = Callable[[Source, Safe], None], Callable[[Safe], list[Any]]
MAKE: dict[str, tuple[Read, Show]] = {
    "what": (_what, _show_what), "map": (_map, _show_map), "parts": (_chip, lambda s: [_facts(s, chip="Chip")]),
    "edids": (_edids, lambda s: [_facts(s, edids="EDIDs", edids_distinct="Different ones")]),
    "menu": (_menu, lambda s: [_facts(s, text_parts="Parts that hold only menu texts", text_tables="Language tables in the main program",
                                      text_languages="Languages recognised in them", coded_texts="Coded texts in the main program")]),
    "codes": (_codes, _show_codes), "dimming": (_dimming, lambda s: [_facts(s, zones_across="Zones across", zones_down="Zones down")]),
    "code": (_code, _show_code), "project": (_project, _show_project), "not-read": (_not_read, _show_not_read),
}
# Depends on the file: one of a few fixed commands, or none where it would find nothing (`src.code` raises where the module is missing).
CHOSEN: dict[str, Callable[[Source], str | None]] = {
    "menu": lambda src: full.menu_command(src) + " FILE", "codes": full.codes_command, "dimming": lambda src: "fald info FILE" if src.zones else None,
    "code": lambda src: "code summary FILE" if src.code else None}
TITLES = {"parts": "Chip", "menu": "Menu texts"}
COMMANDS = {"what": "triage FILE", "map": "map FILE", "parts": "components FILE", "edids": "edid list FILE",
            "project": "triage FILE", "not-read": "list FILE"}


def _spec(s: Spec) -> Spec:
    read, show = MAKE[s.ident]

    def build(src: Source) -> list[Any]:
        safe = Safe()
        read(src, safe)
        return show(safe)  # it gets nothing but `safe`

    def steps(src: Source) -> list[Step]:
        command = COMMANDS.get(s.ident) or CHOSEN[s.ident](src)
        return [Step(f"mstarfw {command}", "for someone who has the same file")] if command else []

    return Spec(s.ident, TITLES.get(s.ident, s.title), s.explain, build, steps)


SPECS = tuple(_spec(s) for s in full.SPECS)
