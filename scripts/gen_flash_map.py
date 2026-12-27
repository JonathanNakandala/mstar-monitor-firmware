#!/usr/bin/env python3
"""Draw the two flash pictures of the documentation.

    python scripts/gen_flash_map.py            # draw both from what the repository holds
    python scripts/gen_flash_map.py --check    # say whether the committed pictures are up to date
    python scripts/gen_flash_map.py --collect "Name=FILE" ...   # measure firmware files again (offsets, sizes, kinds)

The Dell UP2718Q map takes every address from the flash tool's own data (`fwtool`), so the two cannot drift apart. The
comparison of firmware files is drawn from `scripts/firmware_maps.json`, which holds offsets, sizes, kinds and words:
no firmware bytes and no hashes. Importing this opens no device and reads no firmware.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
for extra in (ROOT, ROOT / "mstarfw" / "src"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from fwtool import gate, ladder, layout, stages  # noqa: E402
from mstarfw.image import flashmap_kinds  # noqa: E402

DATA = ROOT / "scripts" / "firmware_maps.json"
DELL_SVG = ROOT / "docs" / "dell-up2718q" / "images" / "flash-map-up2718q.svg"
FILES_SVG = ROOT / "docs" / "architecture" / "images" / "flash-map-firmwares.svg"

W, PAD, BAR_W = 900, 20, 860
INK, SOFT = "#191919", "#4d4d4d"
# how a write there ends if it goes wrong: (legend, fill, text colour in a block)
RISK = {
    "never": ("never written by the flash tool", "url(#never)", INK),
    "startup": ("start-up depends on it: a wrong byte can stop the monitor", "#f28b8c", INK),
    "data": ("outside the start-up check", "#f9cf66", INK),
    "added": ("added by this project: skipped if damaged (emulator)", "#5fd3bc", INK),
    "free": ("unused (zeros)", "#efefef", INK),
}


def ranges(cls: str) -> list[tuple[int, int]]:
    return [(int(r["start"], 16), int(r["end"], 16)) for r in layout.POLICY[cls]]


def regions() -> list[dict]:
    """The chip in address order, from 0 to its end. `stock` and `risk` describe it before and after the custom firmware."""
    boot, secure, trailer = ranges("refuse")
    loader = sorted(ladder.LOADER_SECTORS)
    copy_a, copy_b = layout.CODE_COPIES
    cal_a, cal_b = layout.CALIBRATION_COPIES
    size = layout.CODE_COPY_BYTES
    out: list[dict] = []

    def add(start: int, end: int, stock: tuple[str, str], custom: tuple[str, str] | None = None) -> None:
        if end > start:
            out.append({"start": start, "end": end, "stock": stock, "custom": custom or stock})

    def free(upto: int) -> None:
        start = out[-1]["end"]
        if upto > start:
            add(start, upto, ("free", "blank"))

    add(*boot, ("never", "boot and standby code (protected)"))
    program = ("startup", "Dell's program")
    add(boot[1], loader[0], program)
    add(loader[0], loader[-1] + layout.SECTOR, program, ("startup", "loader, inside the program's first block"))
    changed = sorted(stages.CLAMP_SECTORS - ladder.LOADER_SECTORS)
    at = loader[-1] + layout.SECTOR
    if at in stages.CLAMP_SECTORS:  # the clamp's sector next to the loader's
        add(at, at + layout.SECTOR, program, ("startup", "start-up check fix"))
        at += layout.SECTOR
    for sector in (s for s in changed if s >= at):
        add(at, sector, program)
        add(sector, sector + layout.SECTOR, program, ("startup", "start-up check fix"))
        at = sector + layout.SECTOR
    add(at, secure[0], program)
    add(*secure, ("never", "partition 0109 (protected)"))
    add(secure[1], trailer[0], ("data", "Dell's fonts, menu pictures and texts"))
    add(*trailer, ("never", "end marker, checksum, signature"))
    free(layout.MODULE_AREA)
    add(layout.MODULE_AREA, layout.MODULE_AREA + layout.SECTOR, ("free", "blank"), ("added", "menu manager"))
    free(gate.PAGE_SCRATCH_SECTOR)
    add(gate.PAGE_SCRATCH_SECTOR, gate.PAGE_SCRATCH_SECTOR + layout.SECTOR, ("free", "blank (practice sector for writes)"))
    free(copy_a)
    add(copy_a, copy_a + size, ("free", "blank"), ("added", "menu, copy A"))
    add(copy_b, copy_b + size, ("free", "blank"), ("added", "menu, copy B (newer, so it runs)"))
    add(cal_a, cal_a + size, ("free", "blank"), ("added", "place for stored calibration, copy A"))
    add(cal_b, cal_b + size, ("free", "blank"), ("added", "place for stored calibration, copy B"))
    free(gate.SCRATCH_SECTOR)
    add(gate.SCRATCH_SECTOR, gate.SCRATCH_SECTOR + layout.SECTOR, ("free", "blank (test sector for the first write)"))
    free(layout.FLASH_SIZE)
    if any(a["end"] != b["start"] or a["start"] >= a["end"] for a, b in zip(out, out[1:])) or out[-1]["end"] != layout.FLASH_SIZE:
        raise ValueError("the flash tool's addresses are no longer in the order this picture expects")
    return out


def never_ranges() -> list[tuple[int, int]]:
    """What the flash tool refuses to write, joined."""
    out: list[tuple[int, int]] = []
    for lo, hi, _ in sorted(layout.PROTECTED):
        if out and lo <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], hi))
        else:
            out.append((lo, hi))
    return out


def text(x: float, y: float, words: str, size: int = 14, fill: str = INK, anchor: str = "start", bold: bool = False) -> str:
    weight = ' font-weight="600"' if bold else ""
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}"{weight}>{escape(words)}</text>'


def rect(x: float, y: float, w: float, h: float, fill: str, stroke: str = "") -> str:
    edge = f' stroke="{stroke}"' if stroke else ""
    return f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" fill="{fill}"{edge}/>'


def spot(address: int, lo: int, hi: int) -> float:
    return PAD + (address - lo) / (hi - lo) * BAR_W


def bar(items: list[dict], row: str, y: float, lo: int, hi: int, height: int = 28) -> list[str]:
    out = []
    for r in items:
        a, b = max(r["start"], lo), min(r["end"], hi)
        if a < b:
            w = spot(b, lo, hi) - spot(a, lo, hi)
            out.append(rect(spot(a, lo, hi), y, w, height, RISK[r[row][0]][1], "#ffffff" if w > 8 else ""))
    out.append(rect(PAD, y, BAR_W, height, "none", "#767676"))
    return out


def marks(items: list[dict], y: float, lo: int, hi: int) -> list[str]:
    """Small numbers under a detail bar, one for each region, moved apart where the regions are narrow."""
    mids = [(spot(r["start"], lo, hi) + spot(r["end"], lo, hi)) / 2 for _, r in items]
    places, last = [], PAD - 20.0
    for mid in mids:
        last = max(mid, last + 20)
        places.append(last)
    room = PAD + BAR_W + 12.0  # and back from the right, so that the last ones stay inside the picture
    for i in reversed(range(len(places))):
        room = places[i] = min(places[i], room - 20)
    out = []
    for (n, _), mid, x in zip(items, mids, places, strict=True):
        out.append(f'<path d="M{mid:.1f} {y}L{x:.1f} {y + 10}" stroke="#767676" fill="none"/>')
        out.append(text(x, y + 22, str(n), 12, anchor="middle"))
    return out


def detail(items: list[dict], numbered: list[tuple[int, dict]], title: str, y: float, lo: int, hi: int) -> tuple[list[str], float]:
    here = [(n, r) for n, r in numbered if lo <= r["start"] < hi]
    out = [text(PAD, y, title, 15, bold=True)]
    y += 12
    for row, words in (("stock", "stock"), ("custom", "custom")):
        out.append(text(PAD, y + 11, words, 12, SOFT))
        out += bar(items, row, y + 15, lo, hi)
        y += 47
    out += marks(here, y - 3, lo, hi)
    y += 40
    lines, y = rows(here, y)
    return out + lines, y + 34


def rows(numbered, y: float) -> tuple[list[str], float]:
    """The table of places: address, size, and what is there on a stock and on a custom monitor."""
    out = [text(x, y, h, 12, SOFT) for x, h in ((PAD, "no."), (58, "address"), (222, "size"), (300, "stock monitor"), (610, "with the custom firmware"))]
    for n, r in numbered:
        y += 22
        out.append(text(PAD, y, str(n), 13))
        out.append(text(58, y, f"{r['start']:#08x}-{r['end']:#08x}", 13))
        out.append(text(222, y, size_words(r["end"] - r["start"]), 13))
        for x, row in ((300, "stock"), (610, "custom")):
            kind, words = r[row]
            out.append(rect(x, y - 11, 12, 12, RISK[kind][1], "#767676"))
            out.append(text(x + 17, y, "as stock" if row == "custom" and r["custom"] == r["stock"] else words, 13))
    return out, y


def size_words(n: int) -> str:
    if n >= 1 << 20:
        return f"{n / (1 << 20):.1f} MiB"
    return f"{n / 1024:.0f} KiB" if n >= 1024 else f"{n} B"


def dell_svg() -> str:
    items = regions()
    size = layout.FLASH_SIZE
    low_end = ranges("refuse")[2][1]
    added = (layout.CODE_COPIES[0] - layout.CODE_COPY_BYTES, layout.CALIBRATION_AREA[1] + layout.CODE_COPY_BYTES)
    # only what matters is numbered: blank flash is named only where something is put into it
    shown = [r for r in items if (r["start"] < low_end or r["start"] >= added[0] and r["start"] < added[1]
                                  or r["stock"][0] != "free" or r["custom"][0] != "free" or "sector" in r["stock"][1])
             and not (r["stock"] == r["custom"] == ("free", "blank"))]
    numbered = list(enumerate(shown, 1))
    out: list[str] = []
    y = 70.0
    for kind, (words, fill, _) in RISK.items():
        out.append(rect(PAD, y - 12, 14, 14, fill, "#767676"))
        out.append(text(PAD + 20, y, words, 13))
        y += 20
    y += 14
    out.append(text(PAD, y, f"The whole chip to scale, {size // (1 << 20)} MiB", 15, bold=True))
    y += 8
    boxes = [(0, low_end, "enlarged A"), (*added, "enlarged B")]
    for row, words in (("stock", "stock monitor"), ("custom", "with the custom firmware")):
        out.append(text(PAD, y + 14, words, 12, SOFT))
        out += bar(items, row, y + 18, 0, size)
        y += 50
    out.append(text(PAD, y + 14, "where the flash tool never writes (the hatched parts)", 12, SOFT))
    out.append(rect(PAD, y + 18, BAR_W, 12, "#ffffff", "#767676"))
    for lo, hi in never_ranges():
        out.append(rect(spot(lo, 0, size), y + 18, max(spot(hi, 0, size) - spot(lo, 0, size), 1.5), 12, "url(#never)"))
    y += 36
    for lo, hi, words in boxes:
        a, b = spot(lo, 0, size), spot(hi, 0, size)
        out.append(f'<path d="M{a:.1f} {y}v6H{b:.1f}v-6" stroke="#191919" fill="none"/>')
        out.append(text(a if a < W / 2 else b, y + 20, words, 12, anchor="start" if a < W / 2 else "end"))
    for number, address, words, anchor in ((None, layout.MODULE_AREA, f"menu manager, {size_words(layout.SECTOR)}", "start"),
                                           (None, gate.SCRATCH_SECTOR, "test sector", "end")):
        x = spot(address, 0, size)
        out.append(f'<path d="M{x:.1f} {y - 8}v36" stroke="#767676" fill="none"/>')
        out.append(text(x + (4 if anchor == "start" else -4), y + 36, words, 12, anchor=anchor))
    y += 68
    lines, y = detail(items, numbered, f"A: the start of the chip, 0 to {low_end:#x} (Dell's firmware)", y, 0, low_end)
    out += lines
    lines, y = detail(items, numbered, f"B: {added[0]:#x} to {added[1]:#x} (menu copies and calibration)", y, *added)
    out += lines
    rest = [(n, r) for n, r in numbered if not (r["start"] < low_end or added[0] <= r["start"] < added[1])]
    out.append(text(PAD, y, "Elsewhere in the unused flash", 15, bold=True))
    lines, y = rows(rest, y + 24)
    out += lines
    y += 34
    for line in ("Addresses and limits: the flash tool's own data (code). The custom state: what its stages write.",
                 f"The tool also puts no new data at {layout.NO_NEW_DATA[0]:#x}-{layout.NO_NEW_DATA[1]:#x}. Higher up, some hatched blocks are unused:",
                 "there a lost byte would turn a write into a chip command.",
                 "Up there only the two menu copies, the two calibration copies and the two test sectors can be written.",
                 "No second copy of Dell's program is on this chip, stock or custom.",
                 "Damage being skipped was shown in the emulator, not on the monitor. No write is free of risk."):
        out.append(text(PAD, y, line, 13, SOFT))
        y += 18
    height = int(y + 6)
    title = "Flash chip of the Dell UP2718Q: stock and with the custom firmware"
    head = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" height="{height}" role="img" '
            'font-family="system-ui, -apple-system, Segoe UI, sans-serif">',
            f"<title>{title}</title>",
            f"<desc>{escape('; '.join(f'{r['start']:#x} to {r['end']:#x}: {r['custom'][1]}, {RISK[r['custom'][0]][0]}' for r in shown))}</desc>",
            '<defs><pattern id="never" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
            '<rect width="6" height="6" fill="#8a8a8a"/><rect width="2.5" height="6" fill="#e2e2e2"/></pattern></defs>',
            f'<rect width="{W}" height="{height}" fill="#ffffff"/>',
            text(PAD, 28, title, 18, bold=True),
            text(PAD, 48, "For this model only. No other monitor may be assumed to use these addresses.", 14, bold=True)]
    return "\n".join([*head, *out, "</svg>"]) + "\n"


def files_svg() -> str:
    return flashmap_kinds.render(json.loads(DATA.read_text(encoding="utf-8")), table=False, title="Firmware files compared")


def collect(named: list[str]) -> None:
    from mstarfw.image import compare as cmp

    pairs = [n.split("=", 1) for n in named]
    items = cmp.load_inputs([Path(p) for _, p in pairs], [label for label, _ in pairs], None)
    data = flashmap_kinds.collect(items)
    rows = ",\n".join('  {"label": %s, "size": %d, "parts": [\n%s\n  ]}' % (
        json.dumps(f["label"]), f["size"], ",\n".join("    " + json.dumps(p) for p in f["parts"])) for f in data["files"])
    DATA.write_text('{"files": [\n' + rows + "\n]}\n", encoding="utf-8")


def pictures() -> dict[Path, str]:
    return {DELL_SVG: dell_svg(), FILES_SVG: files_svg()}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 if a committed picture is out of date")
    ap.add_argument("--collect", nargs="+", metavar="NAME=FILE", help="measure these firmware files into firmware_maps.json first")
    args = ap.parse_args(argv)
    if args.collect:
        collect(args.collect)
    stale = []
    for path, svg in pictures().items():
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != svg:
                stale.append(path)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(svg, encoding="utf-8")
    for path in stale:
        print(f"out of date: {path.relative_to(ROOT)}")
    return 1 if stale else 0


if __name__ == "__main__":
    raise SystemExit(main())
