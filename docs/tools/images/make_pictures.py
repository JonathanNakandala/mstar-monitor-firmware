"""Makes the documentation's pictures again. Run from the repository root, with the emulator built.

  poetry run python docs/tools/images/make_pictures.py menu IMAGE     Custom menu, from a whole 16 MiB image that holds it
  poetry run python docs/tools/images/make_pictures.py others STOCK CUSTOM  the Others page before and after, from whole images
  poetry run python docs/tools/images/make_pictures.py rename OLD NEW the example in docs/osd/changing.md
  poetry run python docs/tools/images/make_pictures.py response       stock and Fast zone response (simulated)

`response` needs your own Dell application file, as docs/tools/backlight-simulator.md describes. `--emu` names another
emulator program. No firmware is stored here, and nothing here talks to a monitor.
"""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[3]
DOCS = ROOT / "docs"
BACK = (24, 24, 24)


def save(picture: Image.Image, path: Path, colours: int = 32) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    small = picture.convert("RGB").quantize(colours, dither=Image.Dither.NONE)
    small.save(path, optimize=True)
    print(path.relative_to(ROOT), small.size, path.stat().st_size)


def flat(path: Path) -> Image.Image:
    menu = Image.open(path).convert("RGBA")
    out = Image.new("RGBA", menu.size, (*BACK, 255))
    out.alpha_composite(menu)
    return out.convert("RGB")


class Emulator:
    """A small client of `emu serve`."""

    def __init__(self, program: Path, scratch: Path):
        self.scratch = scratch
        self.process = subprocess.Popen(
            [program, "serve", "--scratch", scratch],
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )

    def ask(self, op: str, **values) -> dict:
        self.process.stdin.write(json.dumps({"op": op, **values}) + "\n")
        self.process.stdin.flush()
        answer = json.loads(self.process.stdout.readline())
        if not answer["ok"]:
            raise RuntimeError(f"{op}: {answer['error']}")
        return answer["result"]

    def focus(self) -> int:
        return self.ask("state")["record"]["focus"]

    def press(self, key: str) -> None:
        self.ask("key", key=key, action="tap")

    def down_to(self, window: int) -> None:
        for _ in range(20):
            if self.focus() == window:
                return
            self.press("down")
        raise RuntimeError(f"window {window} was not reached, but {self.focus()}")

    def picture(self, name: str) -> Image.Image:
        self.ask("run", ticks=3000)
        self.ask("osd", png=f"{name}.png")
        return flat(self.scratch / f"{name}.png")


# Window numbers of the Custom menu's build C4: "Others", its row "Custom", and the first row of our own column.
OTHERS, CUSTOM, FIRST_ROW, NOTHING = 117, 1221, 1224, 0xFFFF
FIRMWARE_ROW = 4  # rows below the first one in "Others"
COLUMN = (955, 100, 1330, 632)
LISTS = {
    "hdr-list": (1, 4),
    "hdr-screen": (2, 4),
    "backlight": (3, 5),
    "test-patterns": (5, 4),
    "status": (6, 9),
    "live-calibration": (7, 8),
}


def start(program: Path, image: Path, folder: str) -> Emulator:
    """The Dell with this image, switched on and showing HDR10 at 3840 x 2160, 60 Hz."""
    emu = Emulator(program, Path(folder))
    emu.ask(
        "load",
        image=str(image.resolve()),
        board="dell-up2718q",
        settings=str(ROOT / "emulator-rs/data/settings/dell-hdr-normal.json"),
    )
    emu.ask(
        "source",
        file={
            "schema": "emu.source/1",
            "board": "dell-up2718q",
            "devices": {"pc": {"kind": "pc", "link": "dp"}},
            "ports": {"dp1": "pc"},
            "signals": {
                "s": {
                    "timing": "cta:97",
                    "format": "ycbcr422",
                    "depth": 10,
                    "hdr": "hdr10",
                    "colorimetry": "bt2020",
                }
            },
            "timeline": [{"at": {"ticks": 0}, "do": "plug", "port": "dp1", "signal": "s"}],
        },
    )
    emu.ask("run", ticks=100_000)
    return emu


