"""`mstarfw compare ...`: cross-firmware comparison. Offline, read only, writes nothing."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from mstarfw.commands._adapt import report_command, say_left_out

from mstarfw.image import compare as cmp
from mstarfw.image import leftout
from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.core.errors import MstarfwError
from mstarfw.report import Report, Table

compare_app = typer.Typer(help="Compare two or more firmware files (Dell, Dough ZIPs, LG): partitions, resources, shared runs, identity. Read only.",
                          no_args_is_help=True)


def _fail(e: Exception) -> typer.Exit:
    typer.echo(f"error: {e}", err=True)
    return typer.Exit(2)


def show_left_out(rep: Report, items: list[cmp.Loaded]) -> None:
    """The closed partitions of every image: they are compared by presence and size only."""
    held = {it.label: leftout.of_parsed(it.image) for it in items if it.image is not None}
    rep.data["left_out"] = {label: leftout.show(rep, areas, label=label) for label, areas in held.items() if areas}
    if rep.legacy_text is not None:  # this text is printed in place of the report's findings and tables
        lines = [line for label, areas in held.items() if areas for line in leftout.announce(areas, label=label)]
        rep.legacy_text = "\n".join([rep.legacy_text.rstrip("\n"), *([""] if lines else []), *lines])


def _load(files: list[Path], label: list[str] | None, member: str | None, minimum: int = 2):
    if len(files) < minimum:
        raise typer.BadParameter(f"give at least {minimum} firmware files")
    try:
        items = cmp.load_inputs(files, label or None, member)
        for it in items:
            if it.image is not None:
                say_left_out(leftout.of_parsed(it.image), label=it.label, none=leftout.NO_PARTITION)
        return items
    except MstarfwError as e:
        raise _fail(e)


_FILES = typer.Argument(..., help="firmware .bin files or ZIPs")
_LABEL = typer.Option(None, "--label", help="short name for each file, in order; repeat")
_MEMBER = typer.Option(None, "--member", help="ZIP member to use")
_JSON = typer.Option(False, "--json")


@compare_app.command("partitions")
@report_command("compare partitions")
def partitions_cmd(files: list[Path] = _FILES, label: list[str] = _LABEL, member: str = _MEMBER, as_json: bool = _JSON) -> None:
    """Per partition: present or absent, size, identical or different across the inputs.

    Access: reads files only.
    """
    r = cmp.compare_partitions(_load(files, label, member))
    typer.echo(json.dumps(r, indent=1) if as_json else cmp.render_partitions(r))


@compare_app.command("resources")
@report_command("compare resources")
def resources_cmd(files: list[Path] = _FILES, label: list[str] = _LABEL, member: str = _MEMBER, as_json: bool = _JSON,
                  limit: int = typer.Option(10, help="examples per container")) -> None:
    """Structured diff of strings (per language), bitmaps (by pixel) and fonts (by glyph): first file against each other.

    Access: reads files only.
    """
    try:
        r = cmp.compare_resources(_load(files, label, member), limit)
    except MstarfwError as e:
        raise _fail(e)
    typer.echo(json.dumps(r, indent=1) if as_json else cmp.render_resources(r))


@compare_app.command("runs")
@report_command("compare runs")
def runs_cmd(a: Path = typer.Argument(..., help="first firmware (the one whose offsets are listed first)"), b: Path = typer.Argument(..., help="second firmware"),
             label: list[str] = _LABEL, member: str = _MEMBER, as_json: bool = _JSON,
             min_run: int = typer.Option(256, "--min-run", help="shortest run in bytes (>= 95)"),
             limit: int = typer.Option(25, help="rows in the table"), part: str = typer.Option("application", "--part",
             help="what to compare: `application` or a partition id")) -> None:
    """Byte runs of the application (or --part) of A that are identical in B, with offsets in both; JSON or table.

    Access: reads files only.
    """
    items = _load([a, b], label, member)
    try:
        m = cmp.shared_run_map(items[0], items[1], min_run, part)
    except MstarfwError as e:
        raise _fail(e)
    typer.echo(json.dumps(m, indent=1) if as_json else cmp.render_runs(m, limit))


def summary_report(s: dict, files: list[Path]) -> Report:
    """The `compare summary` result as a Report (reference conversion: identity_summary dict -> report.Report)."""
    rep = Report("compare summary", f"identity summary of {len(s['images'])} input(s)", subject=", ".join(str(f) for f in files),
                 data=s, legacy_text=cmp.render_summary(s))
    rows = []
    for r in s["images"]:
        if r["kind"] != "mstar-image":
            rep.add("info", "not-mstar", f"{r['label']}: not an MStar image (fingerprint only, not parsed)", "[C]", r["label"])
            rows.append([r["label"], r["size"], "", r["sha256"][:12], "", "", r["kind"]])
            continue
        if r["checks_ok"] is False:
            bad = [k for k, v in r["checks"].items() if not v]
            rep.add("fail", "image-checks", f"{r['label']}: failed {', '.join(bad)}", "[C]", r["label"])
        rows.append([r["label"], r["size"], r["app"]["inflated"], r["app"]["sha256"][:12], r["partitions"],
                     {True: "ok", False: "FAIL", None: "-"}[r["checks_ok"]], f"{len(r['resources'])} containers"])
    sec = rep.section("Images")
    sec.tables.append(Table(["label", "size", "app inflated", "app sha256", "parts", "checks", "resources"], rows))
    for key, title in (("identical_files", "identical files"), ("identical_applications", "identical applications")):
        for g in s[key]:
            rep.notes.append(f"{title}: {', '.join(g)}")
    rep.notes.append("stamp hints are regex matches in the application (dates, vN.N); hints only, not a parsed version field")
    return rep


@compare_app.command("summary")
def summary_cmd(files: list[Path] = _FILES, label: list[str] = _LABEL, member: str = _MEMBER, as_json: bool = JSON,
                fmt: str = FORMAT, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """One line per image: identity (sha256, application hash, checks, containers), and which inputs are identical.

    Access: reads files only.
    """
    with handled(as_json or fmt == "json"):
        items = cmp.load_inputs(files, label or None, member)
    rep = summary_report(cmp.identity_summary(items), files)
    show_left_out(rep, items)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.add_typer(compare_app, name="compare")
