#!/usr/bin/env python3
"""Write docs/dell-up2718q/functions.md and the pages beside it. Needs no firmware and opens no device.

  poetry run python scripts/gen_function_reference.py           write the pages
  poetry run python scripts/gen_function_reference.py --check   write nothing; exit 1 if a page is out of date

Names, addresses and confidence: compiler/patchkit (functions.tsv, stock/stock_up2718q.tsv, stock/api.toml). Descriptions of the
checked entries: scripts/function_notes.toml. What is left out or marked: scripts/function_flags.tsv and the protected-area data.
"""

import argparse
import csv
import json
import re
import sys
import tomllib
from pathlib import Path

import docblocks

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "compiler/patchkit"))
import gen_stock  # noqa: E402

COMMAND = "poetry run python scripts/gen_function_reference.py"
FUNCTIONS = "compiler/patchkit/functions.tsv"
TABLE = "compiler/patchkit/stock/stock_up2718q.tsv"
API = "compiler/patchkit/stock/api.toml"
NOTES = "scripts/function_notes.toml"
FLAGS = "scripts/function_flags.tsv"
DOMAINS = "mstarfw/src/mstarfw/data/protected_domains/dell-up2718q.json"
PROSE = "scripts/function_reference_index.md"
INDEX = "docs/dell-up2718q/functions.md"
FOLDER = "docs/dell-up2718q/functions"
RAM_END = 0x800000  # end of the main program's working memory
SHIFT = gen_stock.SHIFT  # run-time address = address in functions.tsv + SHIFT

# page -> (title, subsystems of functions.tsv)
PAGES = {
    "menu": ("Menu logic", ("osd_menu",)),
    "drawing": ("Menu drawing and fonts", ("osd_ui", "font")),
    "video": ("Video path and timing", ("video_pipeline", "video_timing")),
    "colour": ("Colour, HDR and calibration", ("color_hdr", "calibration")),
    "inputs": ("Inputs and control messages", ("input_source", "ddc_vcp")),
    "hardware": ("Hardware access, flash and settings memory", ("hardware_io", "spi_flash", "settings_store")),
    "system": ("Start-up, memory, sound and library", ("core_init", "memory_alloc", "compression", "libc", "os_abstraction",
                                                       "dispatch", "debug_console", "fault_handling", "audio")),
    "unsorted": ("Part not known", ("unknown",)),
}
SUBSYSTEMS = {
    "osd_menu": "Menu logic", "osd_ui": "Menu drawing", "font": "Fonts", "video_pipeline": "Video path",
    "video_timing": "Video timing", "color_hdr": "Colour and HDR", "calibration": "Calibration", "input_source": "Inputs",
    "ddc_vcp": "Control messages", "hardware_io": "Hardware access", "spi_flash": "Flash chip",
    "settings_store": "Settings memory", "core_init": "Start-up", "memory_alloc": "Memory", "compression": "Unpacking",
    "libc": "C library", "os_abstraction": "Timers, interrupts and locks", "dispatch": "Dispatch",
    "debug_console": "Debug printing", "fault_handling": "Fault handling", "audio": "Sound", "unknown": "Part not known",
    "secure or power-save": "Secure or power saving",
}
BASIS = (  # what the name rests on, from the start of the evidence text
    ("name: what it does, checked", "behaviour"), ("name: what it seems to do", "looks like it"),
    ("name: from its place in a table", "table of routines"), ("name: from the text it uses", "its texts"),
    ("name: from the functions around it", "neighbours"), ("name: from its callers", "callers"),
    ("name: from a similar function", "library match"), ("name: matched to a vendor library", "library match"),
    ("name: source not recorded", "not recorded"),
)


class DataError(SystemExit):
    pass


def tsv(path: Path) -> list[dict]:
    lines = [x for x in path.read_text(encoding="utf-8").splitlines() if x and not x.startswith("#")]
    return list(csv.DictReader(lines, delimiter="\t", quoting=csv.QUOTE_NONE))


def protected_ranges(root: Path) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """(copy protection, dangerous) ranges of the program, run-time addresses."""
    doc = json.loads((root / DOMAINS).read_text(encoding="utf-8"))
    ranges = doc["family_ranges"] + doc["dangerous_family_ranges"]
    code = [r for r in ranges if r["space"] == "ap-code"]
    return tuple([(int(r["start"], 16), int(r["end"], 16)) for r in code if r["domain"] == d] for d in ("hdcp", "dangerous"))


def overlaps(start: int, size: int, ranges: list[tuple[int, int]]) -> bool:
    return any(start < hi and lo < start + max(size, 1) for lo, hi in ranges)


