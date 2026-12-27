"""The sections of a report that is kept to yourself: `mstarfw report` without `--share`.

Each function asks the readers behind the existing commands and turns their answers into rows. What they leave closed stays closed.
The page for others is made in `report_share`, from other code: nothing written here gets into it.
"""

from __future__ import annotations

import shlex
from collections import Counter
from typing import Any

from mstarfw.core.errors import FormatError, MstarfwError
from mstarfw.formats import edid, menutext, osdtext
from mstarfw.formats.stringset import StringSet
from mstarfw.image import anatomy, codescan, components, ddcref, flashmap, guide, leftout, report_map, toolchain
from mstarfw.image.facts import capability
from mstarfw.image.report_page import INFERRED, READ, SURE, UNKNOWN, Facts, Grid, Lines, Map, Nothing, Piece, Row, Spec, Step, Text
from mstarfw.image.report_source import DUMP, UPDATE, Source

FIRST_TEXTS = 12
LONGEST = 160
KIND_WORDS = {UPDATE: "an update file: both checksums are right and nothing follows them", DUMP: "a copy of a whole flash chip, by its size",
              "unproven": "not certain: an update file, or a copy of (part of) a flash chip"}
SAMPLE_ONLY = ("0827",)  # a small second set, on monitors that keep their own menu text in the application
SAFETY = {"read-only": "only read", "writes-state": "change something", "dangerous": "dangerous", "unclassified": "not known"}


def _more(*commands: tuple[str, str]) -> Any:
    """Steps that name the file: `FILE` in a command stands for its path."""
    return lambda src: [Step(c.replace("FILE", shlex.quote(str(src.path))), why) for c, why in commands]


def what(src: Source) -> list[Any]:
    doc = src.triage
    rows = [Row("File name", src.path.name), Row("Size in bytes", len(src.whole), READ), Row("SHA-256", doc["input"]["sha256"], READ)]
    if len(src.data) != len(src.whole):
        rows += [Row("Firmware in it, size in bytes", len(src.data), READ), Row("SHA-256 of that firmware", src.digest, READ)]
    items: list[Any] = [Text(doc["guide"]["says"])]
    if src.case in guide.IMAGE_CASES or src.case == "partial":
        rows.append(Row("Kind", KIND_WORDS[src.kind], INFERRED))
        found = src.check.findings
        bad = [f for f in found if f.level in ("warn", "fail")]
        result = "damaged" if any(f.level == "fail" for f in bad) else "whole, with warnings" if bad else "whole: every check passed"
        rows.append(Row("Condition", result, READ))
        items.append(Facts(rows))
        if bad:
            items.append(Grid("What the check found", ["result", "check", "meaning"], [[f.level, f.code, f.message] for f in bad]))
    else:
        items.append(Facts(rows))
        if len(doc["images"]) or doc["tree"].get("children"):
            items.append(Grid("What is in the package", ["name", "kind", "bytes"], _members(doc["tree"])[:60]))
    if doc["guide"]["notes"]:
        items += [Text(n) for n in doc["guide"]["notes"]]
    return items


def _members(node: dict[str, Any], depth: int = 0) -> list[list[Any]]:
    out = []
    for c in node.get("children", []):
        out += [["· " * depth + c["name"], c["kind"], c["size"]], *_members(c, depth + 1)]
    return out


def what_steps(src: Source) -> list[Step]:
    steps = [Step(s["command"], s["why"]) for s in src.triage["guide"]["steps"]]
    path = shlex.quote(str(src.path))
    return [Step(f"mstarfw triage {path}", "the same, with every detail"), *([Step(f"mstarfw check {path}", "every checksum and size")] if src.case in guide.IMAGE_CASES else []), *steps]


def flash(src: Source) -> list[Any]:
    ext = flashmap.extents(src.parsed)
    held = {r["part"]: r for r in src.entry["layout"]}
    pieces = [Piece(report_map.kind_of(e), e["name"].removeprefix("partition "), e["offset"], e["length"]) for e in ext]
    rows = [[e["name"], report_map.KINDS[p.kind], f"{e['offset']:#x}", f"{e['offset'] + e['length']:#x}", e["length"], e["inflated"],
             held[e["part"]]["holds"] if e["part"] in held else e["note"]] for e, p in zip(ext, pieces, strict=True)]
    t = flashmap.totals(ext, len(src.data))
    return [Map(pieces, len(src.data)), Grid("Every stretch", ["name", "kind", "from", "to", "bytes", "unpacked", "holds"], rows, "stretch"),
            Facts([Row("Bytes in use", t["used"]), Row("Empty bytes", t["free_erased"])])]


