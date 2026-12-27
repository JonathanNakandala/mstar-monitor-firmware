"""`mstarfw doctor`: check the environment (Python, packages, repository, firmware files, tools, schemas). Read only.

Exit 0 when every NEEDED piece is fine, 1 when one is missing. A piece that only one part of the project uses, or that is
optional, is listed as "not here" with the way to get it: a fresh copy without firmware is a good result.
Prints paths, sizes and versions; never the contents of any firmware file.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit
from mstarfw.commands._hints import heading
from mstarfw.core import envcheck
from mstarfw.image import guide_after
from mstarfw.report import Report, Table

MARK = {"ok": "ok", "warn": "not here", "fail": "MISSING"}
NEEDED, PARTS, OPTIONAL = "Needed", "Needed only for one part", "Optional"


def _rows(checks: list[envcheck.Check]) -> list[list[str]]:
    """The checks as rows; the firmware files only the tests use are one row."""
    tests = [c for c in checks if c.part == "some tests"]
    rows = [[c.name, MARK[c.status], c.part, c.detail] for c in checks if c not in tests]
    if tests:
        here = [c.name for c in tests if c.status == "ok"]
        rows.append(["firmware for tests", MARK["ok" if len(here) == len(tests) else "warn"], "some tests", f"{len(here)} of {len(tests)} known files" + (f": {', '.join(here)}" if here else "")])
    return rows


def _fixes(checks: list[envcheck.Check]) -> list[list[str]]:
    """[what, how to get it], one row per way to get something: needed pieces first, then in the order of the tables."""
    order = sorted((c for c in checks if c.status != "ok" and c.fix), key=lambda c: (("needed", "part", "optional").index(c.need), c.part == "some tests"))
    fixes: dict[str, list[str]] = {}
    for c in order:
        fixes.setdefault(c.fix, []).append("firmware for tests" if c.part == "some tests" else c.name)
    return [[", ".join(dict.fromkeys(names)), fix] for fix, names in fixes.items()]


def build_report(checks: list[envcheck.Check], files: list[Path] | None = None) -> Report:
    counts = {s: sum(c.status == s for c in checks) for s in ("ok", "warn", "fail")}
    broken = [c for c in checks if c.status == "fail"]
    rep = Report("doctor", "Everything that is needed is here." if not broken else f"{len(broken)} needed piece(s) missing", subject="environment")
    for title, need in ((NEEDED, "needed"), (PARTS, "part"), (OPTIONAL, "optional")):
        if not (items := [c for c in checks if c.need == need]):
            continue
        sec = rep.section(title)
        cols = [0, 1, 2, 3] if need == "part" else [0, 1, 3]
        names = ["check", "state", "used for", "detail"]
        sec.tables.append(Table([names[i] for i in cols], [[r[i] for i in cols] for r in _rows(items)]))
    if fixes := _fixes(checks):
        rep.section("How to get what is not here").tables.append(Table(["to get", "do this"], fixes))
    for c in broken:
        rep.add("fail", f"{c.group.lower()}-{c.name.lower().replace(' ', '-')}", c.detail + (f". To fix: {c.fix}" if c.fix else ""), "[C]", c.name)
    rep.result = "result: " + (f"{len(broken)} needed piece(s) missing" if broken else "ready")
    if not broken and counts["warn"]:
        rep.result += "; what is not here is used only by the parts named above"
    if not broken and files is not None:
        g = guide_after.start(files)
        rep.result += f"\n\n{heading(g)}\n{g.text()}"
    rep.data = {"checks": [c.as_dict() for c in checks], "counts": counts}
    return rep


def doctor(repo: Optional[Path] = typer.Option(None, "--repo", help="repository root (default: found from the package or the current folder)"),
           fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Check what is installed: what every command needs, what only one part of the project uses, and how to get the rest.

    A fresh copy without firmware is fine. Exit 1 only when a needed piece is missing.

    Access: reads files and checks installed tools only.
    """
    root = envcheck.find_repo(hint=repo)
    rep = build_report(envcheck.collect(repo), None if as_json or fmt == "json" else envcheck.your_files(root))
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color, exit_code=1 if rep.data["counts"]["fail"] else 0)


def register(app: typer.Typer) -> None:
    app.command("doctor")(doctor)
