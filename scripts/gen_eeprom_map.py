#!/usr/bin/env python3
"""Draw the map of the Dell UP2718Q's settings memory (EEPROM).

    python scripts/gen_eeprom_map.py            # draw it
    python scripts/gen_eeprom_map.py --check    # say whether the committed picture is up to date

Addresses, sizes and "inferred" marks come from the "Regions" table of docs/dell-up2718q/eeprom.md. The colour and short
words of each row are in `scripts/eeprom_map.json`; a table that no longer matches that file is refused. Layout only:
nothing reads a backup or a monitor.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from gen_flash_map import BAR_W, INK, PAD, SOFT, W, marks, rect, spot, text  # noqa: E402

ROOT = HERE.parent
PAGE = ROOT / "docs" / "dell-up2718q" / "eeprom.md"
DATA = HERE / "eeprom_map.json"
SVG = ROOT / "docs" / "dell-up2718q" / "images" / "eeprom-map.svg"

# kind: (legend, fill)
KINDS = {
    "user": ("your settings", "#2a78d6"),
    "calibration": ("colour and calibration data", "#eda100"),
    "factory": ("service and factory data", "#e87ba4"),
    "other": ("other known use", "#008300"),
    "protected": ("protected (and identity areas): not examined", "url(#protected)"),
    "nouse": ("no use seen (not a promise that it is free)", "#e4e4e4"),
    "unlisted": ("not looked into", "url(#unlisted)"),
}
KNOWN = ("user", "calibration", "factory", "other")
ROW = re.compile(r"^`0x([0-9A-F]{5})`(?: to `0x([0-9A-F]{5})`)?$")


def size_of(page: str) -> int:
    found = re.search(r"^\| Size \| .*\(([\d,]+) bytes\)", page, re.M)
    if not found:
        raise ValueError("the overview table no longer gives the size in bytes")
    return int(found[1].replace(",", ""))


def table(page: str) -> list[dict]:
    """The rows of the "Regions" table: start, end (exclusive), what it is, how it is known."""
    if "\n## Regions\n" not in page:
        raise ValueError("no Regions section")
    out = []
    for line in page.split("\n## Regions\n", 1)[1].split("\n## ", 1)[0].splitlines():
        if not line.startswith("| `"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        at = ROW.match(cells[0])
        if len(cells) != 6 or not at:
            raise ValueError(f"row not understood: {line}")
        start, end = int(at[1], 16), int(at[2] or at[1], 16) + 1
        if int(cells[1].replace(",", "")) != end - start:
            raise ValueError(f"{cells[0]}: the byte count does not fit the addresses")
        out.append({"start": start, "end": end, "what": cells[2], "known": cells[5]})
    return out


def regions(page: str, data: dict) -> tuple[list[dict], int]:
    """The whole memory without a hole: the page's rows, and what lies between them."""
    size, rows = size_of(page), table(page)
    words = {r["at"]: r for r in data["rows"]}
    names = [f"0x{r['start']:05X}-0x{r['end'] - 1:05X}" for r in rows]
    if len(words) != len(data["rows"]) or sorted(names) != sorted(words):
        raise ValueError(f"page and eeprom_map.json differ in: {sorted(set(names) ^ set(words))}")
    out, at = [], 0

    def gap(upto: int) -> None:
        if upto > at:
            out.append({"start": at, "end": upto, "kind": "unlisted", "label": "Not looked into"})

    for name, row in zip(names, rows):
        entry = words[name]
        if row["start"] < at:
            raise ValueError(f"{name}: overlaps the row before it, or is out of order")
        if entry["says"] not in row["what"]:
            raise ValueError(f"{name}: the page no longer says {entry['says']!r}")
        gap(row["start"])
        label = entry["label"] + (" (inferred)" if row["known"] == "Inferred" else "")
        out.append({"start": row["start"], "end": row["end"], "kind": entry["kind"], "label": label, "short": entry.get("short", "")})
        at = row["end"]
    if at > size:
        raise ValueError("a row ends beyond the size of the memory")
    gap(size)
    return out, size


def totals(items: list[dict]) -> dict[str, int]:
    return {k: sum(r["end"] - r["start"] for r in items if r["kind"] == k) for k in KINDS}


def strip(numbered: list, y: float, lo: int, hi: int, height: int = 30) -> list[str]:
    out = []
    for _, r in numbered:
        a, b = max(r["start"], lo), min(r["end"], hi)
        if a < b:
            w = spot(b, lo, hi) - spot(a, lo, hi)
            out.append(rect(spot(a, lo, hi), y, w, height, KINDS[r["kind"]][1], "#767676" if w > 6 else ""))
    out.append(rect(PAD, y, BAR_W, height, "none", "#767676"))
    return out


def ends(y: float, lo: int, hi: int) -> list[str]:
    return [text(PAD, y, f"0x{lo:05X}", 12, SOFT), text(PAD + BAR_W, y, f"0x{hi - 1:05X}", 12, SOFT, "end")]


def bracket(y: float, lo: int, hi: int, of: tuple[int, int], words: str) -> list[str]:
    a, b = spot(lo, *of), spot(hi, *of)
    anchor, x = ("start", a) if a < W / 2 else ("end", b)
    return [f'<path d="M{a:.1f} {y}v6H{b:.1f}v-6" stroke="{INK}" fill="none"/>', text(x, y + 21, words, 12, anchor=anchor)]