def load(root: Path) -> dict:
    api = tomllib.loads((root / API).read_text(encoding="utf-8"))
    notes = tomllib.loads((root / NOTES).read_text(encoding="utf-8"))
    flags = {int(r["address"], 16): r["flag"] for r in tsv(root / FLAGS)}
    protected, dangerous = protected_ranges(root)
    low, high = api["image"]["base"], api["image"]["base"] + api["image"]["size"]
    index = {}
    for r in tsv(root / FUNCTIONS):
        address = int(r["address"], 16) + SHIFT
        if address in index or not low <= address < high:
            raise DataError(f"{FUNCTIONS}: {address:#x} appears twice or lies outside the program")
        size = int(r["size"])
        flag = flags.get(address, "")
        closed = (gen_stock.BARRED.search(r["subsystem"]) or gen_stock.BARRED.search(r["name"])
                  or overlaps(address, size, protected) or flag not in ("", "input-precaution"))
        mark = "†" if flag == "input-precaution" else ""
        mark += "‡" if overlaps(address, size, dangerous) else ""
        index[address] = {"size": size, "subsystem": r["subsystem"], "closed": bool(closed), "mark": mark,
                          "named": bool(r["name"]) and not re.fullmatch(r"(fn|sub)_[0-9a-f]+", r["name"])}

    checked = {int(e["address"]): e for kind in ("function", "data") for e in api[kind]}
    if len(checked) != len(api["function"]) + len(api["data"]):
        raise DataError(f"{API}: an address appears twice")
    functions = {e["address"] for e in api["function"]}
    for address, e in checked.items():
        # variables may lie in working memory above the program; functions may not
        if not (low <= address < high if address in functions else low <= address < RAM_END):
            raise DataError(f"{API} {e['name']}: {address:#x} is outside the program")
        if gen_stock.BARRED.search(e["name"]) or overlaps(address, 1, protected) or index.get(address, {}).get("closed"):
            raise DataError(f"{API} {e['name']}: protected, it cannot be listed")
    names = [e["name"] for e in api["function"]]
    grouped = [n for g in notes["group"] for n in g["names"]]
    if sorted(names) != sorted(grouped) or sorted(names) != sorted(notes["function"]):
        raise DataError(f"{NOTES}: the functions described and grouped are not those of {API}")
    if sorted(e["name"] for e in api["data"]) != sorted(notes["data"]):
        raise DataError(f"{NOTES}: [data] does not match the variables of {API}")

    rest, variables, seen = [], [], set()
    for r in tsv(root / TABLE):
        address, name = int(r["address"], 16), r["name"]
        if address in seen or not low <= address < (high if r["kind"] == "func" else RAM_END):
            raise DataError(f"{TABLE}: {address:#x} appears twice or lies outside the program")
        seen.add(address)
        if gen_stock.foreign(name.removeprefix("stock_")):
            raise DataError(f"{TABLE}: {name} looks like a name of the chip maker's software")
        if address in checked:
            continue
        if r["kind"] == "data":
            if not overlaps(address, int(r["size"]), protected) and not gen_stock.BARRED.search(name):
                variables.append(r)
            continue
        info = index.get(address)
        if info is None:
            raise DataError(f"{TABLE}: {name} is not in {FUNCTIONS}")
        if not info["closed"]:
            rest.append(r | info | {"at": address})
    return {"api": api, "notes": notes, "index": index, "rest": rest, "variables": variables}


def basis(evidence: str) -> str:
    for start, word in BASIS:
        if evidence.startswith(start):
            return word
    return "-" if evidence.startswith("name:") else "see the header"


def checked_page(data: dict, used: dict[str, list[str]]) -> str:
    api, notes = data["api"], data["notes"]
    by_name = {e["name"]: e for e in api["function"]}
    out = ["# Functions with a checked description", "",
           "The functions and variables of the Dell UP2718Q's program that have a typed prototype and were looked at closely, for "
           "calling from a patch. Read [how to use them](../functions.md) first. Addresses are for the program M2T102 only.", "",
           "**Call from** says where a call can be made: the [main loop](../../chip/running.md#the-main-loop) or an interrupt handler. "
           "\"Inferred\" means worked out from the code and not tried; \"not known\" means just that.", ""]
    for group in notes["group"]:
        out += [f"## {group['title']}", "", group["intro"], ""]
        for name in group["names"]:
            e, n = by_name[name], notes["function"][name]
            size = data["index"][e["address"]]["size"]
            params = ", ".join(e["params"]) or "void"
            mark = data["index"][e["address"]]["mark"]
            examples = ", ".join(f"`{p}`" for p in used.get(name, [])) or "None"
            out += [f"### stock_{name}", "",
                    "```c", f"{e['ret']} stock_{name}({params});", "```", "",
                    f"`{e['address']:#x}`, {size:,} bytes, **{e['confidence']}**{' ' + mark if mark else ''}. {n['does']}", "",
                    f"* **Arguments:** {n['args']}", f"* **Changes:** {n['changes']}", f"* **Call from:** {n['context']}",
                    f"* **Used in:** {examples}", ""]
    rows = [[f"`{e['address']:#x}`", f"`stock_{e['name']}`", f"`{e['type']}{e.get('dim', '')}`", e["confidence"], notes["data"][e["name"]]]
            for e in sorted(api["data"], key=lambda e: e["address"])]
    out += ["## Variables and tables", "",
            "Not functions, but declared in the same header. A variable of the open page means nothing while no menu is open.", "",
            docblocks.table(["Address", "Name", "Type", "How sure", "What it holds"], rows), ""]
    return "\n".join(out).rstrip() + "\n"


