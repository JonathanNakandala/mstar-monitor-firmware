"""`mstarfw board`: check the board descriptions and show how far each board is supported. Read only."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.image import boardcheck, boardfiles
from mstarfw.image import library as lib
from mstarfw.report import Report, Table

board_app = typer.Typer(help="Board (monitor) descriptions: check them and show support levels. Read only; never changes a profile.",
                        no_args_is_help=True)

REPO = typer.Option(None, "--repo", help="repository root (default: found from the current folder)")


def _load(repo: Optional[Path]) -> boardfiles.Boards:
    return boardfiles.load((repo or lib.find_repo()).resolve())


@board_app.command("check")
def check_cmd(repo: Optional[Path] = REPO, fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET,
              no_color: bool = NO_COLOR) -> None:
    """Compare the emulator profiles, mstarfw profiles and protected-area files. Exit 1 only for broken files.

    Access: reads files only.
    """
    with handled(as_json or fmt == "json"):
        boards = _load(repo)
        errors, findings = boardcheck.errors(boards), boardcheck.findings(boards)
    rep = Report("board check", f"{len(errors)} error(s), {len(findings)} finding(s)", subject=str(boards.repo))
    for line in errors:
        rep.add("fail", "error", line, "[C]")
    for line in findings:
        rep.add("info", "finding", line, "[C]")
    rep.data = {"errors": errors, "findings": findings}
    rep.result = "result: " + ("files are broken" if errors else "no broken files; findings are for review")
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color, exit_code=1 if errors else 0)


@board_app.command("status")
def status_cmd(repo: Optional[Path] = REPO, fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET,
               no_color: bool = NO_COLOR) -> None:
    """Support level of every board, computed from its files (identified, boots, interactive, patchable).

    Access: reads files only.
    """
    with handled(as_json or fmt == "json"):
        boards = _load(repo)
        rows = boardcheck.status_rows(boards)
    rep = Report("board status", f"{len(rows)} board(s)", subject=str(boards.repo))
    rep.section("Support").tables.append(Table(
        ["board", "level", "next level needs", "unconfirmed groups", "flashing levels"], rows,
        "computed from what the files declare; no firmware was booted. Flashing is a separate decision per board."))
    rep.data = {"boards": {r[0]: {"level": r[1], "missing": r[2], "unconfirmed": r[3], "flashing": r[4]} for r in rows}}
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color, exit_code=0)


def register(app: typer.Typer) -> None:
    app.add_typer(board_app, name="board")
