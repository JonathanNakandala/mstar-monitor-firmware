"""`mstarfw ghidra prepare IMAGE --out-dir DIR [--index TSV] [--run --ghidra-home DIR]`: inputs for the headless Ghidra export.

Offline. Writes the decompressed application, a memory-map JSON, a names plan (when an index is given), the apply script and
a headless launcher into NEW files. Ghidra is started only with both --run and --ghidra-home, always through analyzeHeadless
(never a GUI); the install is only read. Only the application is exported: no partition, no boot prefix and no standby bank,
and the closed areas of the application are zeros with a label (`image.leftout`).
"""

from __future__ import annotations

from pathlib import Path

import typer

from mstarfw.commands._common import JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.image import ghidra_prepare as gp
from mstarfw.image import leftout
from mstarfw.image.aliases import ALIAS_FILE_HELP, ALIAS_OPTION_HELP, Aliases
from mstarfw.image.model import FirmwareImage
from mstarfw.report import Report, Table

ghidra_app = typer.Typer(help="Prepare the headless Ghidra export of an image's application.", no_args_is_help=True)


@ghidra_app.command("prepare")
def prepare_cmd(image: Path = typer.Argument(..., help="firmware image or ZIP"), out_dir: Path = typer.Option(..., "--out-dir", help="directory for the new files"),
                index: Path = typer.Option(None, "--index", help="function index TSV (address = label, name, subsystem, ...); `mstarfw code starts IMAGE --tsv FILE` writes one"),
                code_end: int = typer.Option(None, "--code-end-offset", help="application offset where code ends (default: the Dell value for the Dell application)"),
                run: bool = typer.Option(False, "--run", help="run analyzeHeadless; needs --ghidra-home"),
                ghidra_home: Path = typer.Option(None, "--ghidra-home", help="Ghidra install directory (read only)"),
                alias: bool = typer.Option(False, "--alias", help=ALIAS_OPTION_HELP + " (written into ghidra_plan.json, needs --index)"),
                alias_file: Path = typer.Option(None, "--alias-file", help=ALIAS_FILE_HELP),
                member: str = typer.Option(None, help="member of a ZIP"),
                fmt: str = typer.Option("text", "--format", help="text, json, md or html"), as_json: bool = JSON, out: Path = OUT,
                quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Unpack IMAGE's application, write memory_map.json, the names plan and the headless launcher into --out-dir.

    Areas of the application that hold copy protection, or are closed as a precaution, are zeros in the file. The report and
    memory_map.json list them, and in Ghidra each has a label and a comment.

    Access: reads files; writes files into --out-dir; --run also runs Ghidra there.
    """
    if run and ghidra_home is None:
        raise typer.BadParameter("--run needs --ghidra-home (Ghidra is never started on its own)", param_hint="--run")
    with handled(as_json):
        img = FirmwareImage.view(image, member)
        if run:
            gp.headless_command(ghidra_home, out_dir)  # fail before writing anything
        summary = gp.prepare(img, out_dir, index, code_end, Aliases.load(alias_file) if alias or alias_file else None)
        rc = gp.run_headless(ghidra_home, out_dir) if run else None
    rep = Report("ghidra prepare", f"Ghidra inputs for {image}", subject=str(image))
    rep.section("Written").tables.append(Table(["file", "bytes"], [[n, (out_dir / n).stat().st_size] for n in summary["files"]]))
    rep.add("ok", "prepared", f"application {summary['application_size']:#x} bytes at {summary['load_address']:#x}, code end offset "
            f"{summary['code_end_offset'] if summary['code_end_offset'] is None else hex(summary['code_end_offset'])}", "[C]")
    if index:
        rep.add("info" if not summary["skipped"] else "warn", "index", f"{summary['functions']} functions planned, {len(summary['skipped'])} rows skipped", "[C]")
    if summary["functions_left_out"]:
        rep.add("info", "functions-left-out", f"{summary['functions_left_out']} row(s) of the index lie in left-out areas and were not applied", "[C]")
    areas = leftout.show(rep, summary["left_out"], summary["load_address"])
    if areas:
        rep.notes.append(f"The left-out areas are zeros in {gp.IMAGE_NAME}, not the firmware's data. {gp.MAP_NAME} lists them, and {gp.SCRIPT_NAME} "
                         "gives each a label (left_out_...) and a comment in Ghidra. If you import the file by hand, nothing marks the zeros.")
    rep.add("info", "withheld", f"only the application is exported. {gp.MAP_NAME} lists the boot area and every partition by place and length, with the reason", "[C]")
    rep.add("info", "headless", "run_ghidra_headless.sh runs analyzeHeadless" + (f" (exit {rc})" if run else "; not run (needs --run and --ghidra-home)"), "[C]")
    if run and gp.PLAN_NAME in summary["files"]:
        done = out_dir / gp.APPLIED_NAME
        if done.is_file():
            rep.add("ok", "applied", done.read_text(encoding="utf-8").strip(), "[C]")
        else:
            rep.add("warn", "not-applied", "Ghidra ran, but the names were not applied: look for `SCRIPT ERROR` in its output above", "[C]")
    rep.data = {**summary, "left_out": areas, "out_dir": str(out_dir), "ran": run, "ghidra_exit": rc}
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color, exit_code=None if rc in (None, 0) else 1)


def register(app: typer.Typer) -> None:
    app.add_typer(ghidra_app, name="ghidra")