def parts(src: Source) -> list[Any]:
    im = src.entry
    rows = [Row("Chip", im["soc"]["guess"], SURE[im["soc"]["grade"]])]
    dates = im["build_dates"]
    rows += [Row("Start-up code built", d, READ) for d in dates["boot"]] + [Row("Standby program built", d, READ) for d in dates["standby"]]
    tags = im["strings"].get("version_tags")
    rows += [Row("Version names in the program", ", ".join(tags), READ)] if tags else []
    tools = toolchain.summary(toolchain.scan(src.data))
    rows += [Row(name, ", ".join(tools[k][:4]), READ) for name, k in (("Compiler", "compiler"), ("Libraries", "rtos_libs"), ("Dates in the code", "build_dates")) if tools[k]]
    if src.case == "partial":
        return [Facts(rows), Text("The other parts it names are not listed, because the image is damaged or cut short.")]
    found = components.gather(src.data)
    listed = [[c.category, c.name, c.detail, SURE.get(c.evidence, UNKNOWN)] for c in found if c.presence != "candidate" and c.category != "edid"]
    maybe = sum(c.presence == "candidate" for c in found)
    items: list[Any] = [Facts(rows), Grid("What the firmware names", ["group", "name", "detail", "how sure"], listed)]
    if maybe:
        items.append(Text(f"{maybe} more names come from lists of parts that the firmware could work with. They do not say what is in the monitor."))
    return items


def edids(src: Source) -> list[Any]:
    plan, found = src.edids
    if not found:
        raise Nothing("No EDID was found in the places that were searched.")
    rows = [[r["name"], r["manufacturer"], r["product"], str(r["year"]), f"{r['size_cm'][0]} x {r['size_cm'][1]}", r["timings"][0]["mode"] if r["timings"] else None, r["count"],
             r["serial_class"]["class"]] for r in edid.summary([h.edid for h in found])]
    return [Grid(f"{len(found)} EDIDs, equal ones on one line", ["name", "maker", "product", "year", "size in cm", "first picture mode", "copies", "serial number"], rows),
            Text("The last column says whether a serial number is stored: none, a placeholder, or a value. The number itself is not shown."),
            Text(f"Searched: {', '.join(r.name for r in plan.regions)}. {len(plan.skipped)} other places were not searched.")]


def _short(text: str) -> str:
    return text if len(text) <= LONGEST else text[: LONGEST - 3] + "..."


def _own_part(src: Source) -> list[Any]:
    """The first texts of the menu's own partition, where there is one."""
    try:
        found = StringSet.load(src.path, view=True)
    except FormatError:
        return []
    if tuple(g.label for g in found.groups) == SAMPLE_ONLY:
        return []
    g = found.groups[0]
    texts = [t for i in range(g.count()) if g.status(0, i) == "literal" and (t := g.resolve(0, i)).strip()]
    return [Facts([Row("Where", f"in a part of their own ({g.label})", READ), Row("Languages", len(g.langs), READ), Row("Texts in each", g.count(), READ)]),
            Lines(f"The first {min(len(texts), FIRST_TEXTS)}", [_short(t) for t in texts[:FIRST_TEXTS]])]


def menu(src: Source) -> list[Any]:
    app = src.application
    if items := _own_part(src):
        return items
    found = menutext.decode_tables(app, src.base)
    entries = [e for t in found["tables"] for e in t["languages"]]
    coded = [s.as_dict()["text"] for t in osdtext.find_coded_tables(app, 60, 8) for s in t["strings"]]
    if not entries and not coded:
        raise Nothing("No menu text was found. The firmware may keep it in a way that nobody here has seen.")
    items = [Facts([Row("Where", "inside the main program", READ), Row("Language tables", len(found["tables"]), READ), Row("Coded texts", len(coded), READ)])]
    if entries and found["decoded"]:
        first = [e for e in entries if e["language"].startswith("en")] or entries
        texts = [t for e in first for t in e["unicode"] if t.strip()]
        items.append(Lines(f"The first {min(len(texts), FIRST_TEXTS)} of the menu", [_short(t) for t in texts[:FIRST_TEXTS]]))
    elif entries:
        items.append(Text("The language tables use an alphabet that is not known, so their texts cannot be shown."))
    if coded:
        items.append(Lines(f"The first {min(len(coded), FIRST_TEXTS)} coded texts, often of the factory menu", [_short(t) for t in coded[:FIRST_TEXTS]]))
    return items


