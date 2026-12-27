"""Makes the clip of the Custom menu in use, for the Dell UP2718Q. Run from the repository root.

  poetry run python docs/tools/images/make_menu_clip.py UPDATE_FILE --out FOLDER

UPDATE_FILE is Dell's update file with the program M2T102. No dump of a monitor is read. The compiler and the emulator
must be built; AEON_LLVM_BIN and EMU_BIN name others than the ones in this repository. ffmpeg makes the MP4 files.
FOLDER gets a GIF, an MP4 and a still, each with and without the head of the menu; the documentation uses
custom-menu-walk.gif.

The menu is built from source and put into a 16 MiB image in the system's temporary folder, together with the loader,
the manager and both menu copies. That image is for the emulator only: it cannot be flashed (parts of the flash stay
blank in it). Nothing here talks to a monitor. Every change on the screen is made by a button of the emulated monitor.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [
    str(HERE),
    str(ROOT),
    str(ROOT / "mstarfw/src"),
    str(ROOT / "compiler/patchkit"),
    str(ROOT / "firmware/loader"),
    str(ROOT / "firmware/menu"),
]
os.environ.setdefault("CARGO_NET_OFFLINE", "true")
os.environ.setdefault("CARGO_BUILD_JOBS", "4")

from make_pictures import BACK, CUSTOM, FIRST_ROW, NOTHING, OTHERS, Emulator, start  # noqa: E402


def emulator_image(update: Path) -> bytes:
    """Dell's program with the settings check and the loader, the manager, and the menu copies A (C1) and B (C4 live)."""
    import patch
    import source

    source.UPDATE = patch.FIRMWARE = update.resolve()
    patch.setup()
    import build_custom
    import build_manager
    from firmware.loader import lint_module
    from fwtool import builder, codecopy, layout, loader_emu, module, refit
    from fwtool.checksums import crc32_boot
    from fwtool.firmware import Descriptor, app_stream
    from fwtool.manifest import PatchSet

    base = source.read(source.UPDATE)
    sets = PatchSet.load_all(
        [ROOT / "fwtool/patches" / f"{n}.json" for n in ("clamp_record_select", "safe_loader")]
    )
    # What `fwtool build` does, without its checks for a flashable base: the whole-chip checksum does not fit a base
    # that has blank places, as this one does. Every patch still has to find the bytes it expects.
    desc = Descriptor.at(base, layout.DESCRIPTOR)
    image = bytearray(base)
    at, end = desc.prefix, desc.prefix + layout.PREFIX_LENGTH
    image[at:end] = builder.apply_patches(
        base[at:end], [p for p in sets.patches if p.target == "prefix"]
    )
    stream = app_stream(base)
    app = builder.apply_patches(stream.data, [p for p in sets.patches if p.target == "app"])
    packed = refit.fit(base, stream.start, stream.length, app)
    image[stream.start : stream.start + len(packed)] = packed
    spare = builder.PREFIX_SPARE if sets.prefix_spare is None else sets.prefix_spare
    builder._force(image, at + spare, lambda c: crc32_boot(c[desc.prefix : desc.end]), desc.crc)
    if loader_emu.boot(bytes(image)).app != app:
        raise SystemExit("the patched program would not load")

    manager = lint_module.check(build_manager.NAME, build_manager.build())
    image = module.install(bytes(image), manager)
    for copy, variant, sequence in (("a", "plain", 1), ("b", "live", 2)):
        body, info = build_custom.build(variant)
        image = codecopy.install(image, body, json.dumps(info), copy, sequence)
    return image


# ---- the walk through the menu ----------------------------------------------------------------------------------------
# A scene is one picture of the menu, the button pressed on it, and how long it stays. The button is marked on the drawn
# symbol for the last part of that time.

KEYS = {"up": ("Up", 1), "down": ("Down", 2), "ok": ("Select", 3), "back": ("Back", 4)}
# where the menu draws the symbol of each button, and where the shortcut buttons alone are, which are a small picture
SYMBOLS = {1: 956, 2: 1071, 3: 1186, 4: 1301}
SYMBOL_Y, SHORTCUT_AT = 698, (818, 673)
WHOLE = (1330, 737)
NO_LOGO = (0, 100, 1330, 737)  # below the head of the menu, which holds the maker's logo
MARK = (255, 176, 0)
STEP = 0.13  # a step on the way
PRESS = 0.3  # how long the button is marked before the picture changes
STRIP = 44
STILL = "chosen"  # the scene that becomes the still picture


