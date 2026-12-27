"""`mstarfw encode` and `mstarfw replace`: build a NEW bitmap container or a NEW image with one part replaced."""

from __future__ import annotations

import json
import re
from pathlib import Path

import typer

from mstarfw.commands._adapt import report_command

from mstarfw.codecs import resources
from mstarfw.core.errors import FormatError, MstarfwError
from mstarfw.formats import images
from mstarfw.image import emulator_only, extract, identify as ident_mod


def _fail(e: Exception) -> None:
    typer.echo(f"error: {e}", err=True)
    raise typer.Exit(2)


def _partition(text: str) -> int:
    """The number of `--part`."""
    if re.fullmatch(r"(0[xX])?[0-9a-fA-F]{1,4}", text):
        return int(text, 16)
    if text.lower() in ("app", "application"):
        raise FormatError("`replace` exchanges partitions, and the application is none. Use `mstarfw unpack IMAGE FOLDER`, copy the new application over "
                          "FOLDER/application.bin, then `mstarfw pack FOLDER NEW.bin --base IMAGE`")
    raise FormatError(f"--part takes a partition id of up to four hex digits, such as 0810, not {text!r}. `mstarfw map IMAGE` lists them")


@report_command("encode")
def encode(container: Path = typer.Argument(..., help="a decoded MST bitmap container (extracted parts/0810.bin)"),
           index: int = typer.Option(..., "--index", help="number of the bitmap to replace (see `bitmaps list`)"), png: Path = typer.Option(..., "--png",
           help="PNG with the same size as the bitmap it replaces"),
           out: Path = typer.Option(..., "--out", help="new file; never overwritten")) -> None:
    """Build a replacement bitmap container with one picture replaced (same size and format).

    Access: reads files; writes the new container to --out.
    """
    if out.exists():
        _fail(FileExistsError(f"{out} exists"))
    try:
        c = resources.BitmapContainer.parse(container.read_bytes())
        old = c.bitmaps[index]
        c.replace(index, images.png_to_bitmap(png.read_bytes(), old.fmt, (old.width, old.height)))
    except (MstarfwError, IndexError) as e:
        _fail(e)
    out.write_bytes(c.serialise())
    typer.echo(f"wrote {out} ({out.stat().st_size} bytes); replace it into an image with: mstarfw replace")


@report_command("replace")
def replace(path: Path = typer.Argument(..., help="firmware image or ZIP"), part: str = typer.Option(..., "--part", help="partition id in hex, e.g. 0810"),
            content: Path = typer.Option(..., "--content", help="new decoded content"),
            out: Path = typer.Option(..., "--out", help="the new image; an existing file is refused"), allow_resize: bool = typer.Option(False, "--allow-resize",
            help="let the stored partition grow past its slot (or a raw one change length), moving the partitions after it; "
            "without it compressed content may change size if its new stream still fits"),
            acknowledge_possible_signature: bool = typer.Option(False, "--acknowledge-possible-signature",
            help="allow editing an image with a signature-looking trailer")) -> None:
    """Write a NEW image file with one partition replaced; fixes table, lengths, CRCs. Flashes nothing.

    Access: reads files; writes a new image to --out. Flashes nothing.
    """
    if out.exists():
        _fail(FileExistsError(f"{out} exists"))
    try:
        ident = _partition(part)
        source = ident_mod.read_firmware(path)
        data, rep = extract.replace_partition(source, ident, content.read_bytes(),
                                              allow_resize=allow_resize,
                                              acknowledge_possible_signature=acknowledge_possible_signature)
    except MstarfwError as e:
        _fail(e)
    out.write_bytes(data)
    typer.echo(json.dumps(emulator_only.mark_dict(rep, source, data), indent=2))


def register(app: typer.Typer) -> None:
    app.command()(encode)
    app.command()(replace)
