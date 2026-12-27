#!/usr/bin/env python3
"""Write docs/reference/ from the help text of the firmware tool, the emulator and the flash tool. Opens no device.

  poetry run python scripts/gen_cli_reference.py           write the pages
  poetry run python scripts/gen_cli_reference.py --check   exit 1 when the pages are out of date

After a change of the emulator's help, renew its data first (in emulator-rs; this alone needs Rust):

  UPDATE_EMU_HELP=1 cargo test --locked -p emu-cli --bin emu reference

To document another command line: give it a function that builds its parser, and add a page in pages().
"""

import argparse
import dataclasses
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "mstarfw" / "src"), str(REPO)]

from mstarfw import clidoc  # noqa: E402

OUT = REPO / "docs" / "reference"
GENERATOR = "poetry run python scripts/gen_cli_reference.py"
EMU_HELP = REPO / "emulator-rs" / "crates" / "emu-cli" / "tests" / "golden" / "help.json"


def mstarfw() -> tuple[str, list[clidoc.Command]]:
    import typer

    from mstarfw.build import verify
    from mstarfw.cli import app
    from mstarfw.commands import _common

    root = typer.main.get_command(app)
    commands = clidoc.typer_commands(root)
    shared = {o.help for o in (_common.FORMAT, _common.JSON, _common.OUT, _common.QUIET, _common.NO_COLOR)}
    report: dict[str, clidoc.Param] = {}
    about = ("`mstarfw` reads, unpacks, changes and rebuilds firmware files of monitors with MStar scaler chips (MST9U4, MST9U3), "
             "such as the Dell UP2718Q, KTC M27P20P and Samsung Odyssey G5.")
    blocks = ["Every command works on files: none talks to a monitor or writes its flash.",
              "## Global options", "Given before the command: `mstarfw --log-level INFO check image.bin`.",
              clidoc.param_table([p for p in clidoc.typer_params(root)
                                  if not p.name.startswith(("--install", "--show"))])]
    for c in commands:
        if c.group:
            blocks += [f"## {c.name}", clidoc.paragraphs(c.text)]
            continue
        heading = "###" if " " in c.name else "##"
        own = [p for p in c.params if p.help not in shared]
        common = [p for p in c.params if p.help in shared]
        for p in common:
            report.setdefault(p.name, p)
        blocks += [f"{heading} {c.name}", clidoc.paragraphs(c.text), f"**Touches:** {clidoc.md(c.access)}",
                   clidoc.param_table(own) if own else "",
                   "Report options: " + ", ".join(f"`{p.name}`" for p in common) + "." if common else ""]
    module = clidoc.split_access(verify.parser().description.replace("Access:", "\n\nAccess:"))
    extra = clidoc.Command("mstarfw.build.verify", module[0], module[1])
    blocks += [f"## {extra.name}", clidoc.paragraphs(extra.text), "Run as `python -m mstarfw.build.verify`.", f"**Touches:** {clidoc.md(extra.access)}",
               clidoc.param_table(clidoc.argparse_params(verify.parser())),
               "## Report options",
               "Listed by name under the commands that take them. `--out` here saves the report to a new "
               "file, which a **Touches** line does not repeat.",
               clidoc.param_table(list(report.values()))]
    return clidoc.page("mstarfw", GENERATOR, about, blocks), [c for c in commands if not c.group] + [extra]


def fwtool() -> tuple[str, list[clidoc.Command]]:
    from fwtool import cli, helptext

    own = helptext.parsers()
    about = "`fwtool` backs up, builds and flashes firmware of the Dell UP2718Q monitor (MStar MST9U4 scaler chip) over its USB cable."
    blocks = ["> **As is, at your own risk.** A failed write can leave a monitor dead. This tool was used on one Dell UP2718Q with "
              "firmware M2T102 and refuses others. Read [the flash tool](../tools/flash-tool.md) first: it says how sure each "
              "part is.",
              "Run as `python fwtool COMMAND`, written `fwtool COMMAND` "
              "below.",
              "Without `--write` or `--execute` no command writes to a monitor's flash. `--simulate FILE` replaces the monitor "
              "with a simulated one."]
    commands = []
    for name, c in helptext.COMMANDS.items():
        commands.append(clidoc.Command(name, c.help[0].upper() + c.help[1:] + ".", c.access))
        blocks += [f"## {name}", clidoc.md(commands[-1].text), f"**Touches:** {clidoc.md(c.access)}.",
                   f"**Needs:** {clidoc.md(c.needs)}.", f"```sh\n{c.example}\n```"]
        if name in own:
            blocks.append(clidoc.param_table(clidoc.argparse_params(own[name])))
        elif c.options:
            blocks.append("Options, described under [Options](#options): " + ", ".join(f"`--{o}`" for o in c.options) + ".")
    blocks += ["## Options", "Shared by the commands above that have no table of their own.",
               clidoc.param_table([p for p in clidoc.argparse_params(cli.parser()) if p.name != "COMMAND"])]
    return clidoc.page("fwtool", GENERATOR, about, blocks), commands


def emu_param(a: dict) -> clidoc.Param:
    """One argument of the emulator's help data."""
    name = f"--{a['long']}" if a["long"] else a["id"].upper()
    values = ", ".join(choice for choice, _ in a["choices"]) or a["kind"]
    meanings = " ".join(f"`{choice}`: {text}." for choice, text in a["choices"] if text)
    return clidoc.Param(f"-{a['short']}, {name}" if a["short"] else name,
                        values + (", repeatable" if a["repeatable"] else ""), ", ".join(a["default"]), a["required"],
                        f"{a['help']}. {meanings}" if meanings else a["help"])