class Walk:
    def __init__(self, emu: Emulator):
        self.emu, self.scenes, self.count = emu, [], 0

    def shot(self) -> Image.Image:
        """The whole menu as it is now, on the background of the still pictures."""
        self.emu.ask("run", ticks=3000)
        self.count += 1
        name = f"s{self.count:03d}.png"
        box = self.emu.ask("osd", png=name)["box"]
        out = Image.new("RGBA", WHOLE, (*BACK, 255))
        if box:
            drawn = Image.open(self.emu.scratch / name).convert("RGBA")
            small = (box["width"], box["height"]) != WHOLE
            out.alpha_composite(drawn, SHORTCUT_AT if small else (0, 0))
        return out.convert("RGB")

    def press(self, key: str, hold: float = STEP, label: str | None = None, name: str = "") -> None:
        """Keeps the present picture for `hold` seconds, then presses `key`."""
        self.scenes.append((self.shot(), key, label or KEYS[key][0], hold, name))
        self.emu.press(key)

    def to(
        self, window: int, key: str = "down", first: float | None = None, name: str = ""
    ) -> None:
        for _ in range(20):
            if self.emu.focus() == window:
                return
            self.press(key, first or STEP, name=name)
            first, name = None, ""
        raise RuntimeError(f"window {window} was not reached, but {self.emu.focus()}")

    def end(self, hold: float) -> None:
        self.scenes.append((self.shot(), None, "", hold, ""))


def row(n: int) -> int:
    return FIRST_ROW + 2 * n


def walk(w: Walk) -> None:
    emu = w.emu
    w.press("ok", 0.5, "a button")  # nothing on the screen yet
    w.press("ok", 0.6, "Menu")  # the shortcut buttons
    w.to(OTHERS, first=0.7)  # the main menu
    w.press("ok", 0.6)
    w.to(CUSTOM, first=0.6)
    w.press("ok", 0.9)  # on Custom
    w.press("ok", 1.1)  # Custom features: Off -> On
    w.to(row(1), first=1.0)
    w.press("ok", 0.5)  # open the HDR list
    w.to(row(1), first=1.1)  # on Stock, then on Reference
    w.press("down", 1.0)  # on Reference
    w.press("down", 1.0)  # on Reference zoned
    w.press("up", 1.0)  # on Pleasing, then back up

    w.press("ok", 0.5)  # choose it
    if emu.focus() == NOTHING:
        raise RuntimeError("the menu closed after the HDR choice")
    w.press("back", 1.1)  # the list says "(on)"
    w.to(row(3), first=1.6, name=STILL)  # the row now says Reference zoned
    w.press("ok", 0.4)  # open Backlight
    w.press("back", 1.5)
    w.to(row(6))
    w.press("ok", 0.4)  # open Status
    w.press("up", 1.2)  # the list runs round: two steps up is Signal
    w.press("up", STEP)
    if emu.focus() != row(7):
        raise RuntimeError(f"Signal was not reached, but {emu.focus()}")
    w.press("ok", 0.4)
    w.press("back", 1.7)  # Signal
    for _ in range(8):
        if emu.focus() == NOTHING:
            break
        w.press("back", 0.25, "Close" if emu.focus() == OTHERS else None)
    if emu.focus() != NOTHING:
        raise RuntimeError("the menu did not close")
    w.end(0.8)


