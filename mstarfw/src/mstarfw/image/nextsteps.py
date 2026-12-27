"""The "next steps" of `triage`: commands that work on this file, chosen from what was found in it. Each command that depends
on a parser is tried here first; a command that would fail is not offered. Nothing is written."""

from __future__ import annotations

import shlex
from pathlib import Path
from typing import Any

from mstarfw.core.errors import MstarfwError
from mstarfw.formats import fontformats, images, osdsource
from mstarfw.formats.stringset import StringSet
from mstarfw.image import anatomy, fald
from mstarfw.image import identify as ident_mod
from mstarfw.image.access import closed_ids
from mstarfw.image.model import FirmwareImage

FAILURES = (MstarfwError, OSError, ValueError, KeyError, IndexError, TypeError)


def _works(fn, *args) -> bool:
    try:
        fn(*args)
    except FAILURES:
        return False
    return True


OUT = "out"  # the folder git ignores: what these commands write is the maker's work, or tells about one monitor
FILE_SUFFIXES = (".bin", ".png")  # of the suggested files; any other dot is part of a folder's name


def new_name(want: str) -> str:
    """A name that does not exist yet, so that no suggested command refuses to overwrite."""
    suffix = next((s for s in FILE_SUFFIXES if want.endswith(s)), "")
    stem = want.removesuffix(suffix)
    name, n = want, 1
    while Path(name).exists():
        n += 1
        name = f"{stem}{n}{suffix}"
    return name


def out_name(want: str) -> str:
    """The same in the folder for results."""
    return new_name(f"{OUT}/{want}")


def _sheet_font(img: FirmwareImage) -> str | None:
    """The partition with the most glyphs whose glyph sheet can be drawn."""
    found = []
    for p in img.parts:
        if p.kind != "tnof-font":
            continue
        try:
            f = fontformats.Font.parse(p.content)
            if f.glyphs:
                images.font_sheet_png(f, 32, None)
                found.append((len(f.glyphs), p.label()))
        except FAILURES:
            continue
    return max(found)[1] if found else None


def steps(path: Path, data: bytes, parts: list[dict[str, Any]], text: dict[str, Any]) -> list[dict[str, str]]:
    """`path` is a file the commands accept (an image or a ZIP holding it) and `data` the image in it."""
    q = shlex.quote(str(path))
    stem = Path(path).stem.replace(" ", "_")
    out: list[dict[str, str]] = []

    def add(command: str, why: str) -> None:
        out.append({"command": f"mstarfw {command}", "why": why})

    add(f"map {q}", "where every part sits, with sizes")
    try:
        img = FirmwareImage.parse(data).closed(closed_ids(data))
    except FAILURES:
        img = None
        add(f"check {q}", "says which structure or checksum is damaged; exit 1 on a failure")
    if img is not None:
        kinds = {r["part"]: r for r in parts if r["kind"]}
        pictures = [p for p, r in kinds.items() if r["kind"] == "mst-bitmaps"]
        folder = out_name(f"{stem}_extracted")
        add(f"extract {q} --out {shlex.quote(folder)}", "the application and each readable resource partition as files"
            + (", with pictures and fonts as PNG" if kinds else ""))
        if pictures:
            add(f"bitmaps list {shlex.quote(f'{folder}/parts/{pictures[0]}.bin')}", f"menu pictures of partition {pictures[0]} (run extract first; PNG files are in {folder}/images)")
        if any(r["kind"] == "mst-strings" for r in kinds.values()) and _works(StringSet.load, Path(path)):
            add(f"strings list {q}", "the menu text of the string partitions")
        found = [("app-strings menu", "menu text per language, kept inside the application" if text["letters_known"] else
                  "the language tables inside the application. The letters of this firmware are not known: it prints wrong ones")] if text["language_tables"] else []
        if text["coded_strings"]:
            found.append(("app-strings list", "coded menu strings inside the application"))
        for command, why in sorted(found, key=lambda x: x[0] != anatomy.text_command(text)):
            add(f"{command} {q}", why)
        if (font := _sheet_font(img)) is not None:
            add(f"font sheet {shlex.quote(f'{folder}/parts/{font}.bin')} --out {shlex.quote(out_name(f'{stem}_font.png'))}", "every glyph of one font (run extract first)")
        if _works(osdsource.load_source, Path(path)):
            add(f"osd render {q} --out-dir {shlex.quote(out_name(f'{stem}_menu'))}", "the menu text drawn with the firmware's own fonts")
        add(f"tables list {q}", "numeric tables (colour matrices, gamma, overdrive) found in the application")
        try:
            if fald.find_configs(img.app.content):
                add(f"fald info {q}", "the local dimming configuration")
        except FAILURES:
            pass
    add(f"components {q}", "the parts and chips the firmware names")
    if Path(path).read_bytes() == data:  # `rawstrings` does not look into a ZIP
        add(f"rawstrings {q} -o -", "printable strings of the parts that may be read (long: pipe it to a pager or search it)")
    return out


def commands_target(path: Path, image: bytes) -> Path | None:
    """`path` when the other commands read exactly `image` from it (the file itself, or a ZIP holding it), else None."""
    try:
        return path if ident_mod.read_firmware(path) == image else None
    except FAILURES:
        return None
