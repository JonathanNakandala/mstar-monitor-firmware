"""`mstarfw identify` and `mstarfw list`: say what a file is, list the parts of an image. Read only."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from mstarfw.image import access, filekinds, inputchip, leftout, opened
from mstarfw.commands._adapt import report_command, say_left_out

from mstarfw.core import containers, tablequirks
from mstarfw.core.errors import MstarfwError
from mstarfw.core.io import load
from mstarfw.image import identify as ident_mod
from mstarfw.report.model import EXIT_NOT_FIRMWARE


def _fail(e: Exception) -> None:
    typer.echo(f"error: {e}", err=True)
    raise typer.Exit(2)


@report_command("identify")
def identify(path: Path = typer.Argument(None, help="a file or ZIP"), member: str = typer.Option(None, help="member of a ZIP"),
             archive: Path = typer.Option(None, "--archive", help="triage every ZIP/.bin under this folder into one table"),
             as_json: bool = typer.Option(False, "--json", help="with --archive: JSON rows")) -> None:
    """Say what a file is; with --archive, a table for a whole firmware archive (only MStar images are parsed).

    What to do next with the file is printed on stderr. Exit 4 when it is not firmware at all (a text, a picture, an empty file).

    Access: reads files only.
    """
    if archive is not None:
        from mstarfw.image import archive as arch

        rows = arch.triage(archive)
        typer.echo(json.dumps(rows, indent=1) if as_json else arch.render(rows))
        return
    if path is None:
        raise typer.BadParameter("give a path or --archive DIR")
    try:
        r = ident_mod.identify(path)
    except MstarfwError as e:
        _fail(e)
    typer.echo(json.dumps({"kind": r.kind, "size": r.size, "sha256": r.sha256, **r.details}, indent=2))
    if filekinds.not_firmware(load(path)):
        raise typer.Exit(EXIT_NOT_FIRMWARE)


@report_command("list")
def list_parts(path: Path = typer.Argument(..., help="firmware image or ZIP"), as_json: bool = typer.Option(False, "--json")) -> None:
    """List the descriptor, application and partitions of an image (opaque ones by offset and length only).

    Access: reads files only.
    """
    try:
        data = ident_mod.read_firmware(path)
        img = access.view_parsed(containers.parse_image(data), data)
    except MstarfwError as e:
        _fail(e)
    d = containers.describe(img)
    menu = opened.menu_ids(d["sha256"])
    say_left_out(leftout.of_parsed(img), none=leftout.NO_PARTITION)
    if as_json:
        typer.echo(json.dumps(d, indent=1, default=str))
        return
    typer.echo(f"{path}: {d['length']} bytes, sha256 {d['sha256']}")
    typer.echo(f"prefix {d['prefix']:#x}, table {d['table_at']:#x}, image end {d['end']:#x}, checks {d['checks']}")
    typer.echo(f"application: {d['app_stream']['length']} stored, {d['app_stream']['inflated']} inflated")
    for p in d["partitions"]:
        note = f"opaque ({p['opaque']})" if p["opaque"] else ("deflate" if p["compressed"] else "raw")
        if int(p["id"], 16) in menu and not p["opaque"]:
            note += f"  {leftout.MENU[int(p['id'], 16)]} (read only)"
        if int(p["id"], 16) in img.loose:
            note += f"  {img.loose[int(p['id'], 16)]}"
        if p["id"] == "010f":
            note += f"  {inputchip.label(d['sha256'])}"
        typer.echo(f"  {p['id']}  {p['address']:#09x}  {p['length']:>8}  {note}")
    if img.trailer_unused:
        typer.echo(f"trailer CRC-32 at {img.trailer_at:#x}: not used in this file (zeros)")
    if img.whole_file_crc:
        typer.echo(f"CRC-32 of the whole file, in its last four bytes: {'matches' if d['checks']['whole_file_crc32'] else 'DOES NOT MATCH'}. "
                   "A plain checksum, not a signature; who checks it is unknown")
    for q in d.get("table_quirks", []):
        typer.echo(f"INFO {tablequirks.describe(q)}")


def register(app: typer.Typer) -> None:
    app.command()(identify)
    app.command("list")(list_parts)
