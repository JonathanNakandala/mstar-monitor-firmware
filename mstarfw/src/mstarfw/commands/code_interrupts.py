"""`mstarfw code interrupts`: the timer interrupt handler and the tick counter word, for a board file. Read only."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.image import interrupts, leftout
from mstarfw.report import Report, Table

SURE = {True: "likely", False: "possible"}
ROLES = {"entry": "what the exception hands over to", "timer function": "the timer's own function"}
CHECK = ("Check this before you rely on it: put the two lines into the board file, run `emu discover` again, and see that the word goes up and "
         "the program gets further. The code was read, not run.")


def lines(c: interrupts.Candidate) -> str:
    """The two lines for the `interrupt` group of a board file."""
    word = "null" if c.tick_word is None else f'"{c.tick_word:#x}"'
    return f'"handler": "{c.address:#x}",\n"tick_word": {word}'


def interrupts_cmd(image: Path = typer.Argument(..., help="firmware image, or a ZIP holding one"),
                   member: Optional[str] = typer.Option(None, "--member", help="member of a ZIP"),
                   load_address: Optional[str] = typer.Option(None, "--load-address", help="run-time address of the application's first byte (default: what the file says)"),
                   fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Find the timer interrupt handler and the tick counter word, which a board file needs (`interrupt.handler`, `interrupt.tick_word`).

    It follows the exception entries of the start-up code to the routine that the timer interrupt runs, and looks for the word that the
    timer's function counts in. A result is `likely` or `possible`, never certain.

    Access: reads files only.
    """
    from mstarfw.commands.code import _number

    base = _number(load_address, "--load-address")
    with handled(as_json or fmt == "json"):
        found = interrupts.find(image, member, base)
    rep = Report("code interrupts", f"timer interrupt handler in {image}", subject=str(image))
    best = found.candidates[0] if found.candidates else None
    if best is None:
        rep.add("warn", "no-handler", "nothing found: no routine that the interrupts run could be read. The two values have to be found by hand", "[U]")
    elif best.tick_word is None:
        rep.add("warn", "no-tick-word", f"a possible handler was found at {best.address:#x}, but no tick word", "[U]")
    elif best.likely:
        rep.add("ok", "likely", f"handler {best.address:#x} and tick word {best.tick_word:#x} are likely", "[I]")
    else:
        rep.add("warn", "possible", f"handler {best.address:#x} and tick word {best.tick_word:#x} are possible, not more", "[U]")
    for note in found.notes:
        rep.add("info", "note", note, "[I]")
    if found.candidates:
        sec = rep.section(f"Candidates: {len(found.candidates)}", "the best first; `likely` and `possible` say how sure, neither is certain")
        sec.tables.append(Table(["handler", "tick word", "how sure", "what it is"], [
            [f"{c.address:#x}", "-" if c.tick_word is None else f"{c.tick_word:#x}", SURE[c.likely], ROLES[c.role]] for c in found.candidates]))
        for c in found.candidates:
            rep.section(f"Why {c.address:#x}", "\n".join(f"- {e}" for e in c.evidence)).pre = True
    if best is not None and best.tick_word is not None:
        rep.section("For the board file, group `interrupt` (check this)", lines(best)).pre = True
        rep.notes.append(CHECK)
    rep.data |= {"candidates": [{"handler": c.address, "tick_word": c.tick_word, "certainty": SURE[c.likely], "role": c.role,
                                 "evidence": list(c.evidence)} for c in found.candidates],
                 "board_file": None if best is None or best.tick_word is None else {"handler": f"{best.address:#x}", "tick_word": f"{best.tick_word:#x}"}}
    rep.data["left_out"] = leftout.show(rep, list(found.left_out), None)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(code_app: typer.Typer) -> None:
    code_app.command("interrupts")(interrupts_cmd)
