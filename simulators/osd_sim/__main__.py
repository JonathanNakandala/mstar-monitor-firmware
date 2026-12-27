"""Draws the menus of the Dell UP2718Q from your own firmware file, without running the firmware.

    PYTHONPATH=simulators poetry run python -m osd_sim COMMAND --help

The pictures hold the maker's artwork: keep them to yourself. Existing folders are never written into.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from mstarfw.core.errors import MstarfwError
from mstarfw.image.model import FirmwareImage
from mstarfw.image.patchrun import soc_of

from . import base, boxes, canvas, edit, emulator_log, pages, placement, state, view, viewer
from .menu import Menu
from .resources import LANGUAGES, Resources

DEFAULT = Path("firmware-library/UP2718Q-full-1.bin")
NOTE = "The pictures hold the maker's artwork: keep them to yourself."


def _new_folder(path: Path) -> Path:
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise ValueError(f"{path} is already there; name a new folder")
    path.mkdir(parents=True, exist_ok=True)
    return path


def _file_name(text: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in text.lower()).strip("-")


def _monitor(a) -> state.Monitor:
    m = state.Monitor(input=a.input, preset=a.preset, smart_hdr=a.hdr, hdr_signal=a.hdr)
    if a.pip != "off":
        m.pip, m.second_input = a.pip, (a.input + 1) % len(state.INPUTS)
        m.chosen[base.PIP_ROW] = 3 if a.pip == "pbp" else 1
    return m


def check(a) -> None:
    res = Resources.read(a.image)
    menu = Menu(res)
    print(f"menu tables of the Dell UP2718Q: {', '.join(str(p.n_windows) for p in res.tables.pages[1:])} windows on 6 pages")
    print(f"{len(res.strings.languages)} languages with {len(res.strings.languages[0])} texts, {len(res.pictures.bitmaps)} pictures")
    print("categories: " + ", ".join(menu.label(c) for c in menu.categories))


def press(a) -> None:
    menu = Menu(Resources.read(a.image), _monitor(a), a.language)
    out = _new_folder(a.out)
    steps = []
    for button in a.buttons:
        said = f"{button}: {menu.press(button)}"
        picture = view.screen(menu, placement.TURNED if a.turned else placement.UPRIGHT) if a.screen or a.turned else view.picture(menu)
        steps.append((said, picture.png()))
        (out / f"{len(steps):02d}-{button}.png").write_bytes(steps[-1][1])
        print(f"{len(steps):2d}  {said}")
    (out / "viewer.html").write_text(viewer.page(steps), encoding="utf-8")
    print(f"wrote {len(steps)} pictures and viewer.html to {out}. {NOTE}")


def draw_boxes(a) -> None:
    res, out, n = Resources.read(a.image), _new_folder(a.out), 0
    for number, name in boxes.BOXES.items():
        (out / f"shortcut-{_file_name(name)}.png").write_bytes(boxes.Box(res, number, language=a.language).picture().png())
        n += 1
    for page in pages.PAGES:
        for window in pages.boxes_of(res, page):
            (out / f"page{page}-window{window}.png").write_bytes(pages.box(res, page, window, a.language).png())
            n += 1
    print(f"wrote {n} pictures to {out}. {NOTE}")


def _colours(text: str) -> tuple[int, int]:
    old, new = (int(part.removeprefix("#"), 16) for part in text.split("="))
    if max(old, new) > 0xFFFFFF:
        raise ValueError
    return old, new


def _move(text: str) -> tuple[int, ...]:
    window, change = text.split(":")
    numbers = [int(n) for n in change.split(",")]
    if len(numbers) not in (2, 4):
        raise ValueError
    return int(window, 0), *numbers


def _reword(text: str) -> tuple[int, str]:
    number, new = text.split("=", 1)
    return int(number, 0), new


def make_edit(a) -> None:
    before = Resources.read(a.image)
    after = before.copy()
    for old, new in a.colour:
        print(f"colour {old:06x} -> {new:06x}: {edit.recolour(after, old, new)} places")
    for window, *change in a.move:
        edit.move(after, 1, window, *change)
    for number, text in a.text:
        edit.reword(after, a.language, number, text)
    text = edit.patch(before, after, a.name, soc_of(FirmwareImage.read(a.image)) or "unknown")
    out = _new_folder(a.out)
    pictures = []
    for res in (before, after):
        menu = Menu(res, language=a.language)
        for button in a.buttons:
            menu.press(button)
        pictures.append(view.picture(menu))
    n, where, red = canvas.difference(*pictures)
    for name, picture in zip(("before", "after", "difference"), (*pictures, red)):
        (out / f"{name}.png").write_bytes(picture.png())
    (out / "menu.toml").write_text(text, encoding="utf-8")
    print(f"{n} pixels differ" + (f", between {where[:2]} and {where[2:]}" if where else ": try other --buttons"))
    print(f"wrote before.png, after.png, difference.png and menu.toml to {out}. {NOTE}")
    if 'target = "app"' in text:
        print("Colours and places are in the program. `mstarfw patch` refuses such a change in the Dell's file "
              "(docs/tools/menu-simulator.md).")


def draw_log(a) -> None:
    log = json.loads(a.log.read_text(encoding="utf-8"))
    res = emulator_log.resources_for(log, FirmwareImage.read(a.image))
    out, n = _new_folder(a.out) if a.out else None, 0

    def mark(name: str, picture: canvas.Canvas) -> None:
        nonlocal n
        n += 1
        print(f"{n:2d}  {name:<12} rgba_sha256 {hashlib.sha256(picture.buf).hexdigest()}")
        if out:
            (out / f"frame_{n:02d}.png").write_bytes(picture.png(alpha=True))

    emulator_log.play(log["entries"], res, a.language, on_mark=mark, idle=emulator_log.IDLE[log["board"]])
    if out:
        print(f"wrote {n} pictures to {out}. {NOTE}")


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--image", type=Path, default=DEFAULT, help=f"your update file or dump (default {DEFAULT})")
    common.add_argument("--language", type=int, default=0, choices=range(len(LANGUAGES)), metavar="N",
                        help=", ".join(f"{i} {name}" for i, name in enumerate(LANGUAGES)))
    top = argparse.ArgumentParser(prog="osd_sim", description=__doc__.split("\n")[0])
    sub = top.add_subparsers(dest="command", required=True)

    def command(name: str, run, text: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, parents=[common], help=text, description=text)
        p.set_defaults(run=run)
        return p

    command("check", check, "read the tables and say what is in them")
    p = command("press", press, "press buttons, one picture each")
    p.add_argument("out", type=Path, help="new folder")
    p.add_argument("buttons", nargs="+", choices=base.BUTTONS, metavar="BUTTON", help=", ".join(base.BUTTONS))
    p.add_argument("--screen", action="store_true", help="the whole screen at a quarter of its size")
    p.add_argument("--turned", action="store_true", help="the same with the monitor on its side")
    p.add_argument("--input", type=int, default=0, choices=range(4), help="0 DP, 1 mDP, 2 HDMI 1, 3 HDMI 2")
    p.add_argument("--preset", type=int, default=0, choices=range(len(state.PRESETS)), help="0 Standard to 6 Custom Color")
    p.add_argument("--pip", default="off", choices=("off", "pip", "pbp"))
    p.add_argument("--hdr", action="store_true", help="Smart HDR on and an HDR signal")
    p = command("boxes", draw_boxes, "draw every shortcut box and message")
    p.add_argument("out", type=Path, help="new folder")
    p = command("edit", make_edit, "try other colours, places or words; writes pictures and a patch file")
    p.add_argument("out", type=Path, help="new folder")
    p.add_argument("--colour", action="append", default=[], type=_colours, metavar="OLD=NEW", help="for example 5b9bd5=3fae5f")
    p.add_argument("--move", action="append", default=[], type=_move, metavar="WINDOW:DX,DY[,DW,DH]", help="move or resize a window")
    p.add_argument("--text", action="append", default=[], type=_reword, metavar="NUMBER=TEXT", help="same length as before")
    p.add_argument("--buttons", nargs="+", default=["ok"], choices=base.BUTTONS, metavar="BUTTON", help="where to take the pictures")
    p.add_argument("--name", default="menu-edit", help="name in the patch file")
    p = command("log", draw_log, "draw a log of `emu keys --osd-log FILE --osd-full` and print the pictures' SHA-256")
    p.add_argument("log", type=Path)
    p.add_argument("--out", type=Path, help="new folder for the pictures")
    return top


def main(argv: list[str] | None = None) -> int:
    a = _parser().parse_args(argv)
    try:
        a.run(a)
    except (ValueError, OSError, MstarfwError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