def others(args) -> None:
    """The Others page with the Firmware row chosen, in Dell's firmware and in the custom one."""
    images = DOCS / "dell-up2718q/images"
    for name, image in (("before", args.stock), ("after", args.custom)):
        with tempfile.TemporaryDirectory() as folder:
            emu = start(args.emu, image, folder)
            emu.press("ok")
            emu.press("ok")
            emu.down_to(OTHERS)
            emu.press("ok")
            for _ in range(FIRMWARE_ROW):
                emu.press("down")
            save(emu.picture(name), images / f"others-{name}.png", 32)
            emu.process.stdin.close()
            emu.process.wait()


def menu(args) -> None:
    images = DOCS / "dell-up2718q/images"
    with tempfile.TemporaryDirectory() as folder:
        emu = start(args.emu, args.image, folder)

        def home() -> None:
            for _ in range(8):
                if emu.focus() == NOTHING:
                    break
                emu.press("back")
            emu.press("ok")
            emu.press("ok")
            emu.down_to(OTHERS)
            emu.press("ok")
            emu.down_to(CUSTOM)
            emu.press("ok")

        def choose(row: int) -> None:
            emu.down_to(FIRST_ROW + 2 * row)
            emu.press("ok")
            emu.ask("run", ticks=3000)

        def column(name: str, rows: int) -> None:
            x0, y0, x1, _ = COLUMN
            save(
                emu.picture(name).crop((x0, y0, x1, y0 + 8 + 55 * rows + 8)),
                images / f"custom-{name}.png",
                16,
            )

        home()
        choose(0)  # Custom features: On
        choose(1)  # the HDR list
        choose(2)  # Reference zoned; the menu closes
        emu.ask("run", ticks=20_000)
        home()
        save(emu.picture("home"), images / "custom-menu.png", 32)
        for name, (row, rows) in LISTS.items():
            home()
            choose(row)
            column(name, rows)
            if name == "status":
                choose(7)
                column("signal", 9)
                home()
                choose(row)
                choose(8)
                column("fixes-and-options", 7)
        emu.process.stdin.close()
        emu.process.wait()


