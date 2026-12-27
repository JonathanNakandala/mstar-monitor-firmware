"""`mstarfw board new FILE`: script what can be read from an image into a draft board description."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.commands.board import REPO, board_app
from mstarfw.image import boarddraft, boardfacts, boardfields, boardsafe
from mstarfw.image import library as lib
from mstarfw.report import Report, Table


def _short(value) -> str:
    text = value if isinstance(value, str) else json.dumps(value)
    if isinstance(value, int) and value >= 0x1000:
        text = hex(value)
    return text if len(text) <= 100 else text[:97] + "..."


@board_app.command("new")
def new_cmd(image: Path = typer.Argument(..., help="a firmware image or flash dump (not a ZIP)"),
            board_id: Optional[str] = typer.Option(None, "--id", help="id of the draft (default: from the file name)"),
            into: Optional[Path] = typer.Option(None, "--into", help="write the draft files into this folder (default: report only)"),
            against: Optional[str] = typer.Option(None, "--compare", help="compare the draft with this hand-written board"),
            repo: Optional[Path] = REPO, fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET,
            no_color: bool = NO_COLOR) -> None:
    """Draft a board from IMAGE. Key areas are never read; the draft is read only and protects the whole flash.

    Access: reads files; writes draft files only with --into.
    """
    with handled(as_json or fmt == "json"):
        root = (repo or lib.find_repo()).resolve()
        name = boarddraft.slug(board_id or image.stem)
        img = boardsafe.read(image)
        facts = boardfacts.collect(img)
        files = boarddraft.drafts(name, img, facts, root)
        rows = None
        if against:
            rows = boarddraft.compare(json.loads(files[f"{name}.json"]), boarddraft.hand_written(root, against), img.data, img.not_read)
        if into:
            boarddraft.write(into, files)
    rep = Report("board new", f"draft {name}: " + (f"{len(files)} files written to {into}" if into else "nothing written (--into DIR writes it)"),
                 subject=str(image))
    rep.section("Read from the image").tables.append(Table(
        ["fact", "value", "confidence", "source"],
        [[k, _short(v["value"]) if v["value"] is not None else "-", v["confidence"], v["source"]] for k, v in facts.items()]))
    rep.section("Not read").tables.append(Table(["from", "to", "why"], [
        ["-" if r["from"] is None else hex(r["from"]), "-" if r["to"] is None else hex(r["to"]), r["why"]] for r in img.not_read]))
    rep.section("Still missing").tables.append(Table(["field", "from", "note"],
                                                     [[m["field"], m["from"], m["note"]] for m in boardfields.missing()]))
    if rows is not None:
        rep.section(f"Draft against {against}").tables.append(Table(["field", "verdict", "draft", against], rows))
    rep.data = {"id": name, "facts": facts, "not_read": img.not_read, "written": sorted(files) if into else [],
                "comparison": {r[0]: r[1] for r in rows} if rows is not None else None}
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color, exit_code=0)


def register(app: typer.Typer) -> None:
    """`new` joins the `board` group at import; `commands/board.py` adds the group to the app."""
