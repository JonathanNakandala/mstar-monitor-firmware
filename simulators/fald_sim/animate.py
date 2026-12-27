"""Makes the animations of the backlight simulator's page, from made-up pictures. Run from the repository root:

    PYTHONPATH=simulators poetry run python -m fald_sim.animate NAME [--out FILE]

    zones    a small white square on black: the zones' LED levels, the picture, the glow
    counts   the same square on 8 x 1, 24 x 16 and 32 x 18 zones
    time     how fast a zone follows: --up, --down and --latency
    power    a growing square under three values of --power-limit
    all      every one of the four
    vpanel   not an animation: sets the four views of a `vpanel` picture two by two (--from OUT/last.png)

The animations read no firmware file, so no curve tables are used. The light is modelled, not measured. Nothing here talks to a monitor.
"""

import argparse
from dataclasses import replace
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import patterns, profiles
from .core import make_dimmer
from .layout import Layout
from .metrics import Frame
from .optics import SCALE, Optics, backlight
from .picture_draw import encode

IMAGES = Path(__file__).resolve().parents[2] / "docs/tools/images"
# The optics fitted to white windows measured on one monitor (docs/tools/backlight-simulator.md).
OPTICS = Optics(sigma=1.0, tail_weight=0.8, tail_sigma=3.0, peak=1320)
SEEN_WHITE, GLOW_WHITE = 200.0, 1.0  # cd/m2 shown as white
PAPER, INK, FAINT, MARK = (38, 38, 38), (255, 255, 255), (190, 190, 190), (255, 200, 80)
NOTE = "Simulated, not a measurement"
BIG, SMALL = ImageFont.load_default(18), ImageFont.load_default(14)


def setup(zones: str = "24x16", **changes):
    """(layout, dimmer) of the Dell's HDR Vivid settings, without curve tables, on the grid asked for."""
    layout = Layout.parse(zones)
    profile = profiles.load(profiles.DEFAULT, "vivid", layout)
    if "power_limit" in changes:
        profile = profiles.with_power_limit(profile, changes.pop("power_limit"))
    return layout, make_dimmer(replace(profile.params, **changes), None, layout)


def light_of(picture: Frame, duty: np.ndarray) -> np.ndarray:
    return OPTICS.peak * backlight(duty, OPTICS) * picture.transmission(OPTICS)