def menu_command(src: Source) -> str:
    """The command that lists the menu texts of this file."""
    own = {r["part"] for r in src.entry["layout"] if r["kind"] == "mst-strings"} - set(SAMPLE_ONLY)
    return "strings list" if own else anatomy.text_command(src.entry["text"]) or "app-strings list"


def ddc_family(src: Source) -> tuple[str, str] | None:
    """(family, what says so) when the factory messages of this file are known, so that `ddc list` has something to show."""
    try:
        return ddcref.detect_family(src.image)
    except MstarfwError:  # it cannot tell
        return None


def codes_command(src: Source) -> str:
    """The command that shows most of the control codes of this file."""
    return "ddc list FILE" if ddc_family(src) else "matrix FILE --only vcp"


def codes(src: Source) -> list[Any]:
    cap = capability(src.application)
    items: list[Any] = []
    if cap:
        items.append(Facts([Row("Model it gives", cap["model"], READ), Row("Codes it lists", len(cap["vcp_codes"]), READ), Row("The codes", " ".join(cap["vcp_codes"]), READ)]))
    if known := ddc_family(src):
        family, basis = known
        counts = Counter(r["safety"] for r in ddcref.rows(family))
        items.append(Grid(f"Factory messages known for this family ({ddcref.families()['families'][family]['name']}, from the {basis})", ["what they do", "messages"],
                          [[SAFETY[s], counts[s]] for s in ddcref.SAFETY if counts[s]]))
    if not items:
        raise Nothing("No list of control codes was found, and the family of the firmware is not one whose messages were worked out.")
    items.append(Text("Do not send a code to a monitor to find out what it does. Some factory messages erase the flash or change it, and some that look like questions write."))
    return items


def dimming(src: Source) -> list[Any]:
    found = src.zones
    if not found:
        raise Nothing("No settings for backlight zones were found. The monitor may have no zones, or keep the settings in another form.")
    c = found[0]
    return [Facts([Row("Backlight zones", c.zones, READ), Row("Zones across and down", f"{c.led[0]} x {c.led[1]}", READ),
                   Row("Measuring grid of the picture", f"{c.stats[0]} x {c.stats[1]}", READ), Row("Speed when it gets brighter", c.rise, INFERRED),
                   Row("Speed when it gets darker", c.fall, INFERRED), Row("Thresholds, low and high", f"{c.thr_lo} and {c.thr_hi}", INFERRED),
                   Row("Highest speed", c.max_speed, INFERRED), Row("Strength", c.global_strength, INFERRED), Row("Strength at start-up", c.boot_strength, INFERRED),
                   Row("Smoothing", c.style, READ)]),
            Text("These are settings in the program. They do not prove how many zones the panel has.")]


def code(src: Source) -> list[Any]:
    c = src.code
    kinds = Counter(s.kind for s in c.starts)
    return [Facts([Row("Main program, bytes", c.size, READ), Row("It runs at address", f"{c.base:#x}", {"fits": READ, "wrong": "looks wrong"}.get(c.fit.verdict, UNKNOWN)),
                   Row("Texts", len(c.texts), READ), Row("Texts whose user was found", len(c.used_texts), READ)]),
            Grid("Function starts", ["starts", "how they were found"], [[kinds[k], codescan.KIND_TEXT[k]] for k in codescan.KINDS]),
            Grid("Where the code lies", ["from", "to", "bytes"], [[f"{a:#x}", f"{b:#x}", b - a] for a, b, _ in c.areas])]


def code_steps(src: Source) -> list[Step]:
    steps = _more(("mstarfw code summary FILE", "the same, with what to look at first"))(src)
    example = src.code.example_text()
    if example:
        steps += [Step(f"{s.command} {shlex.quote(example)}", s.why) for s in _more(("mstarfw code refs FILE", "which code uses a text, here one as an example"))(src)]
    return steps


