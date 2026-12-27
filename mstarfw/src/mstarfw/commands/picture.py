"""`mstarfw picture export IMAGE --format json|cube|clf|icc|html --out-dir DIR`: picture data of an image as standard files.

Offline; reads the image through the existing table finders and writes NEW files only (never overwrites). The key and
protected partitions are not read here. Logic: `picture/run.py` (the library formerly in the picture-viewer package).
"""

from __future__ import annotations

from pathlib import Path

import typer

from mstarfw.commands._common import JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.formats import tables as T
from mstarfw.image import identify, leftout
from mstarfw.picture import run
from mstarfw.report import Report, Table

picture_app = typer.Typer(help="Export the picture-mode tables (gamma, PQ, matrices, primaries, overdrive) of an image.", no_args_is_help=True)


@picture_app.command("export")
def export_cmd(image: Path = typer.Argument(..., help="firmware image or ZIP"),
               formats: list[str] = typer.Option(..., "--format", "-f", help=f"{', '.join(run.FORMATS)}; repeat for several"),
               out_dir: Path = typer.Option(..., "--out-dir", help="directory for the new files"),
               mode: str = typer.Option("all", "--mode", help="all, or reliable (leave out tables the finders report as ambiguous)"),
               only: list[str] = typer.Option(None, "--only", help="table ids (cube, clf, icc)"),
               trc: str = typer.Option("degamma_2.2", "--trc", help="icc: gamma table used as the tone response curve"),
               size: int = typer.Option(None, "--size", help="cube/clf: resample to this many entries"),
               label: str = typer.Option(None, "--label", help="display name"), member: str = typer.Option(None, help="member of a ZIP"),
               report_fmt: str = typer.Option("text", "--report", help="how to print the result: text, json, md or html"),
               as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Write picture-set JSON, .cube, CLF v3, ICC v4.3 and/or the HTML report for IMAGE into --out-dir.

    Access: reads files; writes files into --out-dir.
    """
    with handled(as_json):
        ps = run.load_set(image, mode, label, member)
        app = None if image.is_dir() or image.suffix == ".json" else T.application_for_reading(identify.read_firmware(image, member))
        files, notes = run.export_set(ps, formats, out_dir, set(only) if only else None, trc, size)
    rep = Report("picture export", f"picture data of {image}", subject=str(image))
    rep.section("Tables").tables.append(Table(["found", "not found", "mode"], [[len(ps.tables), len(ps.not_found), mode]]))
    rep.section("Files").tables.append(Table(["file", "bytes"], [[str(f), f.stat().st_size] for f in files]))
    for n in notes:
        rep.add("warn", "skipped", n, "[C]")
    rep.add("ok" if files else "warn", "written", f"{len(files)} file(s) written to {out_dir}", "[C]")
    rep.data = {"firmware": ps.firmware.id, "tables": sorted(ps.tables), "not_found": ps.not_found, "mode": mode,
                "files": [str(f) for f in files], "notes": notes}
    if app is not None and app.none:
        rep.add("info", "left-out", app.none, "[U]")
    elif app is not None:
        rep.data["left_out"] = leftout.show(rep, app.left_out, app.base)
    if app is not None and (note := app.base_note()):
        rep.notes.append(note)
    emit(rep, fmt=report_fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.add_typer(picture_app, name="picture")
