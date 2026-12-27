#!/usr/bin/env python3
"""Draw what the flash tool does with each part of the Dell UP2718Q's flash: written, only with a proven way back, or refused.

    python scripts/gen_write_map.py            # draw it
    python scripts/gen_write_map.py --check    # say whether the committed picture is up to date

Every sector is judged by the rules of the tool itself (`fwtool`, and `mstarfw preflight`, whose report a write needs). Nothing
about the rules is typed here, so a changed rule changes the picture. Importing this opens no device and reads no firmware.
"""

from __future__ import annotations

import argparse
import sys
from functools import cache
from pathlib import Path
from typing import NamedTuple
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_flash_map as flash_map  # noqa: E402  (it also makes fwtool and mstarfw importable)

from fwtool import gate, holes, ladder, layout, module  # noqa: E402
from mstarfw.image import flashplan  # noqa: E402

SVG = flash_map.ROOT / "docs" / "tools" / "images" / "write-map-up2718q.svg"
W, PAD, INK, SOFT = flash_map.W, flash_map.PAD, flash_map.INK, flash_map.SOFT
text, rect, spot = flash_map.text, flash_map.rect, flash_map.spot

ALLOWED, RECOVERY, REFUSED = "allowed", "recovery", "refused"
LOOK = {  # legend, short word, fill. Not green: allowed is not safe
    ALLOWED: ("allowed, after the first steps (two reads, a rehearsal, the test sector)", "allowed", "#8db9ee"),
    RECOVERY: ("only with a proven way back as well (chip programmer)", "proven way back", "#f2a03d"),
    REFUSED: ("refused", "refused", "url(#never)"),
}
WRONG = {  # the same four kinds as in the flash map
    "startup": "the monitor may not start",
    "data": "outside the start-up check",
    "added": "skipped at start (emulator)",
    "free": "nothing known reads it",
    "never": "",
}


class Part(NamedTuple):
    start: int
    end: int
    verdict: str


