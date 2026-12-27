"""`mstarfw toolchain`: the compiler, library, RTOS and build evidence a firmware image carries (strings only, offline)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.core.io import sha256
from mstarfw.image import identify as ident_mod
from mstarfw.image import leftout
from mstarfw.image import toolchain as tc
from mstarfw.report import Report, Table

COLS = ["kind", "text", "offset", "partition", "evidence"]


def build_report(data: bytes, subject: str, *, kind: Optional[str] = None) -> Report:
    res = tc.scan(data)
    shown = [f for f in res["findings"] if kind is None or f.kind == kind]
    summ = tc.summary(res)
    comp = "; ".join(summ["compiler"]) or "no compiler string found"
    rep = Report("toolchain", f"{len(shown)} toolchain findings; compiler: {comp}", subject=subject)
    if shown:
        rep.section("findings").tables.append(Table(COLS, [[f.kind, f.text, f"{f.offset:#x}", f.partition, f.evidence] for f in shown]))
    rep.notes.append("evidence: [C] matched text read from the bytes; [I] inferred from a code idiom (no string); a kind that is absent was looked for and not found [U]")
    if not res["parsed"]:
        rep.notes.append("this image is not an MStar container that can be read, so it was scanned as one raw region" + ("" if res["left_out"] else ": nothing was left out"))
    areas = leftout.show(rep, res["left_out"]) if res["parsed"] or res["left_out"] else []
    rep.data = {"sha256": sha256(data), "size": len(data), "parsed": res["parsed"], "left_out": areas, "summary": summ,
                "findings": [f.as_dict() for f in shown], "source_paths_total": res["source_paths_total"]}
    return rep


def toolchain_cmd(path: Path = typer.Argument(..., help="a firmware image (or a ZIP with --member)"), member: Optional[str] = typer.Option(None, help="member of a ZIP"),
                  kind: Optional[str] = typer.Option(None, "--kind", help="only this kind, e.g. gcc, keil-c51, libc, rtos, build-date, source-path"),
                  fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Identify the toolchain: GCC/.comment strings, DWARF producers, Keil C51/SDCC markers, libc/zlib/RTOS strings, build dates, SDK tags, source directories.

    Access: reads files only.
    """
    with handled(as_json or fmt == "json"):
        rep = build_report(ident_mod.read_firmware(path, member), str(path), kind=kind)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.command("toolchain")(toolchain_cmd)