def rename(args) -> None:
    images = DOCS / "osd/images"
    with tempfile.TemporaryDirectory() as folder:
        keys = Path(folder) / "open.keys"
        keys.write_text("plug\nwait 10000\ntap ok\ntap ok\n")
        for name, image in (("before", args.old), ("after", args.new)):
            subprocess.run(
                [
                    args.emu,
                    "keys",
                    image,
                    "--osd-map",
                    ROOT / "emulator-rs/data/osd/dell-up3218k-m2t102.json",
                    "--script",
                    keys,
                    "--osd-render",
                    Path(folder) / name,
                    "--osd-crop",
                    "2300,1400,1500,760",
                ],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            whole = flat(Path(folder) / name / "final.png")
            save(whole.crop(args.crop) if args.crop else whole, images / f"rename-{name}.png", 16)


SPEED, STILL_FROM, UPDATES = 16, 130, 210  # panel pixels an update; the square stops; the clip ends
WARM_UP = 300  # updates before the clip starts, so that both start settled
SQUARE = 200
BAND = (380, 1780)  # panel rows shown
PANEL_W = 460


def response(args) -> None:
    """A white square crosses a black screen and stops: stock response and the Custom menu's Fast."""
    sys.path.insert(0, str(ROOT / "simulators"))
    import numpy as np
    from fald_sim import firmware, patterns
    from fald_sim.algorithm import Dimmer, Params, block_stats
    from fald_sim.optics import SCALE, Optics, backlight, shrink

    fw = firmware.load()
    optics = Optics(
        sigma=1.0, tail_weight=0.8, tail_sigma=3.0, peak=1320
    )  # fitted to white windows
    rows = [("Stock response", Params()), ("Fast response", Params(up=192, down=240))]
    font, small = ImageFont.load_default(19), ImageFont.load_default(15)
    panel_h = PANEL_W * (BAND[1] - BAND[0]) // 3840
    width, height = 2 * PANEL_W + 30, 34 + 2 * (panel_h + 38) + 30
    greys = Image.new("P", (1, 1))
    greys.putpalette([v for i in range(128) for v in (i * 255 // 127,) * 3])
    dimmers = [Dimmer(fw, p) for _, p in rows]
    previous = [None, None]
    clip, log = [], []

    def shown(light: np.ndarray, white: float) -> Image.Image:
        cut = light[BAND[0] // SCALE : BAND[1] // SCALE]
        grey = (np.clip(cut / white, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)
        return Image.fromarray(grey).resize((PANEL_W, panel_h), Image.Resampling.BOX)

    for i in range(-WARM_UP, UPDATES):  # the square stands at its start first
        x = 700 + SPEED * min(max(i, 0), STILL_FROM)
        code = patterns.box(x, patterns.CY, SQUARE, SQUARE)
        passed = shrink(optics.transmission(code))
        stats = type("Stats", (), dict(zip(("avg", "max"), block_stats(code), strict=True)))
        sheet = Image.new("RGB", (width, height), (38,) * 3)
        draw = ImageDraw.Draw(sheet)
        draw.text((10, 7), "As seen (200 nits shown as white)", fill=(200,) * 3, font=small)
        draw.text(
            (PANEL_W + 20, 7),
            "Glow made visible (1 nit shown as white)",
            fill=(200,) * 3,
            font=small,
        )
        values = []
        for r, (label, _) in enumerate(rows):
            duty, _ = dimmers[r].frame(stats)
            late, previous[r] = previous[r], duty  # the LEDs are one update behind
            light = optics.peak * backlight(duty if late is None else late, optics) * passed
            y0, x0, half = patterns.CY // SCALE, x // SCALE, SQUARE // SCALE // 2 - 4
            values.append(float(light[y0 - half : y0 + half, x0 - half : x0 + half].mean()))
            top = 34 + r * (panel_h + 38)
            sheet.paste(shown(light, 200), (10, top))
            sheet.paste(shown(light, 1), (PANEL_W + 20, top))
            draw.text(
                (10, top + panel_h + 6),
                f"{label}: square {values[-1]:3.0f} nits",
                fill=(255,) * 3,
                font=font,
            )
        draw.text((10, height - 26), "Simulated, not a measurement", fill=(200,) * 3, font=small)
        draw.text(
            (PANEL_W + 20, height - 26),
            "Square moving" if 0 <= i < STILL_FROM else "Square standing still",
            fill=(200,) * 3,
            font=small,
        )
        log.append((i, *values))
        if i >= 0 and i % 2 == 0:
            clip.append(sheet.quantize(palette=greys, dither=Image.Dither.NONE))
    for i, stock, fast in log[WARM_UP::20] + log[-1:]:
        print(f"update {i:3d}: stock {stock:5.0f}  fast {fast:5.0f} cd/m2")
    out = DOCS / "tools/images/response-stock-and-fast.gif"
    # 30 pictures a second, every second update of 1/60 s: about real speed
    clip[0].save(
        out,
        save_all=True,
        append_images=clip[1:],
        duration=[30, 30, 40] * (len(clip) // 3) + [30] * (len(clip) % 3),
        loop=0,
        optimize=True,
    )
    print(out.relative_to(ROOT), (width, height), len(clip), "pictures", out.stat().st_size)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--emu", type=Path, default=ROOT / "emulator-rs/target/release/emu")
    sub = parser.add_subparsers(required=True)
    p = sub.add_parser("menu")
    p.add_argument("image", type=Path)
    p.set_defaults(run=menu)
    p = sub.add_parser("others")
    p.add_argument("stock", type=Path)
    p.add_argument("custom", type=Path)
    p.set_defaults(run=others)
    p = sub.add_parser("rename")
    p.add_argument("old", type=Path)
    p.add_argument("new", type=Path)
    p.add_argument("--crop", type=int, nargs=4, help="left top right bottom, inside the drawn part")
    p.set_defaults(run=rename)
    sub.add_parser("response").set_defaults(run=response)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
