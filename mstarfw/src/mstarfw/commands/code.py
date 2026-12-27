"""`mstarfw code`: find code, functions and the users of a text or address in any MStar image. Read only.

    mstarfw code summary FILE              where code lies, function starts, load-address check
    mstarfw code refs FILE "some text"     which code uses this text, or an address (0x...)
    mstarfw code function FILE 0xADDRESS   the function there: callers, calls, texts, addresses
    mstarfw code starts FILE --tsv NEW     the function starts, as `ghidra prepare --index` reads them
    mstarfw code interrupts FILE           the timer interrupt handler and tick word, for a board file

The work is in `mstarfw.image.codescan`. It needs the compiled module `mstar_native`.
"""

from __future__ import annotations

import re
import shlex
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled, write_new
from mstarfw.core.errors import MstarfwError
from mstarfw.image import codescan, leftout
from mstarfw.image.codescan import KIND_TEXT, KINDS, Code, Start, Use
from mstarfw.report import Report, Table

code_app = typer.Typer(help="Find code, function starts and the users of a text or address in any MStar image.", no_args_is_help=True)

IMAGE = typer.Argument(..., help="firmware image, or a ZIP holding one")
MEMBER = typer.Option(None, "--member", help="member of a ZIP")
BASE = typer.Option(None, "--load-address", help="run-time address of the application's first byte, such as 0x203800 (default: what the file says)")
MAX = typer.Option(100, "--max-rows", min=1, help="most rows in a table of the text output; JSON has all")
CALLS = ("call into a left-out area", "calls into left-out areas")
SHORT = 60  # characters of a text in a table
MISSED = ("Not found does not mean unused: an address that is worked out at run time, menu text in the maker's own coding, and code in the "
          "boot area or in partitions are not seen.")


def _address(text: str) -> int | None:
    return int(text, 16) if re.fullmatch(r"0[xX][0-9a-fA-F]{1,8}", text) else None


def _number(text: str | None, option: str) -> int | None:
    if text is None:
        return None
    value = _address(text)
    if value is None:
        raise typer.BadParameter("give an address such as 0x203800", param_hint=option)
    return value


def _short(text: str) -> str:
    plain = "".join(c if c.isprintable() else " " for c in text)
    return plain if len(plain) <= SHORT else plain[: SHORT - 3] + "..."


def _table(rep: Report, title: str, columns: list[str], rows: list[list[Any]], most: int, empty: str) -> None:
    sec = rep.section(f"{title}: {len(rows)}" if rows else title)
    if rows:
        sec.tables.append(Table(columns, rows[:most]))
    else:
        sec.text = empty
    if len(rows) > most:
        sec.text = f"the first {most}; --max-rows shows more"


def _in(code: Code, at: int) -> str:
    f = code.function(at)
    return "-" if f is None else f"{f.address:#x}"


def _use_dict(code: Code, u: Use) -> dict[str, Any]:
    f = code.function(u.at)
    mark = {} if (what := code.precaution(u.target)) is None else {"grade": leftout.CAUTION, "what": what}
    return {"at": u.at, "target": u.target, "how": u.how, "list": u.via, "function": None if f is None else f.address, **mark}


def _how(u: Use) -> str:
    return u.how if u.via is None or u.how == "data word" else f"{u.how} [list at {u.via:#x}]"


def _target(code: Code, u: Use) -> str:
    return f"{u.target:#x}" + (f" [{leftout.CAUTION}]" if code.precaution(u.target) else "")


def _precautions(rep: Report, code: Code, uses: list[Use]) -> None:
    """Say what the mark `[precaution]` means, where a use has it."""
    words = Counter(what for u in uses if (what := code.precaution(u.target)))
    if words:
        rep.add("info", "precaution", f"{sum(words.values())} use(s) marked [{leftout.CAUTION}]: registers that may have to do with copy protection, "
                "or with something else (" + "; ".join(f"{n:,} {what}" for what, n in words.most_common()) + "). mstarfw lists the uses; it still "
                "refuses to read or write these registers in a monitor", "[I]")


@dataclass(frozen=True)
class Input:
    """The options that name the program: repeated in every suggested command."""

    image: Path
    member: str | None
    base: int | None

    def read(self) -> tuple[Code, int]:
        return codescan.read(self.image, self.member, self.base)

    def again(self, command: str, *more: str, base: int | None = None) -> str:
        base = self.base if base is None else base
        load = [] if base is None else ["--load-address", f"{base:#x}"]
        return shlex.join(["mstarfw", "code", command, str(self.image), *more, *load, *(["--member", self.member] if self.member else [])])


