"""`mstarfw bitmappack export|import|check`: every bitmap resource of an image as PNG sheets plus a JSON manifest, and back.

Offline; writes new files only, never overwrites, never touches opaque partitions or signatures. Logic: `image/bitmappack.py`.
"""

from __future__ import annotations

from pathlib import Path

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.image import bitmappack as bp
from mstarfw.image import emulator_only
from mstarfw.image.model import FirmwareImage
from mstarfw.image.writer import write_new
from mstarfw.report import Report, Table

bitmappack_app = typer.Typer(help="Export bitmap resources to PNG sheets plus a manifest, and import them back. New files only.", no_args_is_help=True)


def _partition_rows(man: dict) -> list[list]:
    return [[r["part"], r.get("count", "-"), len(r.get("sheets", [])), sum(b["round_trip"] for b in r["bitmaps"]), r.get("error", "")] for r in man["containers"]]


def _report(man: dict, name: str, title: str, subject: str) -> Report:
    rep = Report(name, title, subject=subject)
    rep.section("Bitmap partitions").tables.append(Table(["partition", "bitmaps", "sheets", "round-trip", "error"], _partition_rows(man)))
    n = len(man["cannot_round_trip"])
    rep.add("warn" if n else "ok", "round-trip", f"{n} resource(s) cannot round trip through RGBA (they are kept byte for byte unless edited)" if n else "every bitmap round-trips", "[C]")
    for x in man["cannot_round_trip"][:20]:
        rep.add("info", "cannot-round-trip", x["why"], "[C]", x["id"])
    return rep


@bitmappack_app.command("export")
def export_cmd(image: Path = typer.Argument(..., help="firmware image or ZIP"), directory: Path = typer.Argument(..., help="new or empty directory"),
               member: str = typer.Option(None, help="member of a ZIP"), fmt: str = FORMAT, as_json: bool = JSON,
               out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Write PNG sheets and bitmappack.json for every bitmap partition of IMAGE into the new directory.

    Access: reads files; writes PNG sheets and bitmappack.json into DIRECTORY.
    """
    with handled(as_json or fmt == "json"):
        img = FirmwareImage.read(image, member)
        man = bp.export_pack(img, directory, source=str(Path(image).resolve()))
    rep = _report(man, "bitmappack export", f"exported bitmaps of {image} to {directory}", str(image))
    rep.data = man
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


@bitmappack_app.command("check")
def check_cmd(image: Path = typer.Argument(..., help="firmware image or ZIP"), member: str = typer.Option(None, help="member of a ZIP"), fmt: str = FORMAT,
              as_json: bool = JSON,
              out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Which bitmap resources of IMAGE round trip through RGBA (nothing is written).

    Access: reads files only.
    """
    import tempfile

    with handled(as_json or fmt == "json"), tempfile.TemporaryDirectory(prefix="bitmappack-") as tmp:
        man = bp.export_pack(FirmwareImage.read(image, member), Path(tmp) / "pack")
    rep = _report(man, "bitmappack check", f"bitmap round trip of {image}", str(image))
    rep.data = {"containers": [{"part": r["part"], "count": r.get("count"), "round_trip": sum(b["round_trip"] for b in r["bitmaps"])} for r in man["containers"]],
                "cannot_round_trip": man["cannot_round_trip"]}
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


@bitmappack_app.command("import")
def import_cmd(image: Path = typer.Argument(..., help="firmware image or ZIP"),
               directory: Path = typer.Argument(..., help="directory made by `bitmappack export`, with your edits"),
               new_image: Path = typer.Option(..., "--out-image", "-o", help="NEW image file; never overwritten"),
               allow_resize: bool = typer.Option(False, "--allow-resize", help="accept a sheet saved at another size (bitmap sizes never change)"),
               member: str = typer.Option(None, help="member of a ZIP"),
               acknowledge_possible_signature: bool = typer.Option(False, "--acknowledge-possible-signature",
                                                                  help="allow editing an image with a signature-looking trailer (never recomputed)"),
               fit: bool = typer.Option(False, "--fit", help="if the edited container overflows its slot, try other valid DEFLATE encodings"),
               fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Apply the edited sheets of DIRECTORY to IMAGE and write ONE new image. Palette, size and format are checked first.

    Access: reads files; writes one new image to --out-image. Flashes nothing.
    """
    with handled(as_json or fmt == "json"):
        img = FirmwareImage.read(image, member)
        res = bp.import_pack(img, directory, allow_resize=allow_resize, acknowledge_possible_signature=acknowledge_possible_signature,
                             fit_enabled=fit)
        man = bp.load_manifest(directory)
        if not res.problems:
            write_new(res.image, new_image)
    rep = _report(man, "bitmappack import", f"bitmap pack {directory} into {image}", str(image))
    for p in res.problems:
        rep.add("fail", "problem", p["why"], "[C]", p["id"])
    for w in res.warnings:
        rep.add("warn", "colour", w["why"], "[C]", w["id"])
    if res.changed:
        rep.section("Edited bitmaps").tables.append(Table(["id", "size", "format"], [[c["id"], c["size"], c["format"]] for c in res.changed]))
    if res.budgets:
        rep.section("Slot budget").tables.append(Table(["partition", "old stream", "new stream", "slot", "free", "encoder"],
            [[b["part"], b["old_stream"], b["stream"], b["slot"], b["free"], b["method"]] for b in res.budgets]))
    if res.problems:
        rep.add("fail", "blocked", "nothing written: fix the problems above", "[C]")
    else:
        rep.add("ok", "written", f"wrote {new_image}: {len(res.changed)} bitmap(s) edited, {res.unchanged} unchanged", "[C]")
    rep.data = {"changed": res.changed, "unchanged": res.unchanged, "problems": res.problems, "warnings": res.warnings,
                "partition_changes": res.changes, "budgets": res.budgets, "written": None if res.problems else str(new_image)}
    if not res.problems:
        emulator_only.mark(rep, img.to_bytes(), res.image.to_bytes())
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.add_typer(bitmappack_app, name="bitmappack")