def grey(nits: np.ndarray, white: float, size: tuple) -> Image.Image:
    values = (np.clip(nits / white, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)
    return Image.fromarray(values).resize(size, Image.Resampling.BOX).convert("RGB")


def sent(code: np.ndarray, size: tuple) -> Image.Image:
    return Image.fromarray(code[::SCALE, ::SCALE]).resize(size, Image.Resampling.BOX).convert("RGB")


def levels(duty: np.ndarray, layout: Layout, size: tuple) -> Image.Image:
    """Each zone as a rectangle, brighter for a higher LED level, with the zone borders drawn at this size."""
    values = encode((duty >> 4).astype(np.float32), 100.0)
    image = Image.fromarray(values).resize(size, Image.Resampling.NEAREST).convert("RGB")
    draw = ImageDraw.Draw(image)
    for k in range(1, layout.cols):
        draw.line((round(k * size[0] / layout.cols), 0, round(k * size[0] / layout.cols), size[1]), fill=(70, 70, 70))
    for k in range(1, layout.rows):
        draw.line((0, round(k * size[1] / layout.rows), size[0], round(k * size[1] / layout.rows)), fill=(70, 70, 70))
    return image


def panel(sheet: Image.Image, picture: Image.Image, at: tuple, title: str) -> None:
    x, y = at
    draw = ImageDraw.Draw(sheet)
    draw.text((x, y), title, fill=FAINT, font=SMALL)
    sheet.paste(picture, (x, y + 19))
    draw.rectangle((x - 1, y + 18, x + picture.width, y + 19 + picture.height), outline=(100, 100, 100))


def bounce(i: int, updates: int, low: int, high: int) -> int:
    """Where the square is at update `i`: from `low` to `high` and back once in `updates`."""
    half = updates / 2
    return round(low + (high - low) * (half - abs(i % updates - half)) / half)


def save(frames: list, milliseconds: int, path: Path) -> None:
    # A fixed palette of greys and the one mark colour, so that the file does not depend on a colour search.
    colours = [(v, v, v) for v in (round(i * 255 / 30) for i in range(31))] + [MARK]
    palette = Image.new("P", (1, 1))
    palette.putpalette([c for rgb in colours for c in rgb])
    out = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    path.parent.mkdir(parents=True, exist_ok=True)
    out[0].save(path, save_all=True, append_images=out[1:], duration=milliseconds, loop=0, optimize=True)
    print(f"{path.name}: {out[0].width} x {out[0].height}, {len(out)} pictures, {path.stat().st_size} bytes")


UPDATES = 300  # 5 seconds at 60 updates a second


def square(i: int) -> np.ndarray:
    return patterns.box(bounce(i, UPDATES, 500, 3340), patterns.CY, 200, 200)


def zones(path: Path) -> None:
    layout, dimmer = setup()
    size, frames, late = (430, 242), [], None
    for i in range(-UPDATES, UPDATES):  # one round first, so that the loop joins
        code = square(i)
        picture = Frame(code, layout)
        duty = dimmer.frame(picture)[0]
        shown, late = duty if late is None else late, duty  # the LEDs are one update behind
        if i < 0 or i % 4:
            continue
        light = light_of(picture, shown)
        sheet = Image.new("RGB", (890, 590), PAPER)
        panel(sheet, sent(code, size), (10, 8), "Picture sent: a white square, 200 x 200 pixels")
        panel(sheet, levels(shown, layout, size), (450, 8), "LED level of each zone (24 x 16), white = 100")
        panel(sheet, grey(light, SEEN_WHITE, size), (10, 284), "As seen (200 cd/m2 shown as white)")
        panel(sheet, grey(light, GLOW_WHITE, size), (450, 284), "Glow made visible (1 cd/m2 shown as white)")
        ImageDraw.Draw(sheet).text((10, 562), f"HDR Vivid settings, no curve tables.  {NOTE}.", fill=INK, font=BIG)
        frames.append(sheet)
    save(frames, 67, path)


def counts(path: Path) -> None:
    grids = [("8x1", "8 x 1 = 8 zones"), ("24x16", "24 x 16 = 384 zones"), ("32x18", "32 x 18 = 576 zones")]
    runs = [(setup(z), title) for z, title in grids]
    size, frames = (286, 161), []
    late = [None] * len(runs)
    for i in range(-UPDATES, UPDATES):
        code = square(i)
        keep = i >= 0 and i % 6 == 0
        sheet = Image.new("RGB", (890, 660), PAPER)
        draw = ImageDraw.Draw(sheet)
        for row, ((layout, dimmer), title) in enumerate(runs):
            picture = Frame(code, layout)
            duty = dimmer.frame(picture)[0]
            shown, late[row] = duty if late[row] is None else late[row], duty
            if not keep:
                continue
            light, y = light_of(picture, shown), 6 + row * 208
            draw.text((10, y), title, fill=MARK, font=BIG)
            power = f"average LED level {(shown >> 4).mean():.0f} of 100"
            panel(sheet, levels(shown, layout, size), (10, y + 24), "LED levels")
            panel(sheet, grey(light, SEEN_WHITE, size), (302, y + 24), "As seen (200 cd/m2 = white)")
            panel(sheet, grey(light, GLOW_WHITE, size), (594, y + 24), "Glow (1 cd/m2 = white)")
            draw.text((594, y + 2), power, fill=FAINT, font=SMALL)
        if keep:
            draw.text((10, 634), f"One picture, three zone counts.  {NOTE}.", fill=INK, font=BIG)
            frames.append(sheet)
    save(frames, 100, path)


ON, OFF = 30, 180  # the square appears and goes, in updates of 1/60 s
RESPONSES = [  # label, up, down, latency, line colour (grey level or the mark)
    ("Stock: up 246, down 246", 246, 246, 1, INK),
    ("Fast: up 192, down 240", 192, 240, 1, MARK),
    ("No smoothing: up 0, down 0", 0, 0, 1, (150, 150, 150)),
    ("Stock, --latency 20", 246, 246, 20, (105, 105, 105)),
]


def time(path: Path) -> None:
    code_on, code_off = patterns.box(patterns.CX, patterns.CY, 400, 270), patterns.blank()
    zone = (patterns.CY * 16 // 2160, patterns.CX * 24 // 3840)
    traces, maps, layout = [], [], None
    for _, up, down, latency, _ in RESPONSES:
        layout, dimmer = setup(up=up, down=down)
        pictures = (Frame(code_off, layout), Frame(code_on, layout))
        duties = [dimmer.frame(pictures[ON <= i < OFF])[0] for i in range(UPDATES)]
        duties = [np.zeros_like(duties[0])] * latency + duties[: UPDATES - latency]
        maps.append(duties)
        traces.append([int(d[zone]) >> 4 for d in duties])
    size, frames = (214, 121), []
    left, right, top, bottom = 50, 870, 232, 432
    for i in range(0, UPDATES, 3):
        sheet = Image.new("RGB", (890, 594), PAPER)
        draw = ImageDraw.Draw(sheet)
        state = "on" if ON <= i < OFF else "off"
        draw.text((10, 8), f"The white square is {state}.   t = {i / 60:.2f} s", fill=INK, font=BIG)
        for n, (label, *_, colour) in enumerate(RESPONSES):
            x = 10 + n * 219
            panel(sheet, levels(maps[n][i], layout, size), (x, 40), label)
            draw.rectangle((x, 182, x + 40, 187), fill=colour)
            draw.text((x + 48, 176), f"level {traces[n][i]:3d}", fill=FAINT, font=SMALL)
        draw.text((10, 206), "LED level (0 to 100) of the zone in the middle of the square", fill=FAINT, font=SMALL)
        for v in (0, 50, 100):
            y = bottom - v * (bottom - top) / 100
            draw.line((left, y, right, y), fill=(80, 80, 80))
            draw.text((18, y - 8), str(v), fill=FAINT, font=SMALL)
        for second in range(6):
            x = left + second * (right - left) / 5
            draw.text((x - 6, bottom + 6), f"{second} s", fill=FAINT, font=SMALL)
        for trace, (*_, colour) in zip(traces, RESPONSES):
            points = [(left + k * (right - left) / UPDATES, bottom - v * (bottom - top) / 100) for k, v in enumerate(trace)]
            draw.line(points, fill=colour, width=3)
        cursor = left + i * (right - left) / UPDATES
        draw.line((cursor, top, cursor, bottom), fill=INK)
        sheet.paste(sent(code_on if ON <= i < OFF else code_off, size), (10, 462))
        draw.rectangle((9, 461, 224, 583), outline=(100, 100, 100))
        draw.text((240, 470), "On the left: the picture sent.", fill=FAINT, font=SMALL)
        draw.text((240, 494), f"HDR Vivid settings, no curve tables.  {NOTE}.", fill=INK, font=SMALL)
        frames.append(sheet)
    save(frames, 50, path)


def power(path: Path) -> None:
    limits = [(1.0, "--power-limit 1 (no limit)"), (None, "default, about 0.31"), (0.1, "--power-limit 0.1")]
    runs = [(setup(**({} if share is None else {"power_limit": share})), title) for share, title in limits]
    size, frames = (286, 161), []
    for i in range(0, UPDATES, 4):
        part = bounce(i, UPDATES, 1, 100) / 100  # share of the screen's width and height
        width, height = max(round(3840 * part), 200), max(round(2160 * part), 200)
        code = patterns.box(1920, 1080, width, height)
        sheet = Image.new("RGB", (890, 480), PAPER)
        draw = ImageDraw.Draw(sheet)
        covers = width * height / (3840 * 2160)
        draw.text((10, 8), f"A white square grows and shrinks. It covers {covers:.0%} of the screen.", fill=INK, font=BIG)
        for n, ((layout, dimmer), title) in enumerate(runs):
            picture = Frame(code, layout)
            duty = dimmer.steady(picture)[0]  # as if the square had stood here for a long time
            light = light_of(picture, duty)
            centre = float(light[1080 // SCALE - 4 : 1080 // SCALE + 4, 1920 // SCALE - 4 : 1920 // SCALE + 4].mean())
            x = 10 + n * 292
            draw.text((x, 38), title, fill=MARK, font=BIG)
            panel(sheet, levels(duty, layout, size), (x, 66), "LED levels, white = 100")
            panel(sheet, grey(light, OPTICS.peak, size), (x, 254), f"As seen ({OPTICS.peak:g} cd/m2 = white)")
            draw.text((x, 440), f"Middle of square: {centre:4.0f} cd/m2", fill=INK, font=SMALL)
        draw.text((10, 460), f"Each picture is shown settled, without smoothing over time.  {NOTE}.", fill=FAINT, font=SMALL)
        frames.append(sheet)
    save(frames, 67, path)


def vpanel(source: Path, path: Path) -> None:
    """A still: the four views of one `vpanel` picture (its `last.png`, 1548 x 420) set two by two."""
    whole = Image.open(source).convert("RGB")
    if whole.width < 1548:
        raise ValueError(f"{source} is not a vpanel picture at the normal size")
    sheet = Image.new("RGB", (776, 500), PAPER)
    for n in range(4):
        sheet.paste(whole.crop((388 * n, 0, 388 * n + 384, 232)), (388 * (n % 2), 236 * (n // 2)))
    ImageDraw.Draw(sheet).text((8, 476), f"Dell UP2718Q firmware in the emulator, HDR Vivid.  {NOTE}.", fill=INK, font=SMALL)
    sheet.save(path, optimize=True)
    print(f"{path.name}: {sheet.width} x {sheet.height}, {path.stat().st_size} bytes")


ANIMATIONS = {
    "zones": (zones, "fald-zones-moving.gif"),
    "counts": (counts, "fald-zone-counts.gif"),
    "time": (time, "fald-time.gif"),
    "power": (power, "fald-power-limit.gif"),
}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m fald_sim.animate", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("name", choices=[*ANIMATIONS, "all", "vpanel"], help="which picture")
    parser.add_argument("--out", type=Path, help="file to write (default: in docs/tools/images/; not with 'all')")
    parser.add_argument("--from", dest="source", type=Path, help="vpanel only: the last.png that vpanel wrote")
    args = parser.parse_args(argv)
    if (args.name == "vpanel") != bool(args.source):
        parser.error("--from goes with 'vpanel', which needs it")
    if args.name == "vpanel":
        vpanel(args.source, args.out or IMAGES / "vpanel-square.png")
        return 0
    if args.name == "all" and args.out:
        parser.error("--out goes with one animation")
    for name in ANIMATIONS if args.name == "all" else [args.name]:
        run, file = ANIMATIONS[name]
        run(args.out or IMAGES / file)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