def _fit(rep: Report, code: Code, stated: int, given_by: Input) -> None:
    """The load-address finding, in every report: with a wrong load address everything else is wrong too."""
    f = code.fit
    given = f"load address {code.base:#x} " + ("(from the file)" if code.base == stated else f"(given; the file says {stated:#x})")
    counts = f"{f.hits} of {f.built} addresses that the code builds are the start of a text; the best other load address gives {f.other_hits}"
    if f.verdict == "fits":
        rep.add("ok", "load-address", f"{given} fits: {counts}", "[C]")
    elif f.verdict == "wrong":
        rep.add("warn", "load-address", f"{given} looks wrong: {counts} ({f.other:#x}). Texts, lists and guesses below cannot be trusted. Next: "
                + given_by.again("summary", base=f.other), "[I]")
    else:
        rep.add("info", "load-address", f"{given} is neither confirmed nor refuted: {counts}", "[U]")
    rep.data["load_address"] = {"used": code.base, "stated": stated, "verdict": f.verdict, "built": f.built, "texts": f.texts, "hits": f.hits,
                                "best_other": f.other, "best_other_hits": f.other_hits}


def _left_out(rep: Report, code: Code, function: Start | None = None) -> None:
    """What was not searched and what is not listed, at the end of every report."""
    if function is not None and (inside := code.hidden_uses(function.address, function.end)):
        rep.add("info", "left-out-uses", leftout.uses_text(inside, " in this function"), "[C]")
        rep.data["function"]["left_out_uses"] = inside
    if function is not None and (inside := code.hidden_calls(function.address, function.end)):
        rep.add("info", "left-out-calls", leftout.uses_text(inside, " in this function", *CALLS), "[C]")
        rep.data["function"]["left_out_calls"] = inside
    rep.data["left_out"] = leftout.show(rep, code.left_out, code.base)
    rep.data["left_out_uses"] = uses = code.hidden_uses()
    if uses:
        rep.add("info", "left-out-uses", leftout.uses_text(uses, " (whole application)"), "[C]")
    rep.data["left_out_calls"] = calls = code.hidden_calls() if code.calls_counted else None
    if calls:
        rep.add("info", "left-out-calls", leftout.uses_text(calls, " (whole application)", *CALLS), "[C]")
    if code.left_out and not code.calls_counted:
        rep.add("info", "left-out-calls", "calls into left-out areas are not listed, and not counted: the compiled module mstar_native is older than "
                f"this command. To count them, build it again in the repository folder: {codescan.BUILD}", "[C]")