def project(src: Source) -> list[Any]:
    im, rows, items = src.entry, [], []
    for board in src.boards:
        level, missing = src.board_level(board)
        rows.append([board, LEVELS.get(level, level), missing or None, guide.monitor_page(src.repo, board)])
    if rows:
        items.append(Grid("Descriptions of this monitor in the project", ["name", "how far it got", "missing for more", "page"], rows))
    else:
        items.append(Text("The project has no description of this monitor yet. The reading commands work all the same; docs/tools/add-monitor.md says how to add one."))
    kinds = Counter(r["kind"] for r in im["layout"] if r["kind"])
    items.append(Grid("What the reading commands find in this file", ["what", "found"], [
        ["Parts with menu pictures", kinds["mst-bitmaps"]], ["Parts with menu texts", kinds["mst-strings"]], ["Fonts", kinds["tnof-font"]],
        ["Menu language tables in the program", im["text"]["language_tables"]], ["Coded texts in the program", im["text"]["coded_strings"]]]))
    items.append(Text("Reading a file is harmless. Only one Dell UP2718Q was ever written to; docs/safety.md says what can go wrong."))
    return items


LEVELS = {"-": "a description only", "identified": "it is recognised", "boots": "it starts in the emulator", "interactive": "it starts in the emulator, and its buttons work there",
          "patchable": "its files can be changed with the tool"}


def not_read(src: Source) -> list[Any]:
    img = src.image
    areas = leftout.of_file(img)
    t = leftout.table(areas)
    items: list[Any] = [Text(leftout.summary(areas))]
    if areas:
        items.append(Grid("Left out by mstarfw", t.columns, t.rows))
    items.append(Lines("Not searched for other reasons", leftout.not_covered(img)))
    items.append(Text("From closed start-up code, only chip names and build dates are taken. What you look for can be in a place that is marked as a precaution."))
    return items


SPECS = (
    Spec("what", "What this file is", "Whether it is firmware, for which kind of chip, and whether it is whole.", what, what_steps),
    Spec("map", "Map of the flash", "A monitor keeps its program and pictures in one memory chip, the flash. This is what lies where in this file.", flash,
         _more(("mstarfw map FILE", "the same as text"), ("mstarfw extract FILE --out out/my-parts", "the parts that may be read, as files and pictures"))),
    Spec("parts", "Chip, parts and dates", "The scaler is the monitor's main chip. The firmware names it, and often other parts too.", parts,
         _more(("mstarfw components FILE", "every name, with its place"), ("mstarfw toolchain FILE", "how the program was built"))),
    Spec("edids", "EDIDs", "An EDID is the short description a monitor sends to the computer: its name, size and picture modes. Firmware often holds examples of other monitors too.",
         edids, lambda src: _more(("mstarfw edid list FILE", "each one, with its place"), *(
             [] if (n := src.example_edid) is None else [(f"mstarfw edid dump FILE --index {n} -o my-edid.bin", "one of them as a file")]))(src)),
    Spec("menu", "First menu texts", "The words of the on-screen menu. They are a good way into a firmware: you know where you have seen them.", menu,
         lambda src: _more((f"mstarfw {menu_command(src)} FILE", "all texts"))(src)),
    Spec("codes", "Control codes", "A computer can change settings such as the brightness by sending the monitor short messages (DDC/CI).", codes,
         lambda src: _more(*([("mstarfw ddc list FILE", "each factory message and how safe it is")] if ddc_family(src) else []),
                           ("mstarfw matrix FILE --only vcp", "the codes the file lists"))(src)),
    Spec("dimming", "Dimming settings", "Some monitors light the picture with many zones, each dimmed by itself. These settings steer them.", dimming,
         lambda src: _more(("mstarfw fald info FILE", "all settings, with their places"))(src) if src.zones else []),
    Spec("code", "The main program", "How much code was found, and how many functions and texts.", code,
         code_steps),
    Spec("project", "What works with this monitor", "How far this project got with the monitor, and what its tools find in this file.", project,
         lambda src: [Step(s["command"], s["why"]) for s in src.entry.get("next_steps", [])]),
    Spec("not-read", "What was not read, and why",
         f"The tool leaves some places alone. {leftout.COPY.capitalize()}: {leftout.GRADES[leftout.COPY]}. {leftout.CAUTION.capitalize()}: {leftout.GRADES[leftout.CAUTION]}.", not_read,
         _more(("mstarfw list FILE", "the closed parts by place and size"),)),
)