def draw(items: list[dict], size: int) -> str:
    numbered = list(enumerate(items, 1))
    sums = totals(items)
    part = lambda n: f"{n:,} B, {100 * n / size:.1f} %"  # noqa: E731
    out: list[str] = []
    y = 82.0
    for kind, (words, fill) in KINDS.items():
        out.append(rect(PAD, y - 12, 14, 14, fill, "#767676"))
        out.append(text(PAD + 22, y, words, 14))
        out.append(text(PAD + BAR_W, y, part(sums[kind]), 14, anchor="end"))
        y += 21
    known = sum(sums[k] for k in KNOWN)
    unknown = sums["protected"] + sums["unlisted"]
    y += 6
    out.append(text(PAD, y, f"A use is described for {part(known)}. No use seen: {part(sums['nouse'])}. "
                            f"Not examined or not looked into: {part(unknown)}.", 14, bold=True))
    y += 34

    first = next(r["start"] for r in items if r.get("short") == "factory uniformity")
    tail = size - 256
    out.append(text(PAD, y, f"The whole memory to scale, {size // 1024} KB", 15, bold=True))
    y += 10
    out += strip(numbered, y, 0, size, 34)
    for _, r in numbered:
        x, w = spot(r["start"], 0, size), spot(r["end"], 0, size) - spot(r["start"], 0, size)
        if r.get("short") and w > 60:
            out.append(text(x + w / 2, y + 22, r["short"], 13, anchor="middle"))
    y += 34
    out += marks([(n, r) for n, r in numbered if first <= r["start"] < tail], y, 0, size)
    y += 30
    out += bracket(y, 0, first, (0, size), f"A: the first {first:,} bytes")
    out += bracket(y, tail, size, (0, size), "C: the last 256 bytes")
    y += 56

    b_lo = next(r["start"] for r in items if r["label"] == "First-start mark")
    b_hi = next(r["start"] for r in items if r["label"].startswith("Eight EDIDs"))
    for title, lo, hi, skip in (("A: enlarged, to scale", 0, first, (b_lo, b_hi)),
                                ("B: a part of A, enlarged again", b_lo, b_hi, None),
                                ("C: the end, enlarged", tail, size, None)):
        out.append(text(PAD, y, title, 15, bold=True))
        y += 10
        here = [(n, r) for n, r in numbered if max(r["start"], lo) < min(r["end"], hi) and r["start"] >= lo]
        out += strip(numbered, y, lo, hi)
        y += 30
        numbers = [(n, r) for n, r in here if not (skip and skip[0] <= r["start"] < skip[1])]
        out += marks(numbers, y, lo, hi)
        y += 38
        out += ends(y, lo, hi)
        if skip:
            out += bracket(y - 8, *skip, (lo, hi), "B")
            y += 12
        y += 36

    out += [text(x, y, h, 12, SOFT, a) for x, h, a in ((PAD, "no.", "start"), (58, "address", "start"), (268, "bytes", "end"), (306, "what", "start"))]
    for n, r in numbered:
        y += 22
        last = r["end"] - 1
        where = f"0x{r['start']:05X}" + (f" to 0x{last:05X}" if last > r["start"] else "")
        out.append(text(PAD, y, str(n), 13))
        out.append(text(58, y, where, 13))
        out.append(text(268, y, f"{r['end'] - r['start']:,}", 13, anchor="end"))
        out.append(rect(284, y - 11, 13, 13, KINDS[r["kind"]][1], "#767676"))
        out.append(text(306, y, r["label"], 13))
    y += 32
    for line in ("Layout only, as read in the firmware (code, emulator, or inferred where marked). Nothing here is from the memory of a unit.",
                 "Do not write to it: the factory calibration of a unit exists nowhere else, and writing a backup back was never tried."):
        out.append(text(PAD, y, line, 13, SOFT))
        y += 19
    height = int(y)
    title = "Settings memory (EEPROM) of the Dell UP2718Q: what is where"
    head = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" height="{height}" role="img" '
            'font-family="system-ui, -apple-system, Segoe UI, sans-serif">',
            f"<title>{title}</title>",
            f"<desc>{escape('; '.join(f'0x{r['start']:05X} to 0x{r['end'] - 1:05X}: {r['label']}' for r in items))}</desc>",
            '<defs><pattern id="protected" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
            '<rect width="6" height="6" fill="#8a8a8a"/><rect width="2.5" height="6" fill="#e2e2e2"/></pattern>'
            '<pattern id="unlisted" width="6" height="6" patternUnits="userSpaceOnUse">'
            '<rect width="6" height="6" fill="#ffffff"/><circle cx="3" cy="3" r="1.3" fill="#4d4d4d"/></pattern></defs>',
            f'<rect width="{W}" height="{height}" fill="#ffffff"/>',
            text(PAD, 28, title, 18, bold=True),
            text(PAD, 50, "For this model with firmware M2T102 only.", 14, bold=True)]
    return "\n".join([*head, *out, "</svg>"]) + "\n"


def build(page: Path = PAGE, data: Path = DATA) -> str:
    return draw(*regions(page.read_text(encoding="utf-8"), json.loads(data.read_text(encoding="utf-8"))))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 if the committed picture is out of date")
    args = ap.parse_args(argv)
    try:
        svg = build()
    except ValueError as error:
        raise SystemExit(f"eeprom map: {error}") from None
    if not args.check:
        SVG.write_text(svg, encoding="utf-8")
    elif not SVG.exists() or SVG.read_text(encoding="utf-8") != svg:
        print(f"out of date: {SVG.relative_to(ROOT)}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