@code_app.command("summary")
def summary_cmd(image: Path = IMAGE, load_address: Optional[str] = BASE, member: Optional[str] = MEMBER, fmt: str = FORMAT, as_json: bool = JSON,
                out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Say where code lies in the application, count function starts and texts, and check the load address.

    The load address is checked against every other one below 16 MiB: with the right one, many addresses that the code builds are
    the start of a text.

    Access: reads files only.
    """
    source = Input(image, member, _number(load_address, "--load-address"))
    with handled(as_json or fmt == "json"):
        code, stated = source.read()
    rep = Report("code summary", f"code in {image}", subject=str(image))
    _fit(rep, code, stated, source)
    if not code.starts:
        rep.add("warn", "no-code", "no function was found", "[C]")
    sec = rep.section("Code", f"application: {code.size} bytes at {code.base:#x} to {code.base + code.size:#x}")
    sec.tables.append(Table(["from", "to", "bytes", "read as code"], [[f"{a:#x}", f"{b:#x}", b - a, f"{100 * n // (b - a)} %"] for a, b, n in code.areas]))
    kinds = Counter(s.kind for s in code.starts)
    rep.section(f"Function starts: {len(code.starts)}").tables.append(Table(["found", "how", "meaning"], [[kinds[k], k, KIND_TEXT[k]] for k in KINDS]))
    listed = {w.target for w in code.words}
    only_listed = [t for t in code.texts if t.address not in code.used_texts and t.address in listed]
    unused = len(code.texts) - len(code.used_texts) - len(only_listed)
    rep.section(f"Texts: {len(code.texts)}").tables.append(Table(["texts", "meaning"], [
        [len(code.used_texts), "used by code directly"], [len(only_listed), "only their address in the data was found"],
        [unused, "nothing found that uses them"]]))
    rep.notes.append(MISSED)
    example = code.example_text()
    steps = [source.again("refs", example)] if example else []
    if code.calls:
        steps.append(source.again("function", f"{Counter(u.target for u in code.calls).most_common(1)[0][0]:#x}"))
    if code.starts:
        steps.append(source.again("starts", "--tsv", "starts.tsv"))
    if steps and code.fit.verdict != "wrong":
        rep.section("What to do next", "\n".join(steps)).pre = True
    rep.data |= {"application": {"address": code.base, "size": code.size}, "areas": [{"start": a, "end": b, "reached": n} for a, b, n in code.areas],
                 "functions": {k: kinds[k] for k in KINDS}, "calls": len(code.calls), "calls_outside": code.calls_outside,
                 "texts": {"all": len(code.texts), "used_by_code": len(code.used_texts), "only_in_data": len(only_listed), "no_user_found": unused},
                 "next": steps}
    _left_out(rep, code)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def _place(code: Code, address: int) -> str:
    if not code.inside(address):
        return "outside the application: working memory, a hardware register, or not an address"
    f, t = code.function(address), code.text_at(address)
    if f is not None:
        return f"the start of a function ({f.kind})" if f.address == address else f"in the function at {f.address:#x}"
    return f"in the text {_short(t.text)!r} at {t.address:#x}" if t is not None else "in the data"


@code_app.command("refs")
def refs_cmd(image: Path = IMAGE, query: str = typer.Argument(..., help="part of a text, or an address (0x...)"),
             ignore_case: bool = typer.Option(False, "-i", "--ignore-case", help="do not tell capital from small letters"),
             as_text: bool = typer.Option(False, "--text", help="search for a text even if the query looks like an address"),
             span: int = typer.Option(1, "--span", min=1, help="with an address: also the uses of the bytes behind it, this many in all"),
             load_address: Optional[str] = BASE, member: Optional[str] = MEMBER, max_rows: int = MAX, fmt: str = FORMAT, as_json: bool = JSON,
             out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Say which code uses a text or an address: a place in the program, working memory or a hardware register.

    A text is found by any part of it. A `list` is a row of addresses in the data; code that uses the list may use every entry.

    Access: reads files only.
    """
    source = Input(image, member, _number(load_address, "--load-address"))
    address = None if as_text else _address(query)
    if not query:
        raise typer.BadParameter("empty query", param_hint="QUERY")
    with handled(as_json or fmt == "json"):
        code, stated = source.read()
        if address is not None:
            found = [(address, _place(code, address), code.uses(address, address + span))]
        else:
            found = [(t.address, t.text, code.uses(t.address, t.end)) for t in code.find_texts(query, ignore_case)]
    rep = Report("code refs", f"{query!r} in {image}", subject=str(image))
    _fit(rep, code, stated, source)
    rep.notes.append(MISSED)
    users = [u for _, _, uses in found for u in uses]
    if not found:
        rep.add("warn", "no-text", f"no text of five or more characters holds {query!r}. Next: " + shlex.join(["mstarfw", "where", query, str(image)])
                + " also searches the partitions and menu text" + leftout.tail(code.left_out), "[C]")
    else:
        rep.add("ok" if users else "info", "uses", f"{len(users)} use(s) found" + ("" if address is not None else f" of {len(found)} text(s)"), "[C]")
    if address is not None:
        rep.section(f"{address:#x}", f"{address:#x} is {found[0][1]}")
        rows = [[_target(code, u), f"{u.at:#x}", _how(u), _in(code, u.at)] for u in users]
        _precautions(rep, code, users)
        _table(rep, "Used by", ["address", "at", "how", "in function"], rows, max_rows, "nothing found")
    elif found:
        rows = []
        for at, text, uses in found:
            rows += [[_short(text), f"{at:#x}", f"{u.at:#x}", _how(u), _in(code, u.at)] for u in uses] or [[_short(text), f"{at:#x}", "-", "nothing found", "-"]]
        _table(rep, "Texts and their users", ["text", "text at", "used at", "how", "in function"], rows, max_rows, "")
    first = next((f for u in users if (f := code.function(u.at))), None)
    if first is not None:
        rep.notes.append("Next: " + source.again("function", f"{first.address:#x}"))
    rep.data |= {"query": query, "kind": "text" if address is None else "address",
                 "found": [{"address": a, "text" if address is None else "place": t, "uses": [_use_dict(code, u) for u in uses]} for a, t, uses in found]}
    _left_out(rep, code)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


@code_app.command("function")
def function_cmd(image: Path = IMAGE, address: str = typer.Argument(..., help="an address in the function (0x...)"), load_address: Optional[str] = BASE,
                 member: Optional[str] = MEMBER, max_rows: int = MAX, fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET,
                 no_color: bool = NO_COLOR) -> None:
    """Show one function: who calls it, what it calls, and the texts and addresses it uses.

    Access: reads files only.
    """
    source, at = Input(image, member, _number(load_address, "--load-address")), _number(address, "ADDRESS")
    assert at is not None
    with handled(as_json or fmt == "json"):
        code, stated = source.read()
        f = code.function(at)
        callers = [] if f is None else code.uses(f.address, f.address + 1)
        if f is None:
            why = code.closed(at)
            where = f"left out by mstarfw and not searched: {why[1]} ({why[0]})" if why else f"{_place(code, at)}: no function was found there"
            raise MstarfwError(f"{at:#x} is {where}. The functions: " + source.again("starts"))
    rep = Report("code function", f"function at {f.address:#x} in {image}", subject=str(image))
    _fit(rep, code, stated, source)
    rep.add("info" if f.kind == "guess" else "ok", "start", f"{f.address:#x} to {f.end:#x} ({f.size} bytes): {KIND_TEXT[f.kind]}"
            + ("" if f.stack else "; it sets up no stack frame"), "[I]" if f.kind == "guess" else "[C]")
    inside = [u for u in code.refs if f.address <= u.at < f.end]
    texts = [(u, t) for u in inside if (t := code.text_at(u.target))]
    others = [u for u in inside if code.text_at(u.target) is None]
    calls = [u for u in code.calls if f.address <= u.at < f.end]
    _table(rep, "Used by", ["at", "how", "in function"], [[f"{u.at:#x}", _how(u), _in(code, u.at)] for u in callers], max_rows, "nothing found")
    _table(rep, "Calls", ["at", "how", "function"], [[f"{u.at:#x}", u.how, f"{u.target:#x}"] for u in calls], max_rows, "nothing found")
    _table(rep, "Texts", ["at", "text at", "text"], [[f"{u.at:#x}", f"{u.target:#x}", _short(t.text[u.target - t.address:])] for u, t in texts], max_rows,
           "none found")
    _table(rep, "Other addresses", ["at", "how", "address"], [[f"{u.at:#x}", u.how, _target(code, u)] for u in others], max_rows, "none found")
    _precautions(rep, code, others)
    rep.notes.append("The end is the last code found before the next function.")
    rep.data |= {"function": {"address": f.address, "end": f.end, "kind": f.kind, "stack_frame": f.stack}, "used_by": [_use_dict(code, u) for u in callers],
                 "calls": [_use_dict(code, u) for u in calls], "texts": [{**_use_dict(code, u), "text": t.text} for u, t in texts],
                 "addresses": [_use_dict(code, u) for u in others]}
    _left_out(rep, code, f)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


@code_app.command("starts")
def starts_cmd(image: Path = IMAGE, tsv: Optional[Path] = typer.Option(None, "--tsv", help="write the list to this NEW file, for `ghidra prepare --index`"),
               kind: str = typer.Option(",".join(KINDS), "--kind", help="which starts: called, pointer, guess (comma separated)"),
               load_address: Optional[str] = BASE, member: Optional[str] = MEMBER, max_rows: int = MAX, fmt: str = FORMAT, as_json: bool = JSON,
               out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """List the function starts; `--tsv` writes them for Ghidra.

    The file has the columns that `ghidra prepare --index` and `where --index` read. Its `address` is the run-time address minus
    0x3800, as in every function index here; the run-time address is in the last column.

    Access: reads files; `--tsv` writes a new file.
    """
    source = Input(image, member, _number(load_address, "--load-address"))
    kinds = tuple(k.strip() for k in kind.split(",") if k.strip())
    if not kinds or set(kinds) - set(KINDS):
        raise typer.BadParameter(f"takes {', '.join(KINDS)}", param_hint="--kind")
    with handled(as_json or fmt == "json"):
        code, stated = source.read()
        if tsv is not None:
            write_new(tsv, code.index_tsv(kinds).encode())
    starts = [s for s in code.starts if s.kind in kinds]
    rep = Report("code starts", f"{len(starts)} function starts in {image}", subject=str(image))
    _fit(rep, code, stated, source)
    if tsv is not None:
        rep.add("ok", "written", f"{len(starts)} starts in {tsv}"
                + (f", and {len(code.left_out)} row(s) that mark left-out areas" if code.left_out else ""), "[C]")
        if code.areas and code.fit.verdict != "wrong":
            rep.notes.append("Next: " + shlex.join(["mstarfw", "ghidra", "prepare", str(image), "--index", str(tsv), "--code-end-offset",
                                                    str(code.areas[-1][1] - code.base), "--out-dir", "my-ghidra", *(["--member", member] if member else [])]))
    else:
        rows = [[f"{s.address:#x}", s.size, s.kind, "yes" if s.stack else "no"] for s in starts]
        _table(rep, "Function starts", ["address", "bytes", "found", "stack frame"], rows, max_rows, "none found")
    rep.data |= {"starts": [{"address": s.address, "end": s.end, "kind": s.kind, "stack_frame": s.stack} for s in starts],
                 "code_end": code.areas[-1][1] if code.areas else None}
    _left_out(rep, code)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    from mstarfw.commands import code_interrupts

    code_interrupts.register(code_app)
    app.add_typer(code_app, name="code")