def rows_table(rows: list[dict]) -> str:
    body = [[f"`{r['at']:#x}`", f"`{r['name']}`" + (f" {r['mark']}" if r["mark"] else ""), f"{r['size']:,}", r["confidence"],
             basis(r["evidence"]), f"`{r['prototype']}`" if r["prototype"] else ""] for r in sorted(rows, key=lambda r: r["at"])]
    return docblocks.table(["Address", "Name", "Bytes", "How sure", "Name rests on", "Prototype"], body)


def group_page(data: dict, page: str) -> str:
    title, subsystems = PAGES[page]
    out = [f"# Functions: {title.lower() if not title.startswith('HDR') else title}", "",
           "Part of the [function reference](../functions.md) for the Dell UP2718Q's program M2T102. Sorted by address. A row "
           "without a prototype is an address and a name only. The names are mostly unproven: read the function before relying "
           "on one.", "",
           "† touches HDMI or DisplayPort input registers that are closed as a precaution. ‡ in code that drives the backlight: "
           "a wrong call or change can harm the hardware.", ""]
    for s in subsystems:
        rows = [r for r in data["rest"] if r["subsystem"] == s]
        if rows:
            out += [f"## {SUBSYSTEMS[s]}", "", rows_table(rows), ""]
    return "\n".join(out).rstrip() + "\n"


def counts(data: dict) -> str:
    checked = {e["address"] for e in data["api"]["function"]}
    named = {r["at"] for r in data["rest"]}
    rows, total = [], [0, 0, 0, 0]
    for s, title in SUBSYSTEMS.items():
        mine = {a: i for a, i in data["index"].items() if i["subsystem"] == s}
        closed = sum(i["closed"] for i in mine.values())
        n = [len(checked & mine.keys()), len(named & mine.keys()), sum(not i["closed"] and not i["named"] for i in mine.values()),
             closed]
        if sum(n) != len(mine):
            raise DataError(f"{s}: a function is named in {FUNCTIONS} and missing from {TABLE}")
        total = [t + x for t, x in zip(total, n, strict=True)]
        page = next((p for p, (_, subs) in PAGES.items() if s in subs), None)
        rows.append([f"[{title}](functions/{page}.md)" if page and n[1] else title, *(f"{x:,}" for x in n)])
    rows.append(["**All**", *(f"**{x:,}**" for x in total)])
    return docblocks.table(["Part", "Checked description", "Named", "No name, only counted", "Protected, not described"], rows)


def confidence(data: dict) -> str:
    words = {
        "tested": "New C with this prototype behaves the same as the function in the emulator",
        "exercised": "Run in the emulator with these arguments; the results agree with what is described",
        "read-high": "Prototype read from the code; not run by itself",
        "read-medium": "As read-high, with more left open",
        "name-high": "Name and address only; the name is well supported",
        "name-medium": "Name and address only. A fair name; parts of it may be wrong",
        "name-low": "Name and address only. A guess",
        "name-none": "Name and address only; how the name was chosen is not recorded",
    }
    every = [r["confidence"] for r in data["rest"]] + [e["confidence"] for e in data["api"]["function"]]
    if unknown := set(every) - set(words):
        raise DataError(f"unknown confidence words: {sorted(unknown)}")
    return docblocks.table(["How sure", "Meaning", "Functions"], [[w, m, f"{every.count(w):,}"] for w, m in words.items()])


def uses(root: Path, data: dict) -> dict[str, list[str]]:
    """Which example or menu source names each checked function."""
    files = [p for d in ("examples", "compiler/patchkit/examples", "compiler/patchkit/menu")
             for p in sorted((root / d).rglob("*")) if p.suffix in (".c", ".h", ".toml")]
    texts = {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8") for p in files}
    out = {}
    for e in data["api"]["function"]:
        n = e["name"]
        want = re.compile(rf'\b(stock_{n}|orig_{n})\b|function = "{n}"')
        out[n] = [p for p, t in texts.items() if want.search(t)]
    return out


def index_page(root: Path, data: dict) -> str:
    text = (root / PROSE).read_text(encoding="utf-8")
    text = docblocks.replace(text, "confidence", confidence(data))
    text = docblocks.replace(text, "counts", counts(data))
    rows = [[f"`{int(r['address'], 16):#x}`", f"`{r['name']}`", r["confidence"], f"`{r['prototype']}`" if r["prototype"] else "-"] for r in data["variables"]]
    return docblocks.replace(text, "variables", docblocks.table(["Address", "Name", "How sure", "Type"], rows))


def pages(root: Path) -> dict[Path, str]:
    data = load(root)
    out = {root / INDEX: index_page(root, data), root / FOLDER / "checked.md": checked_page(data, uses(root, data))}
    return out | {root / FOLDER / f"{p}.md": group_page(data, p) for p in PAGES}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 if a page is out of date")
    ap.add_argument("--root", type=Path, default=REPO, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    wanted = pages(args.root)
    if not args.check:
        (args.root / FOLDER).mkdir(parents=True, exist_ok=True)
    return docblocks.finish(wanted, args.check, args.root, COMMAND)


if __name__ == "__main__":
    sys.exit(main())
