"""`mstarfw matrix`: all the cross-firmware comparisons in one run, as a Markdown report and/or JSON. Offline, read only."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from mstarfw.commands._adapt import report_command

from mstarfw.core.errors import MstarfwError
from mstarfw.matrix import report as R

@report_command("matrix")
def matrix_cmd(files: list[Path] = typer.Argument(..., help="firmware .bin files or ZIPs, the reference (Dell) first"),
               label: list[str] = typer.Option(None, "--label", help="short name per file, in order; repeat"),
               index: Path = typer.Option(None, "--index", help="function index TSV (address, size, name, subsystem) of the FIRST file's application"),
               skip: list[str] = typer.Option(None, "--skip", help=f"section to leave out; repeat. One of {', '.join(R.SECTIONS)}"),
               only: list[str] = typer.Option(None, "--only", help="run only these sections; repeat"),
               min_run: int = typer.Option(256, "--min-run", help="shortest shared run in bytes"),
               report: Path = typer.Option(None, "--report", help="write the Markdown report here (new file; never overwritten)"),
               as_json: bool = typer.Option(False, "--json", help="print JSON instead of Markdown")) -> None:
    """Compare several firmware images at once: identity, runs, functions, strings, DDC codes, tables, fonts. About a minute with every section.

    Access: reads files; writes the Markdown report only with --report.
    """
    labels = list(label) if label else [p.stem for p in files]
    if len(labels) != len(files) or len(set(labels)) != len(labels):
        raise typer.BadParameter("--label must be given once per file and be unique")
    skips = set(skip or [])
    if only:
        skips |= set(R.SECTIONS) - set(only)
    bad = (skips | set(only or [])) - set(R.SECTIONS)
    if bad:
        raise typer.BadParameter(f"unknown section {', '.join(sorted(bad))}")
    if report is not None and report.exists():
        typer.echo(f"error: {report} exists", err=True)
        raise typer.Exit(2)
    try:
        res = R.build(dict(zip(labels, files)), index, skips, None, min_run)
    except (MstarfwError, OSError) as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2)
    md = R.render_markdown(res)
    if report is not None:
        report.write_text(md)
        typer.echo(f"wrote {report}")
    if as_json:
        typer.echo(json.dumps(res, indent=1, default=str))
    elif report is None:
        typer.echo(md)


def register(app: typer.Typer) -> None:
    app.command("matrix")(matrix_cmd)
