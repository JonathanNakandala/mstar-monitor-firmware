"""`mstarfw tables ...`: list, extract and compare the picture-mode tables of firmware images."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer

from mstarfw.commands._adapt import report_command, say_left_out

from mstarfw.image import identify as ident_mod
from mstarfw.formats import tables as T
from mstarfw.formats import tables_io as TIO
from mstarfw.core.errors import MstarfwError
from mstarfw.core.io import sha256

tables_app = typer.Typer(help="Find, decode, extract and compare picture-mode tables (gamma, PQ/HLG, matrices, overdrive) in the application.",
                         no_args_is_help=True, add_completion=False)


def _fail(e: Exception) -> None:
    typer.echo(f"error: {e}", err=True)
    raise typer.Exit(2)


def _load(path: Path, member: str | None, base: int | None = None, label: str = "") -> tuple[T.TableSet, str]:
    try:
        app = T.application_for_reading(ident_mod.read_firmware(path, member))
        used = app.base if base is None else base
        say_left_out(app.left_out, used, label, app.none, app.base_note(base))
        return T.find_tables(app.clean, base=used), sha256(app.data)
    except (MstarfwError, OSError) as e:
        _fail(e)
        raise  # unreachable


_BASE = typer.Option(None, "--base", help="run-time address = application offset + base (reporting only; default: what the file says)")


@tables_app.command("list")
@report_command("tables list")
def list_cmd(image: Path = typer.Argument(..., help="flash image, ZIP or decompressed application.bin"), member: str = typer.Option(None, help="member of a ZIP"),
             base: Optional[int] = _BASE,
             show_missing: bool = typer.Option(True, "--missing/--no-missing", help="also list the tables that were not found"), as_json: bool = typer.Option(False,
             "--json")) -> None:
    """List the tables found in an image (flash image, ZIP, or an inflated application.bin).

    Access: reads files only.
    """
    ts, digest = _load(image, member, base)
    if as_json:
        typer.echo(json.dumps({"schema_version": 1, "application_sha256": digest, "tables": [
            {"id": i, "offset": t.offset, "run_time_address": t.ram, "dtype": t.dtype, "shape": list(t.shape), "found_by": t.found_by,
             "confidence": t.confidence, "note": t.note} for i, t in ts.tables.items()], "not_found": ts.missing}, indent=1))
        return
    typer.echo(f"{image}: application {ts.app_size} bytes sha256 {digest[:16]}...; {len(ts.tables)} tables found, {len(ts.missing)} not found")
    typer.echo(f"{'id':<34} {'offset':>9} {'address':>9} {'type':<4} {'shape':<9} {'found by':<11} confidence")
    for i, t in ts.tables.items():
        shape = "x".join(map(str, t.shape))
        typer.echo(f"{i:<34} {t.offset:>#9x} {t.ram:>#9x} {t.dtype:<4} {shape:<9} {t.found_by:<11} {t.confidence}")
    if show_missing:
        for i, why in ts.missing.items():
            typer.echo(f"  not found: {i}: {why}")


@tables_app.command("extract")
@report_command("tables extract")
def extract_cmd(image: Path = typer.Argument(..., help="flash image, ZIP or decompressed application.bin"),
                out: Path = typer.Option(..., "--out", help="new or empty directory"),
                fmt: list[str] = typer.Option(["csv", "json"], "--format", help="csv, json, cube or npy (repeat for several)"),
                only: list[str] = typer.Option(None, "--only", help="table id (repeatable); default all"),
                force: bool = typer.Option(False, "--force", help="write into a --out directory that is not empty"), member: str = typer.Option(None,
                help="member of a ZIP"), base: Optional[int] = _BASE) -> None:
    """Write every found table below --out in standard formats, plus the ST 2084 / BT.2100 reference curves and manifest.json.

    Access: reads files; writes files into the --out directory.
    """
    ts, digest = _load(image, member, base)
    try:
        m = TIO.write_all(ts, out, tuple(fmt), image_sha256=digest, force=force, ids=set(only) if only else None)
    except MstarfwError as e:
        _fail(e)
    typer.echo(f"wrote {len(m['files'])} files for {len(m['tables'])} tables to {out}; {len(m['not_found'])} not found, {len(m['skipped'])} skipped")


@tables_app.command("compare")
@report_command("tables compare")
def compare_cmd(image_a: Path = typer.Argument(..., help="first flash image, ZIP or decompressed application.bin"),
                image_b: Path = typer.Argument(..., help="second flash image, ZIP or decompressed application.bin"), as_json: bool = typer.Option(False, "--json"),
                member_a: str = typer.Option(None, help="member of the first ZIP"), member_b: str = typer.Option(None, help="member of the second ZIP")) -> None:
    """Compare the tables of two images: identical, scaled or different (max and mean error, and against the reference curve).

    Access: reads files only.
    """
    a, _ = _load(image_a, member_a, label="A")
    b, _ = _load(image_b, member_b, label="B")
    c = T.compare_sets(a, b)
    if as_json:
        typer.echo(json.dumps({"schema_version": 1, "a": str(image_a), "b": str(image_b),
                               "both": [d.__dict__ for d in c.both], "only_a": c.only_a, "only_b": c.only_b,
                               "not_found_a": c.missing_a, "not_found_b": c.missing_b}, indent=1))
        return
    n = {k: sum(d.status == k for d in c.both) for k in ("identical", "scaled", "different", "shape-differs")}
    typer.echo(f"A {image_a}\nB {image_b}\nin both: {len(c.both)} tables ({n['identical']} identical, {n['scaled']} scaled, {n['different']} different, {n['shape-differs']} shape differs)")
    for d in c.both:
        if d.status == "identical":
            continue
        ref = ""
        if d.ref_error_a is not None:
            ref = f"  vs reference: A {d.ref_error_a:.3g}, B {d.ref_error_b:.3g}"
        k = f" factor {d.scale_factor:.6g}" if d.scale_factor else ""
        typer.echo(f"  {d.id:<32} {d.status:<10} max {d.max_error:.4g} mean {d.mean_error:.4g}{k}{ref}{' ' + d.note if d.note else ''}")
    for label, ids in (("only in A", c.only_a), ("only in B", c.only_b)):
        if ids:
            typer.echo(f"{label}: {', '.join(ids)}")


def register(app: typer.Typer) -> None:
    app.add_typer(tables_app, name="tables")
