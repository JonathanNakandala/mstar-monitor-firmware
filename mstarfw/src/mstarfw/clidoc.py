"""Markdown reference pages from the command line parsers themselves (argparse and Typer).

Standard library only, and no import of any tool: the caller builds the parsers and passes them in
(scripts/gen_cli_reference.py). The text is taken from the parsers' data, not from `--help` output, so
it does not depend on the terminal width, colours or the Python version.

A command says what it touches in a paragraph of its help that starts with `Access:`.
"""

from __future__ import annotations

import argparse
import inspect
import re
import types
import typing
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

ACCESS = "Access:"
# The first words an Access line may start with.
ACCESS_KINDS = ("reads", "writes", "talks to the monitor", "writes the monitor's flash", "without", "with")


@dataclass
class Param:
    name: str  # `--base`, `-q, --quiet` or `PATH`
    values: str = ""
    default: str = ""
    required: bool = False
    help: str = ""


@dataclass
class Command:
    name: str
    text: str  # help without the Access paragraph
    access: str = ""
    params: list[Param] = field(default_factory=list)
    group: bool = False


def split_access(text: str) -> tuple[str, str]:
    """(help without the Access paragraph, the access sentence)."""
    body, access = [], ""
    for para in inspect.cleandoc(text or "").split("\n\n"):
        if para.lstrip().startswith(ACCESS):
            access = " ".join(para.split())[len(ACCESS):].strip()
        else:
            body.append(para)
    return "\n\n".join(body).strip(), access


def summary(text: str) -> str:
    """The first sentence of the first paragraph."""
    first = " ".join(text.split("\n\n")[0].split())
    return re.split(r"(?<=[a-z)`]\\.)\\s+(?=[A-Z`])", first)[0].rstrip(".")


def default_text(value: object) -> str:
    if value is None or value is False or value == "" or value == [] or value == ():
        return ""
    if value is True:
        return "on"
    if isinstance(value, Enum):
        value = value.value
    if isinstance(value, (list, tuple)):
        return ", ".join(default_text(v) for v in value)
    if isinstance(value, int) and value >= 0x10000:
        return f"{value:#x}"
    return str(value)


def argparse_params(parser: argparse.ArgumentParser) -> list[Param]:
    out = []
    for a in parser._actions:  # argparse has no public list of its actions
        if isinstance(a, argparse._HelpAction) or a.help == argparse.SUPPRESS:
            continue
        if a.choices is not None:
            values = ", ".join(str(c) for c in a.choices)
        elif a.nargs == 0:
            values = "flag"
        elif a.type is Path:
            values = "path"
        elif a.type in (int, float):
            values = "integer" if a.type is int else "number"
        else:
            values = "integer" if isinstance(a.default, int) else "text"
        if isinstance(a, argparse._AppendAction):
            values += ", repeatable"
        out.append(Param(name=", ".join(a.option_strings) or a.dest.upper(), values=values,
                         default="" if a.nargs == 0 else default_text(a.default),
                         required=a.required, help=a.help or ""))
    return out


def _type_values(p) -> str:
    if p.is_flag if hasattr(p, "is_flag") else False:
        return "flag"
    described = getattr(p, "type_descriptor", None)
    if described is None:  # older Typer, on Click: the type object says it
        choices = getattr(p.type, "choices", None)
        return ", ".join(choices) if choices else p.type.name
    kind = described.annotation
    while typing.get_origin(kind) in (typing.Union, types.UnionType, list, typing.Annotated):
        kind = next(a for a in typing.get_args(kind) if a is not type(None))
    if isinstance(kind, type) and issubclass(kind, Enum):
        return ", ".join(str(m.value) for m in kind)
    return {bool: "flag", int: "integer", float: "number", Path: "path"}.get(kind, "text")


def typer_params(command) -> list[Param]:
    out = []
    for p in command.params:
        if getattr(p, "hidden", False) or p.name == "help":
            continue
        if p.param_type_name == "argument":
            name = p.name.upper()
        else:
            name = ", ".join(p.opts) + (" / " + ", ".join(p.secondary_opts) if p.secondary_opts else "")
        values = _type_values(p)
        if p.multiple or p.nargs == -1:
            values += ", repeatable"
        out.append(Param(name=name, values=values, default=default_text(p.default),
                         required=p.required, help=getattr(p, "help", None) or ""))
    return out


def typer_commands(group, path: tuple[str, ...] = ()) -> list[Command]:
    """Every command and command group below `group` (the result of typer.main.get_command), in order."""
    out = []
    for name, c in group.commands.items():
        if c.hidden:
            continue
        full = (*path, name)
        text, access = split_access(c.help)
        is_group = hasattr(c, "commands")
        out.append(Command(" ".join(full), text, access, typer_params(c), is_group))
        if is_group:
            out += typer_commands(c, full)
    return out


# -- Markdown ----------------------------------------------------------------------------------------

def md(text: str) -> str:
    """Help text as Markdown: nothing in it may be read as HTML, and option names are code (so that two
    hyphens are never typeset as a dash). Text already in backticks stays as it is."""
    parts = text.split("`")
    for i in range(0, len(parts), 2):
        plain = parts[i].replace("&", "&amp;").replace("<", "&lt;")
        parts[i] = re.sub(r"(?<![\w-])(--[a-z0-9][a-z0-9-]*)", r"`\1`", plain)
    return "`".join(parts)


def paragraphs(text: str) -> str:
    return "\n\n".join(md(" ".join(p.split())) for p in text.split("\n\n") if p.strip())


def cell(text: str) -> str:
    return md(" ".join(text.split())).replace("|", "\\|")


def anchor(name: str) -> str:
    return re.sub(r"[^a-z0-9_ -]", "", name.lower()).replace(" ", "-")


def table(head: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def param_table(params: list[Param]) -> str:
    rows = []
    for p in params:
        default = f"`{p.default}`" if p.default else ("required" if p.required else "")
        rows.append([f"`{p.name}`", cell(p.values), cell(default), cell(p.help)])
    return table(["Option or argument", "Value", "Default", "Meaning"], rows)


def page(title: str, generator: str, about: str, blocks: list[str]) -> str:
    """`about`: one sentence, the first paragraph. Search engines show it as the description of the page."""
    note = f"<!-- Generated by `{generator}`. Do not edit: change the help text in the code. -->"
    made = f"*Generated by `{generator}` from the help text in the code. Do not edit.*"
    return "\n\n".join([note, f"# {title}", about, made, *(b for b in blocks if b)]) + "\n"
