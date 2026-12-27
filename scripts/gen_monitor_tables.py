#!/usr/bin/env python3
"""Write the monitor comparison tables into the docs. Opens no device.

  poetry run python scripts/gen_monitor_tables.py            write the tables
  poetry run python scripts/gen_monitor_tables.py --check    write nothing; exit 1 if a table is out of date

Values read from firmware files were read once and are kept in monitor_tables.json, next to the values written by hand
with the page they come from. To read them again (several minutes; files are recognised by their SHA-256):

  poetry run python scripts/gen_monitor_tables.py --firmware FOLDER [--file KEY=FILE] [--check]

Only picture facts, counts and a hash of the overdrive table are kept. No serial number, date or table is.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path

import docblocks
import gen_support_tables as support

REPO = Path(__file__).resolve().parents[1]
COMMAND = "poetry run python scripts/gen_monitor_tables.py"
DATA = REPO / "scripts" / "monitor_tables.json"
PAGES = {
    "docs/monitors/compared.md": ("screen", "backlight-grid", "backlight-time", "picture", "menus", "updates", "buttons-sound"),
    "docs/monitors/edids.md": ("edid-modes", "edid-hdr", "edid-link"),
    "docs/chip/overdrive.md": ("overdrive-monitors",),
}
HDR = {"none": "none", "PQ": "PQ", "HDR-gamma, PQ": "PQ, traditional HDR"}


def tool_json(args: list[str]) -> dict:
    out = support.mstarfw([*args, "--json"])[1]
    return json.loads(out) if out.lstrip().startswith("{") else {}


def fald(path: str) -> dict | None:
    sections = [s for s in tool_json(["fald", "info", path]).get("sections", []) if s["title"] == "FALD config"]
    if not sections:
        return None
    rows = {r[0]: r[1] for r in sections[0]["tables"][0]["rows"]}
    keep = ("LED grid", "statistics grid", "rise (Up)", "fall (Dn)", "thresholds lo/hi", "boot strength", "style", "spatial weights")
    return {k: str(rows[k]) for k in keep}


def codes(path: str) -> int | None:
    m = re.search(r"(\d+) VCP codes", json.dumps(tool_json(["components", path])))
    return int(m[1]) if m else None


def overdrive(path: str) -> str | None:
    """A short hash of the overdrive table. The table itself is written to a temporary folder and removed with it."""
    with tempfile.TemporaryDirectory() as tmp:
        support.mstarfw(["tables", "extract", path, "--out", f"{tmp}/x", "--only", "overdrive_grid", "--format", "csv"])
        found = Path(tmp) / "x" / "tables" / "overdrive_grid.csv"
        if not found.is_file():
            return None
        values = bytes(int(line.split(",")[4]) for line in found.read_text(encoding="utf-8").splitlines()[1:])
    return hashlib.sha256(values).hexdigest()[:12]


def measure(monitor: dict, path: Path) -> dict:
    sys.path.insert(0, str(REPO / "mstarfw" / "src"))
    import monitor_edid  # noqa: PLC0415 - needs the firmware tool on the path

    name = monitor.get("edid_name")
    return {"fald": fald(str(path)), "codes": codes(str(path)), "overdrive": overdrive(str(path)),
            "edid": monitor_edid.measure(path, name) if name else []}


# --- tables

def joined(values: list, sep: str = "; ") -> str:
    return sep.join(str(v) for v in values)


def edid_blocks(monitors: list[dict]) -> dict[str, str]:
    modes, hdr, link = [], [], []
    for m in monitors:
        for e in m["measured"]["edid"]:
            who = [m["name"], e["input"]]
            modes.append([*who, joined(e["main"]), e["top"], joined(e["range"]), joined(e["freesync"]),
                          joined(e["vrr"]) if e["input"] == "HDMI" else "-"])
            hdr.append([*who, joined([HDR[x] for x in e["hdr"]]), joined(e["light"]), joined(e["gamut"]), joined(e["bits"], ", ")])
            if e["input"] == "HDMI":
                link.append([m["name"], f"{e['tmds']} MHz" if e["tmds"] else "not given", f"{e['frl']} Gbit/s" if e["frl"] else "none",
                             "offered" if e["dsc"] else "not offered", "yes" if e["y420"] else "no"])
    who = ["Monitor", "Input"]
    return {
        "edid-modes": docblocks.table([*who, "Main mode", "Fastest mode", "Refresh range", "FreeSync", "HDMI variable rate"], modes),
        "edid-hdr": docblocks.table([*who, "HDR curves", "Peak / average / black, cd/m2", "Wide colour", "Bits per colour"], hdr),
        "edid-link": docblocks.table(["Monitor", "Highest TMDS clock", "HDMI 2.1 rate (FRL)", "Compression (DSC)", "4:2:0"], link),
    }


def peaks(m: dict) -> str:
    found = sorted({x.split(" /")[0] for e in m["measured"]["edid"] for x in e["light"] if x != "not given"}, key=int)
    if found:
        return f"PQ, peak {joined(found, ' or ')} cd/m2"
    if not m["measured"]["edid"]:
        return "unknown"
    return "PQ, no peak given" if any("PQ" in x for e in m["measured"]["edid"] for x in e["hdr"]) else "none"


def measured_blocks(data: dict) -> dict[str, str]:
    monitors = data["monitors"]
    dell = monitors[0]["measured"]["overdrive"]
    grid, timing, picture, od = [], [], [], []
    for m in monitors:
        got, hand = m["measured"], m["hand"]
        if f := got["fald"]:
            grid.append([m["name"], f["LED grid"], f["statistics grid"], hand["led_driver"]])
            style = "5-point blur" if f["style"].startswith("blur") else "ring"
            timing.append([m["name"], f["rise (Up)"], f["fall (Dn)"], f["thresholds lo/hi"], style, f["spatial weights"], f["boot strength"]])
        else:
            grid.append([m["name"], "none found", "-", hand["led_driver"]])
        table = "not found" if not got["overdrive"] else "same as the Dell UP2718Q" if got["overdrive"] == dell else "**its own**"
        table = "the Dell's, which the rest are compared with" if m is monitors[0] else table
        picture.append([m["name"], table, peaks(m), hand["windows"]])
        od.append([m["name"], table, hand["strength"]])
    return {
        "backlight-grid": docblocks.table(["Monitor", "Zones", "Picture statistics grid", "LED driver"], grid),
        "backlight-time": docblocks.table(["Monitor", "Rise", "Fall", "Thresholds", "Spread filter", "Filter weights", "Strength at start"], timing),
        "picture": docblocks.table(["Monitor", "Overdrive table", "HDR in its EDIDs", "Two or more pictures"], picture),
        "overdrive-monitors": docblocks.table(["Monitor", "Overdrive table", "Strength values the firmware uses"], od),
    }


def hand_blocks(monitors: list[dict]) -> dict[str, str]:
    def rows(head: list[str], keys: list[str]) -> str:
        return docblocks.table(["Monitor", *head], [[m["name"], *(str(m["hand"][k]) for k in keys)] for m in monitors])

    menus = [[m["name"], m["hand"]["menu"], m["hand"]["languages"], str(m["measured"]["codes"] or "not found")] for m in monitors]
    return {
        "screen": rows(["Chip", "Panel named in the firmware", "Size and resolution", "Panel refresh"], ["chip", "panel", "screen", "refresh"]),
        "menus": docblocks.table(["Monitor", "Menu made of", "Menu languages", "Control codes it lists"], menus),
        "updates": rows(["How it is updated", "Signature in the file", "Checked at start"], ["update", "signature", "at_start"]),
        "buttons-sound": rows(["Buttons", "Sound"], ["buttons", "sound"]),
    }


def pages(root: Path, data: dict) -> dict[Path, str]:
    blocks = {**hand_blocks(data["monitors"]), **measured_blocks(data), **edid_blocks(data["monitors"])}
    wanted = {}
    for page, names in PAGES.items():
        text = (root / page).read_text(encoding="utf-8")
        for n in names:
            text = docblocks.replace(text, n, blocks[n])
        wanted[root / page] = text
    return wanted


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 if something is out of date")
    ap.add_argument("--firmware", type=Path, help="read the firmware values again from the files found below this folder")
    ap.add_argument("--file", action="append", default=[], metavar="KEY=FILE", help="the file for one monitor, by its key in the data")
    ap.add_argument("--root", type=Path, default=REPO, help=argparse.SUPPRESS)
    ap.add_argument("--data", type=Path, default=DATA, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    data = json.loads(args.data.read_text(encoding="utf-8"))
    differ = []
    if args.firmware or args.file:
        named = dict(x.split("=", 1) for x in args.file)
        if unknown := set(named) - {m["key"] for m in data["monitors"]}:
            ap.error(f"unknown monitor key: {' '.join(sorted(unknown))}")
        found = support.find(args.firmware, {m["sha256"]: m["size"] for m in data["monitors"] if m["sha256"]}) if args.firmware else {}
        for m in data["monitors"]:
            path = Path(named[m["key"]]) if m["key"] in named else found.get(m["sha256"])
            if path is None:
                print(f"not read, no such file: {m['name']}")
                continue
            new = measure(m, path)
            print(f"{m['name']}: {'as kept' if new == m.get('measured') else 'DIFFERS'}", flush=True)
            if new != m.get("measured"):
                differ.append(m["name"])
                m["measured"] = new
    if args.check:
        return docblocks.finish(pages(args.root, data), True, args.root, COMMAND) or (1 if differ else 0)
    if differ:
        args.data.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    return docblocks.finish(pages(args.root, data), False, args.root, COMMAND)


if __name__ == "__main__":
    sys.exit(main())
