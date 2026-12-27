"""`mstarfw components`: the hardware and software components a firmware image itself names (SoC, panel, EDID, USB hub, flash, ...)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.core.io import sha256
from mstarfw.image import components as comp
from mstarfw.image import identify as ident_mod
from mstarfw.image import leftout
from mstarfw.report import Report, Table

COLS = ["component", "detail", "presence", "evidence", "source"]


def build_report(data: bytes, subject: str, *, category: Optional[str] = None, candidates: bool = True) -> Report:
    found = comp.gather(data)
    shown = [c for c in found if (category is None or c.category == category) and (candidates or c.presence != "candidate")]
    rep = Report("components", f"{len(shown)} components named by the image ({len(found) - len(shown)} hidden)", subject=subject)
    for cat in comp.CATEGORIES:
        rows = [c for c in shown if c.category == cat]
        if rows:
            rep.section(cat).tables.append(Table(COLS, [[c.name, c.detail, c.presence, c.evidence, c.source] for c in rows]))
    cands = sum(c.presence == "candidate" for c in found)
    rep.notes.append("presence: identity = the image states it; named = a lone reference; candidate = one of an option list (the firmware can drive it, the board may not carry it) [I]; "
                     "driver = driver code or tables for the function are present")
    if cands:
        rep.notes.append(f"{cands} candidate rows come from option lists; they are not a bill of materials")
    rep.data = {"sha256": sha256(data), "size": len(data), "digest": comp.digest(found), "components": [c.as_dict() for c in shown],
                "left_out": leftout.show(rep, comp.left_out(data))}
    return rep


def components_cmd(path: Path = typer.Argument(..., help="a firmware image (or a ZIP with --member)"), member: Optional[str] = typer.Option(None, help="member of a ZIP"),
                   category: Optional[str] = typer.Option(None, "--category", help="only this category: " + ", ".join(comp.CATEGORIES)),
                   candidates: bool = typer.Option(True, "--candidates/--no-candidates", help="include option-list candidates (default yes)"),
                   fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """List the components the image names: scaler/SoC, PM MCU, loader stamps, panel strings, EDIDs, USB hub/PD/audio/LED part numbers, flash table, DDC, languages, signature tail.

    Access: reads files only.
    """
    with handled(as_json or fmt == "json"):
        if category is not None and category not in comp.CATEGORIES:
            raise typer.BadParameter(f"--category must be one of {', '.join(comp.CATEGORIES)}")
        rep = build_report(ident_mod.read_firmware(path, member), str(path), category=category, candidates=candidates)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.command("components")(components_cmd)
