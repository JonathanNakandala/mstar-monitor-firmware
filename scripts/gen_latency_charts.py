#!/usr/bin/env python3
"""Draw the delay pictures of docs/chip/low-latency.md and latency.md as SVG. Opens no device.

  poetry run python scripts/gen_latency_charts.py

Every number is read from the pages: the parts of the review's 25 ms from "Where the delay comes from", the line counts
of the panel timing from picture-hardware.md. Nothing here is a measurement. It stops if the parts no longer add up.
The pictures have their own white background, so that they read the same in a light and a dark page.
"""

from __future__ import annotations

import argparse
import importlib.util
import math
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "docs/chip/images"
PANEL_HZ = 60
FRAME = 1000 / PANEL_HZ


def _svg_module():
    spec = importlib.util.spec_from_file_location("latency_svg", REPO / "calibration/tables/svg.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


S = _svg_module()
STORE, REST, PIXELS = "#e2e2e2", "#b9b9b9", "#fbd3bd"


def found(pattern: str, text: str, what: str) -> re.Match:
    match = re.search(pattern, text, re.M)
    if not match:
        raise SystemExit(f"error: {what} not found in the pages")
    return match


def numbers(root: Path = REPO) -> dict[str, float]:
    """The figures the pages give, in ms and lines, checked against each other."""
    page = (root / "docs/chip/low-latency.md").read_text(encoding="utf-8")
    other = (root / "docs/chip/latency.md").read_text(encoding="utf-8")
    hardware = (root / "docs/chip/picture-hardware.md").read_text(encoding="utf-8")
    low, high = found(r"^\| Line buffers.*?\| (\d+) to (\d+) ms \|", page, "the left over part").groups()
    total_lines = found(r"Frame sent \| [\d,]+ by ([\d,]+) pixel times, for a [\d,]+ by ([\d,]+) picture",
                        hardware, "the panel timing")
    n = {
        "total": float(found(r"measured about (\d+) ms in total", page, "the total").group(1)),
        "stored": float(found(r"^\| The chip shows the previous.*?\| (\d+) ms \| Inferred", page, "the stored frame").group(1)),
        "rest_low": float(low),
        "rest_high": float(high),
        "pixels": float(found(r"^\| Pixels changing \| (\d+) ms \| Review", page, "the pixel part").group(1)),
        "bottom": float(found(r"up to (\d+) ms after the top one", page, "the top to bottom time").group(1)),
        "lines_total": float(total_lines.group(1).replace(",", "")),
        "lines": float(total_lines.group(2).replace(",", "")),
    }
    n["response"] = float(found(r"average pixel time, ([\d.]+) ms with Response Time at Fast", page, "the pixel time").group(1))
    if round(n["response"] / 2) != n["pixels"]:
        raise SystemExit("error: the pixel part is not half of the average pixel time")
    found(rf"reports about {n['total']:g} ms in total", " ".join(other.split()), "the same total in latency.md")
    processing = float(found(r"about (\d+) ms is processing", " ".join(other.split()), "the processing part").group(1))
    if processing + n["pixels"] != n["total"]:
        raise SystemExit("error: latency.md's processing and pixel parts do not give the total")
    if abs(n["stored"] - FRAME) > 0.5:
        raise SystemExit("error: the stored frame is not one frame at 60 Hz")
    n["draw"] = FRAME * n["lines"] / n["lines_total"]
    if round(n["draw"]) != n["bottom"]:
        raise SystemExit("error: the panel timing does not give the page's top to bottom time")
    n["rest"] = n["total"] - n["pixels"] - FRAME  # drawn as the remainder, as the page has it
    if not n["rest_low"] - 0.5 <= n["rest"] <= n["rest_high"]:
        raise SystemExit("error: the parts do not add up to the total")
    return n


# ---- the main timeline ----------------------------------------------------------------------------------------------

LEFT, RIGHT, END = 84, 700, 50.0  # plot edges, and the time at the right edge in ms
TALL = 96


def tx(ms: float) -> float:
    return LEFT + (RIGHT - LEFT) * ms / END


def polygon(s, points, fill: str) -> None:
    text = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    s.parts.append(f'<polygon points="{text}" fill="{fill}"/>')


def band(s, top: float, draw: float, start: float, end: float, fill: str) -> None:
    """What happens to each line between `start` and `end` ms after that line arrives."""
    polygon(s, [(tx(start), top), (tx(end), top), (tx(end + draw), top + TALL), (tx(start + draw), top + TALL)], fill)


def span(s, y: float, start: float, end: float, words: str) -> None:
    s.line(tx(start), y, tx(end), y, S.INK, 1.2)
    for ms in (start, end):
        s.line(tx(ms), y - 5, tx(ms), y + 5, S.INK, 1.2)
    s.text(tx(end) + 6, y + 4, words, size=13)


def timeline(s, n, top: float, title: str, wait: float, words: str) -> None:
    """One case. `wait` is how long the chip keeps a line before it starts on it."""
    draw, rest, pixels = n["draw"], n["rest"], n["pixels"]
    drawn = wait + rest
    s.text(16, top - 30, title, size=15, weight="bold")
    band(s, top, draw, 0, wait, STORE)
    band(s, top, draw, wait, drawn, REST)
    band(s, top, draw, drawn, drawn + pixels, PIXELS)
    for ms in (0, FRAME, 2 * FRAME, 3 * FRAME):
        s.line(tx(ms), top, tx(ms), top + TALL, S.FAINT, 1, "3 3")
    s.line(tx(0), top, tx(draw), top + TALL, S.BLUE, 3)
    s.line(tx(drawn), top, tx(drawn + draw), top + TALL, S.ORANGE, 3)
    s.text(LEFT - 8, top + 5, "top line", size=13, anchor="end", fill=S.SOFT)
    s.text(LEFT - 8, top + TALL + 4, "bottom line", size=13, anchor="end", fill=S.SOFT)
    total = drawn + pixels
    span(s, top - 12, 0, total, words)
    span(s, top + TALL + 13, draw, draw + total, "same delay")
    if wait:  # low in the band, clear of the dashed lines
        s.text(tx((wait + 1.5 * draw) / 2) + 16, top + 0.75 * TALL + 5, "waits in memory", size=13, anchor="middle")


def legend(s, y: float) -> None:
    items = [(16, "line", S.BLUE, "arrives over the cable"), (206, "line", S.ORANGE, "panel draws the line"),
             (382, "box", PIXELS, "pixels changing"), (16, "box", STORE, "stored frame: waits"),
             (206, "box", REST, "left over (see below)")]
    for i, (x, kind, colour, words) in enumerate(items):
        at = y + 22 * (i // 3)
        if kind == "line":
            s.line(x, at - 4, x + 22, at - 4, colour, 3)
        else:
            s.rect(x, at - 11, 22, 14, colour)
        s.text(x + 29, at, words, size=13)


def chart_timeline(n):
    s = S.Svg(720, 850, "Timeline of one frame on the Dell UP2718Q: arriving, waiting, drawn top to bottom, "
              "pixels changing. As sold about 25 ms; with low latency either about 8 or still 25 ms, which is unknown")
    s.text(16, 24, "One frame of a 60 Hz signal, line by line (not measured by this project)", size=16, weight="bold")
    legend(s, 50)
    total = n["total"]
    short = total - FRAME
    timeline(s, n, 138, "As sold: sync mode 5, the previous stored frame is shown", FRAME, f"about {total:g} ms (review)")
    span(s, 247, 0, n["draw"], "")
    s.text(LEFT, 268, f"bottom line: {n['bottom']:g} ms later (calculated)", size=13)
    s.rect(12, 284, 696, 46, "#ffffff", S.INK)
    s.text(24, 303, "Low latency (mode 9): which of the next two happens is UNKNOWN.", size=14, weight="bold")
    s.text(24, 321, "Neither was measured. No gain has been shown.", size=14)
    timeline(s, n, 382, "Low latency, IF the chip stops waiting for the stored frame", 0,
             f"about {short:.0f} ms (calculated)")
    timeline(s, n, 552, "Low latency, IF the chip still reads a stored frame", FRAME, f"about {total:g} ms (inferred)")
    for ms in (0, 10, 20, 30, 40, 50):
        s.line(tx(ms), 676, tx(ms), 682, S.SOFT)
        s.text(tx(ms), 697, f"{ms}", size=13, anchor="middle", fill=S.SOFT)
    s.line(LEFT, 676, RIGHT, 676, S.FAINT)
    s.text((LEFT + RIGHT) / 2, 715, "ms since the top line of the frame began to arrive (dashed lines: every 16.7 ms, one frame)", size=13, anchor="middle")

    s.text(16, 746, f"What the {total:g} ms holds, for any one line (as sold)", size=15, weight="bold")
    x, scale = 16.0, 688 / total
    for width, fill, first, second in (
            (FRAME, STORE, f"stored frame: {n['stored']:g} ms", "inferred"),
            (n["rest"], REST, f"{n['rest_low']:g} to {n['rest_high']:g} ms", "left over"),
            (n["pixels"], PIXELS, f"pixels: {n['pixels']:g} ms", "review")):
        s.rect(x, 756, width * scale, 40, fill, "#ffffff")
        s.text(x + width * scale / 2, 773, first, size=13, anchor="middle")
        s.text(x + width * scale / 2, 789, second, size=13, anchor="middle")
        x += width * scale
    s.text(16, 817, "Left over: line buffers, panel electronics and measuring error. Its place on the axis is only for adding up.",
           size=13, fill=S.SOFT)
    s.text(16, 835, "Colour, scaling, sharpness and HDR curves: under 1 ms (inferred), too thin to draw.", size=13, fill=S.SOFT)
    return s


# ---- a source at another rate ---------------------------------------------------------------------------------------

OTHER_END, PHASE = 8 * FRAME, 1.0  # PHASE: when a refresh starts after the first frame did; any value would do


def refreshes(source_hz: float) -> list[tuple[float, int, float | None]]:
    """(start, frame shown, ms since that frame began to arrive, or None if shown before) per panel refresh.

    A model: each refresh shows the newest frame that is completely stored. Frames count from 1.
    """
    period, out, last = 1000 / source_hz, [], 0
    for j in range(8):
        start = j * FRAME + PHASE
        frame = int(start // period)  # frames completely stored by then
        if not frame:
            continue
        out.append((start, frame, None if frame == last else start - (frame - 1) * period))
        last = frame
    return out


def chart_other_rate(_n):
    s = S.Svg(720, 400, "A 50 Hz and a 75 Hz source on the panel's own 60 Hz: frames are repeated or dropped and the delay drifts")
    s.text(16, 24, "Another rate (mode 0): the panel runs at 60 Hz by itself (a model, not measured)", size=16, weight="bold")
    x = lambda ms: LEFT + (RIGHT - LEFT) * ms / OTHER_END
    for i, hz in enumerate((50, 75)):
        top, period = 68 + 138 * i, 1000 / hz
        shown = refreshes(hz)
        used = {frame for _, frame, _ in shown}
        s.text(16, top - 14, f"{hz} Hz source", size=15, weight="bold")
        s.text(LEFT - 8, top + 17, "arrives", size=13, anchor="end", fill=S.SOFT)
        s.text(LEFT - 8, top + 57, "panel", size=13, anchor="end", fill=S.SOFT)
        for k in range(math.ceil(OTHER_END / period)):
            left, right = x(k * period), min(x((k + 1) * period), RIGHT)
            lost = k + 1 not in used and k + 1 < max(used)
            s.rect(left + 1, top, right - left - 2, 26, S.ORANGE if lost else "#cfe2f8")
            if right - left > 30:
                s.text((left + right) / 2, top + 18, f"{k + 1} lost" if lost else f"{k + 1}", size=13, anchor="middle")
        for start, frame, delay in shown:
            left, right = x(start), min(x(start + FRAME), RIGHT)
            s.rect(left + 1, top + 40, right - left - 2, 26, STORE if delay is None else PIXELS)
            s.text((left + right) / 2, top + 58, f"{frame}", size=13, anchor="middle")
            s.text((left + right) / 2, top + 84, "again" if delay is None else f"{delay:.0f} ms", size=13,
                   anchor="middle", fill=S.SOFT)
    s.text(16, 338, "Under each refresh: time from when that frame began to arrive until the panel starts to draw it.", size=13,
           fill=S.SOFT)
    s.text(16, 357, "Assumed: a refresh shows the newest completely stored frame. The other parts of the delay come on top.",
           size=13, fill=S.SOFT)
    s.text(16, 376, "Time runs to the right; one panel refresh is 16.7 ms.", size=13, fill=S.SOFT)
    return s


# ---- one frame on its way down the screen ---------------------------------------------------------------------------

DOWN_LEFT, DOWN_RIGHT, DOWN_TOP, DOWN_TALL = 70, 590, 122, 250
SCREEN_X, SCREEN_W = 612, 92
MOMENT, STEPS = 32.0, 40  # ms: the instant drawn as a screen; slices used to draw a gradual change
NEW = "#f6a57a"


def blend(share: float) -> str:
    """The colour of a pixel that is `share` of the way from the old picture to the new one."""
    a, b = (int(STORE[i:i + 2], 16) for i in (1, 3, 5)), (int(NEW[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(p + (q - p) * share):02x}" for p, q in zip(a, b))


def progress(n, ms: float, height: float) -> float:
    """0 (old) to 1 (new) at `height` (0 top, 1 bottom), `ms` after the frame began to arrive.

    An even change over the review's pixel time: the true course was not measured.
    """
    drawn = FRAME + n["rest"] + n["draw"] * height
    return min(max((ms - drawn) / n["response"], 0.0), 1.0)


def hatch(s, points) -> None:
    s.parts.append('<defs><pattern id="unknown" width="7" height="7" patternUnits="userSpaceOnUse" '
                   f'patternTransform="rotate(45)"><rect width="7" height="7" fill="{STORE}"/>'
                   f'<line x1="0" y1="0" x2="0" y2="7" stroke="{S.SOFT}" stroke-width="3"/></pattern></defs>')
    polygon(s, points, "url(#unknown)")


def chart_down_screen(n):
    s = S.Svg(720, 640, f"One 60 Hz frame going down the screen. Each line waits about {n['total'] - n['pixels']:g} ms "
              f"and is half changed about {n['total']:g} ms after it arrived. The bottom line arrives "
              f"{n['bottom']:g} ms after the top one, so it also changes {n['bottom']:g} ms later")
    draw, pixels, response = n["draw"], n["pixels"], n["response"]
    wait, top, bottom = FRAME + n["rest"], DOWN_TOP, DOWN_TOP + DOWN_TALL
    x = lambda ms: DOWN_LEFT + (DOWN_RIGHT - DOWN_LEFT) * ms / END
    y = lambda height: top + DOWN_TALL * height

    def slant(start, end, fill):
        polygon(s, [(x(start), top), (x(end), top), (x(end + draw), bottom), (x(start + draw), bottom)], fill)

    def measure(at, start, end, words="", above=""):
        s.line(x(start), at, x(end), at, S.INK, 1.2)
        for ms in (start, end):
            s.line(x(ms), at - 5, x(ms), at + 5, S.INK, 1.2)
        if words:
            s.text(x(end) + 6, at + 4, words, size=13)
        if above:
            s.text(x((start + end) / 2), at - 6, above, size=13, anchor="middle")

    s.text(16, 24, "Where a picture delay comes from: one new 60 Hz frame, as sold", size=16, weight="bold")
    s.text(16, 43, "Not measured by this project. Lower in the picture is lower on the screen.", size=13, fill=S.SOFT)
    slant(0, FRAME, STORE)
    hatch(s, [(x(FRAME), top), (x(wait), top), (x(wait + draw), bottom), (x(FRAME + draw), bottom)])
    for i in range(STEPS):
        slant(wait + response * i / STEPS, wait + response * (i + 1) / STEPS + 0.05, blend((i + 0.5) / STEPS))
    polygon(s, [(x(wait + response), top), (x(END), top), (x(END), bottom), (x(wait + response + draw), bottom)], NEW)
    s.line(x(0), top, x(draw), bottom, S.BLUE, 4)
    s.line(x(wait), top, x(wait + draw), bottom, S.ORANGE, 4)
    s.line(x(wait + pixels), top, x(wait + pixels + draw), bottom, S.INK, 1.5, "6 4")
    s.line(x(MOMENT), top - 6, x(MOMENT), bottom, S.INK, 1.5, "2 3")

    measure(76, 0, wait + pixels, f"top line: about {n['total']:g} ms (review)")
    measure(108, 0, wait, above=f"processing: about {wait:.0f} ms (review)")
    measure(108, wait, wait + pixels, f"{pixels:g} ms")
    measure(bottom + 16, 0, draw, f"the frame arrives: {n['bottom']:g} ms (calculated)")
    measure(bottom + 38, draw, draw + wait + pixels, f"bottom line: also {n['total']:g} ms")
    s.text(DOWN_LEFT - 8, top + 5, "top", size=13, anchor="end", fill=S.SOFT)
    s.text(DOWN_LEFT - 8, bottom + 4, "bottom", size=13, anchor="end", fill=S.SOFT)
    s.text(x(2), y(0.86), "not arrived", size=13, fill=S.SOFT)
    s.text(x(19), y(0.72), "waits in the chip", size=13, anchor="middle")
    s.text(x(43), y(0.2), "new picture", size=13, anchor="middle")

    for slice_ in range(STEPS * 2):
        height = (slice_ + 0.5) / (STEPS * 2)
        s.rect(SCREEN_X, y(slice_ / (STEPS * 2)), SCREEN_W, DOWN_TALL / (STEPS * 2) + 0.4, blend(progress(n, MOMENT, height)))
    s.rect(SCREEN_X, top, SCREEN_W, DOWN_TALL, "none", S.INK)
    s.text(SCREEN_X + SCREEN_W / 2, top - 28, "the screen", size=13, anchor="middle", weight="bold")
    s.text(SCREEN_X + SCREEN_W / 2, top - 11, f"at {MOMENT:g} ms", size=13, anchor="middle", weight="bold")
    for height, words in ((0.07, "new"), (0.43, "changing"), (0.88, "old")):
        s.text(SCREEN_X + SCREEN_W / 2, y(height) + 4, words, size=13, anchor="middle")

    axis = bottom + 58
    s.line(DOWN_LEFT, axis, DOWN_RIGHT, axis, S.FAINT)
    for ms in (0, 10, 20, 30, 40, 50):
        s.line(x(ms), axis, x(ms), axis + 6, S.SOFT)
        s.text(x(ms), axis + 21, f"{ms}", size=13, anchor="middle", fill=S.SOFT)
    s.text(x(END / 2), axis + 39, "ms since the top line of the frame began to arrive", size=13, anchor="middle")

    key = axis + 68
    rows = [
        ("blue", "A line arrives over the cable. Lines come one after another, from the top down."),
        ("grey", f"It waits while the frame before is shown: about {n['stored']:g} ms (inferred)."),
        ("hatch", f"Rest of the processing: {n['rest_low']:g} to {n['rest_high']:g} ms left over. Cause unknown; place on the axis assumed."),
        ("orange", "The line is sent to the panel."),
        ("fade", f"Pixels change gradually, about {response:.0f} ms on average with Fast (review). Shading is a sketch."),
        ("dash", f"Half changed, {pixels:g} ms after sending (half the review's average). The {n['total']:g} ms ends here."),
    ]
    for i, (kind, words) in enumerate(rows):
        at = key + 21 * i
        if kind in ("blue", "orange"):
            s.line(16, at - 4, 40, at - 4, S.BLUE if kind == "blue" else S.ORANGE, 4)
        elif kind == "dash":
            s.line(16, at - 4, 40, at - 4, S.INK, 1.5, "6 4")
        elif kind == "fade":
            for step in range(8):
                s.rect(16 + 3 * step, at - 11, 3.2, 14, blend(step / 7))
        else:
            s.rect(16, at - 11, 24, 14, STORE if kind == "grey" else "url(#unknown)")
        s.text(48, at, words, size=13)
    return s


CHARTS = {"latency-timeline": chart_timeline, "latency-other-rate": chart_other_rate,
          "latency-down-screen": chart_down_screen}


def build(root: Path = REPO) -> dict[str, str]:
    n = numbers(root)
    return {f"{name}.svg": chart(n).document() for name, chart in CHARTS.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for name, text in build().items():
        (args.out / name).write_text(text, encoding="utf-8")
        print(args.out / name)


if __name__ == "__main__":
    main()
