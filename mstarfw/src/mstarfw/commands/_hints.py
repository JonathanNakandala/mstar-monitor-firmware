"""Shows the advice of `mstarfw.image.guide` after a command, on stderr. Only for a person: never with `--json`, another
`--format`, `--out` for the report, or `--quiet`, and stdout stays as it is.

`after_success` is called by `emit`, `after_failure` by `fail` (see `_common.py`). A command takes part when its name is in a table
here. `triage` and `doctor` print the advice as part of their report instead.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer

from mstarfw.core.errors import FormatError, MstarfwError
from mstarfw.image import guide, guide_after
from mstarfw.image.guide_parts import Guide

TITLE = "what to do next"
WITH_POETRY = "(installed with Poetry? put `poetry run` in front of mstarfw)"
# Commands after which the advice for the file is shown.
FIRST = ("identify", "list", "check")
# Commands that read one firmware file: when one fails on a file that is no whole image, the advice says what the file is.
READERS = frozenset({*FIRST, "triage", "extract", "verify", "unpack", "map", "components", "toolchain", "classify", "trust-map", "resources", "rawstrings",
                     "strings list", "app-strings list", "app-strings menu", "tables list", "tables extract", "fald info", "osd render", "font map", "edid list",
                     "edid dump", "pm info", "pm extract", "pm mirror", "board new", "preflight", "patch check", "patch apply", "ghidra prepare"})
FILE_PARAMS = ("path", "image", "source", "images", "paths")


def _context() -> Any:
    try:
        from typer._click.globals import get_current_context
    except ImportError:  # an older Typer uses the click package
        from click import get_current_context
    return get_current_context(silent=True)


def _command(ctx: Any) -> str:
    names = []
    while ctx is not None and ctx.parent is not None:
        names.append(ctx.info_name)
        ctx = ctx.parent
    return " ".join(reversed(names))


def _file(params: dict[str, Any]) -> Path | None:
    for name in FILE_PARAMS:
        v = params.get(name)
        v = v[0] if isinstance(v, (list, tuple)) and len(v) == 1 else v
        if isinstance(v, (str, Path)) and Path(v).is_file():
            return Path(v)
    return None


def heading(g: Guide) -> str:
    return f"{TITLE} {WITH_POETRY}" if any(s["command"].startswith("mstarfw ") for s in g.steps) else TITLE


def _show(g: Guide | None) -> None:
    if g is not None:
        typer.echo(f"\n{heading(g)}\n{g.text()}", err=True)


def after_success(command: str) -> None:
    ctx = _context()
    if ctx is None or _command(ctx) != command:
        return
    p = ctx.params
    try:
        if command in FIRST and (path := _file(p)):
            _show(guide.look(path, after=command))
        elif command == "extract":
            _show(guide_after.extracted(p["out"]))
        elif command == "unpack":
            _show(guide_after.unpacked(p["image"], p["directory"]))
        elif command == "board new" and p["into"]:
            _show(guide_after.drafted(p["image"], p["into"], p["board_id"]))
    except (MstarfwError, OSError, ValueError):
        return  # the command itself worked: advice must not turn that into a failure


def after_failure(error: BaseException) -> None:
    ctx = _context()
    if ctx is None or ctx.params.get("quiet") or _command(ctx) not in READERS:
        return
    command, path = _command(ctx), _file(ctx.params)
    try:
        if path is None:
            folder = next((v for v in (ctx.params.get(n) for n in FILE_PARAMS) if isinstance(v, Path) and v.is_dir()), None)
            _show(guide_after.folder(folder) if folder and isinstance(error, IsADirectoryError) else None)
            return
        g = guide.look(path, after=command)
        if g.case not in guide.IMAGE_CASES:
            _show(g)
        elif command == "board new" and isinstance(error, FormatError):
            _show(g)  # a ZIP: the image has to come out first
    except (MstarfwError, OSError, ValueError):
        return
