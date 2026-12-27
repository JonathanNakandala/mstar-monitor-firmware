"""`mstarfw extract` and `mstarfw verify`: unpack an image to files, rebuild it and compare sha256."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from mstarfw.commands._adapt import report_command, say_left_out

from mstarfw.core.errors import MstarfwError
from mstarfw.image import extract, identify as ident_mod, leftout


def _fail(e: Exception) -> None:
    typer.echo(f"error: {e}", err=True)
    raise typer.Exit(2)


@report_command("extract")
def extract_cmd(path: Path = typer.Argument(..., help="firmware image or ZIP"), out: Path = typer.Option(..., "--out", help="new or empty directory"),
                force: bool = typer.Option(False, "--force", help="write into a --out directory that is not empty"), no_pictures: bool = typer.Option(False,
                "--no-pictures", help="do not write bitmap and font PNG files"),
                member: str = typer.Option(None, help="member of a ZIP"), as_json: bool = typer.Option(False, "--json")) -> None:
    """Extract the parts, pictures and a manifest.json under --out.

    Access: reads files; writes files into the --out directory.
    """
    try:
        m = extract.extract_image(ident_mod.read_firmware(path, member), out, force=force, pictures=not no_pictures)
    except MstarfwError as e:
        _fail(e)
    say_left_out([leftout.Area(a["in"], a["start"], a["end"], a["what"], a["grade"]) for a in m["left_out"]])
    if as_json:
        typer.echo(json.dumps(m, indent=1, default=str))
        return
    typer.echo(f"extracted {len(m['parts'])} partitions to {out}; opaque regions: {len(m['opaque'])}")
    held = m["application_areas"]["areas"]
    if held:
        typer.echo(f"application.bin is complete: it also holds {len(held)} area(s) that the searching commands leave out (manifest.json lists them)")
    if unknown := [p["id"] for p in m["parts"] if p.get("opaque") == extract.NOT_RESOURCE]:
        typer.echo(f"not written, because they are no menu pictures, texts or fonts: {', '.join(unknown)}")
    for w in m.get("warnings", []):
        typer.echo(f"warning: {w}", err=True)


@report_command("verify")
def verify(path: Path = typer.Argument(..., help="firmware image or ZIP"), member: str = typer.Option(None, help="member of a ZIP"),
           as_json: bool = typer.Option(False, "--json")) -> None:
    """Re-encode every stream and rebuild the whole image; compare with the original sha256.

    Access: reads files only.
    """
    try:
        r = extract.verify_image(ident_mod.read_firmware(path, member))
    except MstarfwError as e:
        _fail(e)
    if as_json:
        typer.echo(json.dumps(r.as_dict(), indent=2))
    else:
        typer.echo(f"original {r.sha256}\nrebuilt  {r.rebuilt_sha256}\nidentical: {r.identical}")
        for p in [r.application, *r.parts]:
            typer.echo(f"  {p.ident:>12}  {p.method:<7} exact={p.exact} {p.detail or ''}")
    raise typer.Exit(0 if r.identical else 1)


def register(app: typer.Typer) -> None:
    app.command("extract")(extract_cmd)
    app.command()(verify)