def emu_commands(data: dict, path: tuple[str, ...] = ()) -> list[clidoc.Command]:
    """Every command below `data`, a group before its commands."""
    out = []
    for c in data["commands"]:
        name = (*path, c["name"])
        out.append(clidoc.Command(" ".join(name), c["help"] + ".", c["access"], [emu_param(a) for a in c["arguments"]],
                                  bool(c["commands"])))
        out += emu_commands(c, name)
    return out


def emu_usage(c: clidoc.Command) -> str:
    """The command with what it needs; brackets mark what may be left out."""
    words = ["emu", c.name]
    for p in c.params:
        name = p.name.split(", ")[-1]
        if not name.startswith("-"):
            name += "..." if p.values.endswith(", repeatable") else ""
            words.append(name if p.required else f"[{name}]")
        elif p.required:
            words.append(f"{name} {'PATH' if p.values == 'path' else 'VALUE'}")
    if any(p.name.startswith("-") and not p.required for p in c.params):
        words.append("[OPTIONS]")
    return " ".join(words)


def emu() -> tuple[str, list[clidoc.Command]]:
    """From the emulator's help as data, so that neither Rust nor a built emulator is needed. A test of the emulator
    (emulator-rs/crates/emu-cli/src/reference.rs) keeps the data equal to the program, and says how to renew it."""
    data = json.loads(EMU_HELP.read_text(encoding="utf-8"))
    commands = emu_commands(data)
    shared: dict[tuple, list[clidoc.Param]] = {}
    for p in (p for c in commands for p in c.params if p.name.startswith("-")):
        shared.setdefault(dataclasses.astuple(p), []).append(p)
    common = [ps[0] for ps in shared.values() if len(ps) >= 3]
    # An option with two shared meanings (--limit) stays in the tables of its commands.
    common = [p for p in common if sum(p.name == other.name for other in common) == 1]
    about = ("`emu` is an emulator that runs the firmware of monitors with MStar scaler chips (MST9U4, and less of MST9U3 and "
             "MST9U5) on a computer, such as the Dell UP2718Q and UP3218K, KTC M27P20P and Dough Spectrum One.")
    blocks = ["Every command works on files: none talks to a monitor, writes its flash or uses the network.",
              "Run as `emulator-rs/target/release/emu COMMAND`, written `emu COMMAND` below. What it is for and how to start: "
              "[Emulator](../tools/emulator.md).",
              "## Global options", "Accepted by every command.",
              clidoc.param_table([emu_param(a) for a in data["arguments"]])]
    for c in commands:
        blocks += [f"{'###' if ' ' in c.name else '##'} {c.name}", clidoc.paragraphs(c.text)]
        if c.group:
            continue
        own = [p for p in c.params if p not in common]
        blocks += [f"**Touches:** {clidoc.md(c.access)}", f"```text\n{emu_usage(c)}\n```",
                   clidoc.param_table(own) if own else "",
                   "[Shared options](#shared-options): " + ", ".join(f"`{p.name}`" for p in c.params if p in common) + "."
                   if len(own) < len(c.params) else ""]
    blocks += ["## Shared options", "Listed by name under the commands that take them.", clidoc.param_table(common)]
    return clidoc.page("emu", GENERATOR, about, blocks), [c for c in commands if not c.group]


def index(tools: dict[str, list[clidoc.Command]]) -> str:
    about = ("All commands for unpacking, changing, emulating and flashing the firmware of monitors with MStar scaler chips such as "
             "the MST9U4, and what each one touches.")
    blocks = ["The [firmware tool](../tools/firmware-tool.md) `mstarfw` and the [emulator](../tools/emulator.md) `emu` only work on "
              "files. The [flash tool](../tools/flash-tool.md) `fwtool` can write to a monitor."]
    for tool, commands in tools.items():
        rows = [[f"[`{c.name}`]({tool}.md#{clidoc.anchor(c.name)})", clidoc.cell(clidoc.summary(c.text)),
                 clidoc.cell(c.access)] for c in commands]
        blocks += [f"## {tool}", clidoc.table(["Command", "What it does", "What it touches"], rows)]
    return clidoc.page("Command reference", GENERATOR, about, blocks)


def pages() -> dict[str, str]:
    lib_page, lib_commands = mstarfw()
    flash_page, flash_commands = fwtool()
    emu_page, emu_list = emu()
    return {"index.md": index({"mstarfw": lib_commands, "emu": emu_list, "fwtool": flash_commands}),
            "mstarfw.md": lib_page, "emu.md": emu_page, "fwtool.md": flash_page}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="write nothing; exit 1 if a page is out of date")
    args = ap.parse_args(argv)
    wanted = pages()
    stale = [n for n, text in wanted.items()
             if not (OUT / n).is_file() or (OUT / n).read_text(encoding="utf-8") != text]
    if args.check:
        for name in stale:
            print(f"out of date: docs/reference/{name}; run `{GENERATOR}`")
        return 1 if stale else 0
    OUT.mkdir(parents=True, exist_ok=True)
    for name, text in wanted.items():
        (OUT / name).write_text(text, encoding="utf-8")
    print(f"wrote {len(wanted)} pages to docs/reference/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
