"""`@report_command`: give an existing command the Report plumbing without touching its body.

A command written before the Report model prints its result with `typer.echo` and signals trouble with `typer.Exit`.
Decorate it with `@report_command("font info")` and it gains `--json`, `--format text|json|md|html`, `--out`, `--quiet`
and `--no-color`, and the exit-code ladder (0 ok, 1 findings, 2 usage, 3 input error):

* default text output is the command's own output, byte for byte (`Report.legacy_text`);
* `--json` runs the command in its own JSON mode when it has an `as_json` parameter (else it parses the printed output
  when that is JSON, else it keeps the printed lines) and wraps the result in the report envelope under `data`;
* `--format md|html` show the printed output as a preformatted section;
* a library error (`MstarfwError`, `OSError`) or a legacy `error: ...` + `Exit(2)` becomes a structured error, exit 3;
* exit 4 (`identify`: not firmware) is kept as it is, without a finding;
* any other non-zero `typer.Exit` from the body (e.g. `verify`: image not identical) becomes a `fail` finding, exit 1;
* an option the command already owns is left alone: `--out` (its primary output file, so the report goes to stdout)
  and `--format` (a file format, e.g. `strings export`), in which case only `--json` selects the report format.

New commands should build a `Report` themselves and call `emit` (see `_common.py`); this adapter is for the long tail.
"""

from __future__ import annotations

import functools
import inspect
import io
import json
import sys
import typing
from contextlib import redirect_stderr, redirect_stdout
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Callable

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, fail, pick_format
from mstarfw.core.errors import MstarfwError
from mstarfw.image import leftout
from mstarfw.image.leftout import Area
from mstarfw.report import Report, Section
from mstarfw.report.model import EXIT_NOT_FIRMWARE


_Said = tuple[str, list[Area], "int | None", "str | None", "str | None"]
_SAID: ContextVar[list[_Said] | None] = ContextVar("left_out", default=None)


def say_left_out(areas: list[Area], base: int | None = None, label: str = "", none: str | None = None,
                 note: str | None = None) -> None:
    """For the body of a `@report_command`: what it did not read. Every output format gets it, in the words of
    `image.leftout`; the JSON has it under `data.left_out`. `none`: what to say when `areas` is empty.
    `note`: one more remark about the file."""
    said = _SAID.get()
    if said is not None:
        said.append((label, areas, base, none, note))


def _put(rep: Report, said: list[_Said]) -> list[str]:
    """Add the announcements to the report; returns them as lines for the plain text output."""
    lines, rows = [], []
    for label, areas, base, none, note in said:
        if areas or none is None:
            lines += leftout.announce(areas, base, label)
            rows += [({"file": label} if label else {}) | r for r in leftout.show(rep, areas, base, label)]
        else:
            lines.append((f"{label}: " if label else "") + none)
            rep.add("info", "left-out", lines[-1], "[U]")
        if note:
            lines.append((f"{label}: " if label else "") + note)
            rep.notes.append(lines[-1])
    if said:
        rep.data["left_out"] = rows
    return lines


class InputProblem(Exception):
    """A legacy `error: message` + `Exit(2)` from a command body, reported as an input error."""


def _declared(p: inspect.Parameter) -> set[str]:
    d = p.default
    return {x for x in getattr(d, "param_decls", None) or [] if isinstance(x, str)}


def _first_path(kw: dict[str, Any]) -> str:
    for v in kw.values():
        if isinstance(v, Path):
            return str(v)
        if isinstance(v, list) and v and isinstance(v[0], Path):
            return str(v[0])
    return ""


def _data_of(text: str) -> dict[str, Any]:
    """The printed output as the report's `data`: parsed JSON when it is JSON, else the printed lines."""
    try:
        v = json.loads(text)
    except ValueError:
        return {"output": text.splitlines()}
    return v if isinstance(v, dict) else {"items": v}


def report_command(name: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorator: see the module docstring. `name` is the command name recorded in the report ("font info")."""

    def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
        sig = inspect.signature(fn)
        hints = typing.get_type_hints(fn)
        params = [p.replace(annotation=hints.get(p.name, p.annotation)) for p in sig.parameters.values()]
        names = {p.name for p in params}
        decls = set().union(*[_declared(p) for p in params]) if params else set()
        own_json = "as_json" in names
        params = [p for p in params if p.name != "as_json"]
        add: dict[str, tuple[Any, Any]] = {"as_json": (bool, JSON)}
        if "fmt" not in names and "--format" not in decls:
            add["fmt"] = (str, FORMAT)
        if "out" not in names and "--out" not in decls:
            add["out"] = (Path, OUT)
        add.update(quiet=(bool, QUIET), no_color=(bool, NO_COLOR))
        extras = [inspect.Parameter(k, inspect.Parameter.KEYWORD_ONLY, default=d, annotation=t) for k, (t, d) in add.items()]

        @functools.wraps(fn)
        def wrapper(**kw: Any) -> None:
            as_json = bool(kw.pop("as_json"))
            fmt = kw.pop("fmt") if "fmt" in add else ("json" if as_json else "text")
            out = kw.pop("out") if "out" in add else None
            quiet, no_color = kw.pop("quiet"), kw.pop("no_color")
            f = pick_format(fmt, as_json)
            if own_json:
                kw["as_json"] = f == "json"
            subject = _first_path(kw)
            buf_o, buf_e = io.StringIO(), io.StringIO()
            code = 0
            token = _SAID.set([])
            try:
                with redirect_stdout(buf_o), redirect_stderr(buf_e):
                    try:
                        fn(**kw)
                    except typer.Exit as e:
                        code = int(e.exit_code or 0)
                        if code == 2 and buf_e.getvalue().startswith("error:"):
                            raise InputProblem(buf_e.getvalue()[len("error:"):].strip()) from None
            except InputProblem as e:
                fail(e, as_json=f == "json")
            except (MstarfwError, OSError) as e:
                fail(e, as_json=f == "json")
            finally:
                said = _SAID.get() or []
                _SAID.reset(token)
            if buf_e.getvalue():
                sys.stderr.write(buf_e.getvalue())
            if code == 3:  # the body already reported an input error through `fail`
                sys.stdout.write(buf_o.getvalue())
                raise typer.Exit(3)
            text = buf_o.getvalue()
            body = text[:-1] if text.endswith("\n") else text
            lines = [ln for ln in body.splitlines() if ln.strip()]
            rep = Report(name, exit_override=code if code == EXIT_NOT_FIRMWARE else None, title=(lines[0] if lines and lines[0][0] not in "{[" else name)[:200], subject=subject)
            if code and code != EXIT_NOT_FIRMWARE:
                rep.add("fail", "nonzero-exit", f"{name} exited with code {code}; see the output", "[C]")
            if f == "json":
                rep.data = _data_of(body)
                _put(rep, said)
            else:
                body = "\n".join([body, *_put(rep, said)]) if said else body
                rep.legacy_text = body
                rep.sections.append(Section("Output", body, pre=True))
            emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet or (f == "text" and body == "" and out is None),
                 no_color=no_color)

        wrapper.__signature__ = sig.replace(parameters=params + extras)  # type: ignore[attr-defined]
        wrapper.__annotations__ = {**{p.name: p.annotation for p in params}, **{e.name: e.annotation for e in extras}}
        if hasattr(wrapper, "__wrapped__"):
            del wrapper.__wrapped__  # Typer must read the new signature, not the original one
        wrapper.report_command = name  # type: ignore[attr-defined]
        return wrapper

    return deco
