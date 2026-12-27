"""Shared plumbing for commands: output options, error handling, `emit`.

A report command looks like this (see `commands/check.py` for a complete one):

    def my_cmd(path: Path, fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET,
               no_color: bool = NO_COLOR) -> None:
        \"\"\"One-line help.\"\"\"
        with handled(as_json or fmt == "json"):          # MstarfwError / OSError -> structured error, exit 3
            report = build_report(FirmwareImage.read(path))
        emit(report, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)   # prints/writes, then exits

Exit codes: 0 ok, 1 findings, 2 usage (Typer), 3 input error, 4 not firmware (`identify`, `triage`). See `mstarfw.report.model`.
"""

from __future__ import annotations

import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, NoReturn

import typer

from mstarfw.commands import _hints
from mstarfw.core.errors import MstarfwError, RefusedError
from mstarfw.report import EXIT_INPUT, FORMATS, Report, render

FORMAT = typer.Option("text", "--format", help="text, json, md or html")
JSON = typer.Option(False, "--json", help="same as --format json")
OUT = typer.Option(None, "--out", help="write the report to this NEW file instead of stdout (never overwritten)")
QUIET = typer.Option(False, "--quiet", "-q", help="print nothing; the exit code carries the result")
NO_COLOR = typer.Option(False, "--no-color", help="never colour text output (colour is only used on a terminal)")


def error_text(e: BaseException, as_json: bool = False) -> str:
    if as_json:
        return json.dumps({"error": {"type": type(e).__name__, "message": str(e), "exit_code": EXIT_INPUT}}, indent=2)
    return f"error: {e}"


def fail(e: BaseException, *, as_json: bool = False, code: int = EXIT_INPUT) -> NoReturn:
    """Structured error: `error: message` on stderr (JSON object on stdout with --json), then exit `code` (3: input error)."""
    if as_json:
        typer.echo(error_text(e, True))
    else:
        typer.echo(error_text(e), err=True)
        _hints.after_failure(e)
    raise typer.Exit(code)


@contextmanager
def handled(as_json: bool = False) -> Iterator[None]:
    """Turn the library's deliberate errors and OS errors into a structured error and exit code 3."""
    try:
        yield
    except (MstarfwError, OSError) as e:
        fail(e, as_json=as_json)


def refuse_existing(*paths: Path) -> None:
    """Refuse when a file to be written exists (a symlink counts, dangling or not) or two outputs are one file.

    Call with every output of a command before writing the first.
    """
    for p in paths:
        if os.path.lexists(p):
            raise RefusedError(f"{p} exists; never overwritten")
    if len({os.path.realpath(p) for p in paths}) != len(paths):
        raise RefusedError(f"{', '.join(map(str, paths))}: two outputs are the same file")


def write_new(path: Path, data: bytes) -> None:
    """Write a NEW file, creating its directory. Exclusive create: a file that appears meanwhile is not replaced."""
    refuse_existing(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "xb") as f:
            f.write(data)
    except FileExistsError as e:
        raise RefusedError(f"{path} exists; never overwritten") from e


def pick_format(fmt: str, as_json: bool) -> str:
    f = "json" if as_json else fmt
    if f not in FORMATS and f != "markdown":
        raise typer.BadParameter(f"--format must be one of {', '.join(FORMATS)}", param_hint="--format")
    return f


def emit(report: Report, *, fmt: str = "text", as_json: bool = False, out: Path | None = None, quiet: bool = False,
         no_color: bool = False, exit_code: int | None = None) -> NoReturn:
    """Render `report` to stdout (or a NEW file with `out`), then exit with its exit code. `quiet` prints nothing."""
    f = pick_format(fmt, as_json)
    color = f == "text" and not no_color and out is None and sys.stdout.isatty() and "NO_COLOR" not in __import__("os").environ
    text = render(report, f, color=color)
    code = report.exit_code if exit_code is None else exit_code
    if out is not None:
        if out.exists():
            fail(FileExistsError(f"{out} exists; never overwritten"), as_json=as_json)
        with handled(as_json):
            write_new(out, (text + ("" if text.endswith("\n") else "\n")).encode("utf-8"))
    elif not quiet:
        typer.echo(text)
        if f == "text":
            _hints.after_success(report.command)
    raise typer.Exit(code)