@cache
def _images() -> tuple[bytes, bytes]:
    """Two made-up chips for the record gate: a blank one, and one with new data in every sector."""
    before = bytes(layout.FLASH_SIZE)
    after = bytearray((module.MAGIC + b"\x5a" * (layout.SECTOR - len(module.MAGIC))) * (layout.FLASH_SIZE // layout.SECTOR))
    after[layout.DESCRIPTOR : layout.DESCRIPTOR + layout.SECTOR] = bytes(layout.SECTOR)  # no made-up descriptor
    return before, bytes(after)


def preflight_refuses(sector: int, view: flashplan.PolicyView) -> bool:
    """Whether `mstarfw preflight` refuses a plan that writes this place. Its few single places count as open."""
    before, after = b"\0" * layout.SECTOR, b"\x5a" * layout.SECTOR  # only compared inside locked spans, which are refused anyway
    single = [*view.copies, *view.calibrations, *(p for p in (view.scratch, view.page_scratch) if p)]
    if any(a <= sector < b for a, b, _ in single):
        return False
    return flashplan.classify_sector(view, sector, before, after, locked_span=False)[0] == flashplan.REFUSE


def verdict(sector: int, view: flashplan.PolicyView) -> str:
    """What the tool does with new data for this 4 KB sector."""
    if (layout.protected_reason(sector) or holes.sector_refusal([sector])
            or layout.NO_NEW_DATA[0] <= sector < layout.NO_NEW_DATA[1] or preflight_refuses(sector, view)):
        return REFUSED
    return RECOVERY if gate.RECOVERY in gate.required([sector], *_images()) else ALLOWED


def verdicts() -> dict[int, str]:
    view = flashplan.policy_view(layout.POLICY["family"])
    return {s: verdict(s, view) for s in range(0, layout.FLASH_SIZE, layout.SECTOR)}


def parts() -> list[Part]:
    """The chip in runs of sectors with the same answer. Places that have a purpose of their own stand alone."""
    alone = {at for base in (*layout.CODE_COPIES, *layout.CALIBRATION_COPIES) for at in (base, base + layout.CODE_COPY_BYTES)}
    alone |= {layout.NO_NEW_DATA[0], layout.NO_NEW_DATA[1], layout.FREE_AREA}
    alone |= {at + n for at in (layout.MODULE_AREA, gate.PAGE_SCRATCH_SECTOR, gate.SCRATCH_SECTOR) for n in (0, layout.SECTOR)}
    out: list[Part] = []
    for at, answer in verdicts().items():
        if out and out[-1].verdict == answer and at not in alone:
            out[-1] = out[-1]._replace(end=at + layout.SECTOR)
        else:
            out.append(Part(at, at + layout.SECTOR, answer))
    return out


def what(part: Part) -> tuple[str, str]:
    """(kind, words) of the flash map's region that fills most of this part."""
    return max(flash_map.regions(), key=lambda r: min(r["end"], part.end) - max(r["start"], part.start))["custom"]


def describe(part: Part) -> tuple[str, str]:
    kind, words = what(part)
    if part.verdict == REFUSED and kind == "free":
        words = ("unused: a lost byte could hit boot code" if part.start == layout.NO_NEW_DATA[0]
                 else "unused: no rule opens it")
    elif kind == "free" and "sector" not in words:
        words = "unused"
    return words.split(" (newer")[0], "" if part.verdict == REFUSED else WRONG[kind]


def route_sectors() -> list[int]:
    """What the tool's second route, without a chip programmer, may write."""
    return sorted(ladder.all_sectors())


def bars(items: list[Part], y: float, lo: int, hi: int) -> list[str]:
    out = []
    for order in (REFUSED, RECOVERY, ALLOWED):  # the narrow ones on top
        for p in items:
            a, b = max(p.start, lo), min(p.end, hi)
            if p.verdict == order and a < b:
                out.append(rect(spot(a, lo, hi), y, max(spot(b, lo, hi) - spot(a, lo, hi), 2), 30, LOOK[p.verdict][2]))
    out.append(rect(PAD, y, flash_map.BAR_W, 30, "none", "#767676"))
    out.append(rect(PAD, y + 34, flash_map.BAR_W, 9, "#ffffff", "#767676"))
    for s in route_sectors():
        if lo <= s < hi:
            out.append(rect(spot(s, lo, hi), y + 34, max(spot(s + layout.SECTOR, lo, hi) - spot(s, lo, hi), 1.5), 9, "#4d4d4d"))
    return out


def marks(items: list[tuple[int, Part]], y: float, lo: int, hi: int) -> list[str]:
    """The numbers of the table under a bar; of a part that goes on outside the bar, only what is in it counts."""
    return flash_map.marks([(n, {"start": max(p.start, lo), "end": min(p.end, hi)}) for n, p in items], y, lo, hi)


def picture() -> str:
    items = parts()
    numbered = list(enumerate(items, 1))
    size = layout.FLASH_SIZE
    enlarged = [(0, layout.FREE_AREA, "A: the start of the chip"),
                (layout.CODE_COPIES[0] - layout.CODE_COPY_BYTES, layout.CALIBRATION_AREA[1] + layout.CODE_COPY_BYTES,
                 "B: the places for the menu and the calibration")]
    out: list[str] = []
    y = 94.0
    total = {k: sum(p.end - p.start for p in items if p.verdict == k) for k in LOOK}
    for kind, (words, _, fill) in LOOK.items():
        out += [rect(PAD, y - 12, 14, 14, fill, "#767676"),
                text(PAD + 22, y, f"{words}: {flash_map.size_words(total[kind])}", 13)]
        y += 21
    out += [rect(PAD, y - 9, 14, 8, "#4d4d4d"), text(PAD + 22, y, "thin bar: what the second route, --no-programmer, may write WITHOUT a proven "
                                                     "way back. A failed write can then be the end", 13)]
    y += 34
    out.append(text(PAD, y, f"The whole chip to scale, {size // (1 << 20)} MiB", 15, bold=True))
    out += bars(items, y + 10, 0, size)
    inside = [(n, p) for n, p in numbered if any(lo <= p.start < hi for lo, hi, _ in enlarged)]
    out += marks([(n, p) for n, p in numbered if (n, p) not in inside], y + 53, 0, size)
    for lo, hi, words in enlarged:
        a, b = spot(lo, 0, size), spot(hi, 0, size)
        out.append(f'<path d="M{a:.1f} {y + 56}v5H{b:.1f}v-5" stroke="{INK}" fill="none"/>')
        out.append(text((a + b) / 2, y + 75, words[0], 13, anchor="middle", bold=True))
    y += 108
    for lo, hi, words in enlarged:
        out.append(text(PAD, y, f"{words}, {lo:#x} to {hi:#x}", 15, bold=True))
        out += bars(items, y + 10, lo, hi)
        out += marks([(n, p) for n, p in inside if lo <= p.start < hi], y + 53, lo, hi)
        y += 108
    columns = (PAD, 50, 215, 285, 548, 680)
    out += [text(x, y, h, 12, SOFT) for x, h in zip(columns, ("no.", "address", "size", "what is there", "the tool", "if only this place is damaged"))]
    for n, p in numbered:
        y += 22
        words, wrong = describe(p)
        for x, cell in zip(columns, (str(n), f"{p.start:#08x}-{p.end:#08x}", flash_map.size_words(p.end - p.start), words)):
            out.append(text(x, y, cell, 13))
        out += [rect(columns[4], y - 11, 12, 12, LOOK[p.verdict][2], "#767676"), text(columns[4] + 18, y, LOOK[p.verdict][1], 13),
                text(columns[5], y, wrong, 13)]
    y += 34
    for note in ("Rules: the flash tool's own code, asked for each 4 KB sector (code). A sector that touches a refused place is refused whole.",
                 "What is there: with the custom firmware. It is for new data: taking the menu away needs fewer records, and a repair",
                 "may touch more. Later stages also need the records of the stages before them. The content is checked as well."):
        out.append(text(PAD, y, note, 13, SOFT))
        y += 18
    height = int(y + 4)
    title = "Where the flash tool writes on the Dell UP2718Q"
    head = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" height="{height}" role="img" '
            'font-family="system-ui, -apple-system, Segoe UI, sans-serif">',
            f"<title>{title}</title>",
            f"<desc>{escape('; '.join(f'{p.start:#x} to {p.end:#x}: {describe(p)[0]}, {LOOK[p.verdict][1]}' for p in items))}</desc>",
            '<defs><pattern id="never" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
            '<rect width="6" height="6" fill="#8a8a8a"/><rect width="2.5" height="6" fill="#e2e2e2"/></pattern></defs>',
            f'<rect width="{W}" height="{height}" fill="#ffffff"/>',
            text(PAD, 28, title, 18, bold=True),
            text(PAD, 50, "Allowed does not mean safe: any write can leave the monitor dead. For this model only.", 14, bold=True)]
    return "\n".join([*head, *out, "</svg>"]) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 if the committed picture is out of date")
    args = ap.parse_args(argv)
    svg = picture()
    if args.check:
        if SVG.is_file() and SVG.read_text(encoding="utf-8") == svg:
            return 0
        print(f"out of date: {SVG.relative_to(flash_map.ROOT)}")
        return 1
    SVG.write_text(svg, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
