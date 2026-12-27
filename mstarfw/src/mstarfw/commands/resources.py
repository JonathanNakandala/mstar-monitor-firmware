"""`mstarfw resources`: summary of the resource containers in an image."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from mstarfw.image import access, leftout
from mstarfw.commands._adapt import report_command, say_left_out

from mstarfw.codecs.resources import BitmapContainer, Font, StringContainer, detect
from mstarfw.core import containers
from mstarfw.core.errors import MstarfwError
from mstarfw.formats.stringset import lang_names
from mstarfw.image import identify as ident_mod


def _fail(e: Exception) -> None:
    typer.echo(f"error: {e}", err=True)
    raise typer.Exit(2)


@report_command("resources")
def resources_cmd(path: Path = typer.Argument(..., help="firmware image or ZIP"), member: str = typer.Option(None, help="member of a ZIP"),
                  as_json: bool = typer.Option(False, "--json")) -> None:
    """Summary of the resource containers in an image: string languages and counts, bitmaps, fonts.

    Access: reads files only.
    """
    try:
        data = ident_mod.read_firmware(path, member)
        img = access.view_parsed(containers.parse_image(data), data)
    except MstarfwError as e:
        _fail(e)
    say_left_out(leftout.of_parsed(img), none=leftout.NO_PARTITION)
    rows = []
    for ident, p in sorted(img.partitions.items()):
        if p.opaque_reason:
            continue
        content = p.content if p.compressed else p.raw
        kind = detect(content) if content else None
        if not kind:
            continue
        r: dict = {"partition": f"{ident:04x}", "kind": kind, "bytes": len(content)}
        try:
            if kind == "mst-strings":
                c = StringContainer.parse(content)
                r.update(languages=lang_names(len(c.languages)), strings=len(c.languages[0]) if c.languages else 0)
            elif kind == "mst-bitmaps":
                c = BitmapContainer.parse(content)
                r.update(bitmaps=len(c.bitmaps), align=c.align, formats=sorted({b.fmt for b in c.bitmaps}))
            else:
                f = Font.parse(content)
                r.update(size=f"{f.width}x{f.height}", bpp=f.bpp, glyphs=len(f.glyphs))
        except MstarfwError as e:
            r["error"] = str(e)
        if ident in img.loose:
            r["length"] = img.loose[ident]
        rows.append(r)
    if as_json:
        typer.echo(json.dumps(rows, indent=1))
        return
    for r in rows:
        detail = " ".join(f"{k}={v}" for k, v in r.items() if k not in ("partition", "kind", "bytes"))
        typer.echo(f"{r['partition']}  {r['kind']:<11} {r['bytes']:>8} bytes  {detail}")


def register(app: typer.Typer) -> None:
    app.command("resources")(resources_cmd)