def picture(
    menu: Image.Image, key: str | None, label: str, box: tuple[int, int, int, int]
) -> Image.Image:
    """One frame, 1,000 pixels wide: the menu, the marked button, and the caption below."""
    menu = menu.copy()
    if (
        key and menu.getbbox() and len(menu.getcolors(1 << 16) or [0, 0]) > 1
    ):  # no symbol on an empty screen
        x = SYMBOLS[KEYS[key][1]]
        ImageDraw.Draw(menu).ellipse(
            (x - 31, SYMBOL_Y - 31, x + 31, SYMBOL_Y + 31), outline=MARK, width=5
        )
    menu = menu.crop(box)
    height = round(menu.height * 1000 / menu.width)
    out = Image.new("RGB", (1000, (height + STRIP + 1) // 2 * 2), BACK)
    out.paste(menu.resize((1000, height), Image.Resampling.LANCZOS), (0, 0))
    draw = ImageDraw.Draw(out)
    draw.line((0, height + 2, 1000, height + 2), fill=(70, 70, 70))
    y = height + STRIP // 2 + 2
    draw.text(
        (16, y),
        "Drawn by an emulator, not a photograph",
        fill=(160, 160, 160),
        font=ImageFont.load_default(17),
        anchor="lm",
    )
    if key:
        draw.text(
            (984, y), f"Press {label}", fill=MARK, font=ImageFont.load_default(21), anchor="rm"
        )
    return out


def frames(scenes: list, box: tuple[int, int, int, int]) -> tuple[list, list[int], Image.Image]:
    """Pictures, how long each stays in ms, and the still."""
    shown, times, still = [], [], None
    for menu, key, label, hold, name in scenes:
        if key and hold > PRESS:
            shown.append(picture(menu, None, "", box))
            times.append(round((hold - PRESS) * 100) * 10)
            hold = PRESS
        shown.append(picture(menu, key, label, box))
        times.append(round(hold * 100) * 10)
        if name == STILL:
            still = picture(menu, None, "", box)
    return shown, times, still


def write(out: Path, name: str, scenes: list, box: tuple[int, int, int, int]) -> None:
    shown, times, still = frames(scenes, box)
    # one palette for the whole clip, taken from all pictures, so that no colour flickers
    sheet = Image.new("RGB", (1000, shown[0].height * len(shown)))
    for i, frame in enumerate(shown):
        sheet.paste(frame, (0, i * frame.height))
    palette = sheet.quantize(64, dither=Image.Dither.NONE)
    small = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in shown]
    gif, png, mp4 = (out / f"{name}.{kind}" for kind in ("gif", "png", "mp4"))
    small[0].save(
        gif, save_all=True, append_images=small[1:], duration=times, loop=0, optimize=True
    )
    still.quantize(64, dither=Image.Dither.NONE).save(png, optimize=True)
    written = [gif, png]
    if ffmpeg := shutil.which("ffmpeg"):
        with tempfile.TemporaryDirectory() as folder:
            lines = []
            for i, (frame, ms) in enumerate(zip(shown, times, strict=True)):
                frame.save(Path(folder) / f"{i:03d}.png")
                lines += [f"file '{i:03d}.png'", f"duration {ms / 1000}"]
            lines.append(
                f"file '{len(shown) - 1:03d}.png'"
            )  # without this the last picture is cut short
            (Path(folder) / "list.txt").write_text("\n".join(lines) + "\n")
            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-loglevel",
                    "error",
                    "-f",
                    "concat",
                    "-i",
                    Path(folder) / "list.txt",
                    "-vf",
                    "fps=20,format=yuv420p",
                    "-c:v",
                    "libx264",
                    "-crf",
                    "18",
                    "-preset",
                    "slow",
                    "-t",
                    str(sum(times) / 1000),
                    "-movflags",
                    "+faststart",
                    "-map_metadata",
                    "-1",
                    mp4,
                ],
                check=True,
            )
        written.append(mp4)
    else:
        print("ffmpeg is not there: no MP4")
    for path in written:
        print(path.name, shown[0].size, path.stat().st_size, "bytes")
    print(f"{name}: {len(shown)} pictures, {sum(times) / 1000:.1f} s")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("update", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--emu",
        type=Path,
        default=Path(os.environ.get("EMU_BIN") or ROOT / "emulator-rs/target/release/emu"),
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        image = Path(folder) / "emulator-only.bin"
        image.write_bytes(emulator_image(args.update))
        emu = start(args.emu.resolve(), image, folder)
        w = Walk(emu)
        walk(w)
        emu.process.stdin.close()
        emu.process.wait()
    args.out.mkdir(parents=True, exist_ok=True)
    write(args.out, "custom-menu-walk", w.scenes, (0, 0, *WHOLE))
    write(args.out, "custom-menu-walk-no-logo", w.scenes, NO_LOGO)
    clock = 0.0
    for _, key, label, hold, _ in w.scenes:
        print(f"{clock:5.1f} s  {label if key else 'end'}")
        clock += hold


if __name__ == "__main__":
    main()
