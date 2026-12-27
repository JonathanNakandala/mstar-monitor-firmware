"""`mstarfw fald info IMAGE`: find the local-dimming (FALD) config struct in the application and report its layout generation
(A/B/C), LED and statistics grids, rise/fall bytes, thresholds, style and boot strength, with file offsets. Offline and
read-only; only the inflated application is read. Logic: `image/fald.py`.

Offsets are in the decompressed application (that is what a byte patch addresses). The application is stored gzip-compressed,
so those bytes have no offset of their own in the image file; the report gives where the compressed stream starts instead.
"""

from __future__ import annotations

from pathlib import Path

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.formats.tables.model import BARE
from mstarfw.image import fald as lib
from mstarfw.image import identify as ident_mod
from mstarfw.image import leftout
from mstarfw.report import Report, Table

fald_app = typer.Typer(help="Local-dimming (FALD) configuration of an image.", no_args_is_help=True)
BANNER = "reads the decompressed application only; nothing is written and nothing is contacted"
LAYOUTS = {"A": "A (Dell/LG SDK build, blur style)", "B": "B (same offsets as A, ring style)",
           "C": "C (newer SDK, struct shifted)"}


def build_report(path: Path, src: lib.Source, cfgs: list[lib.FaldConfig]) -> Report:
    rep = Report("fald info", f"{path}: " + (f"FALD config found, layout {cfgs[0].layout}" if cfgs else "no FALD config struct found"),
                 subject=str(path))
    rep.notes.append(BANNER)
    if src.app_stream_offset is not None:
        rep.notes.append(f"application gzip stream starts at image offset {src.app_stream_offset:#x}; offsets below are in the "
                         f"decompressed application ({len(src.app)} bytes)")
    else:
        rep.notes.append("input treated as a raw decompressed application: offsets are file offsets")
    if not cfgs:
        rep.add("warn", "no-config", "no LD config struct (00 00 08 00 00 00 08 00 .. 05|07 05|07 ff) in the application", "[C]")
        rep.data = {"found": False, "source": src.kind, "app_length": len(src.app), "app_stream_offset": src.app_stream_offset, "configs": []}
        return rep
    if len(cfgs) > 1:
        rep.add("warn", "several-configs", f"{len(cfgs)} structs match the anchor; the first is reported in the table, all in --json", "[C]")
    c = cfgs[0]
    rep.add("ok", "config", f"config struct at {c.start:#x} (RAM {c.ram:#x} if loaded at file offset + {c.base:#x}), layout {LAYOUTS[c.layout]}",
            c.evidence["layout"], location=f"{c.start:#x}")
    rows = [["layout", c.layout, f"{c.start:#x}", c.evidence["layout"]],
            ["LED grid", f"{c.led[0]}x{c.led[1]} ({c.zones} zones)", "", c.evidence["grids"]],
            ["statistics grid", f"{c.stats[0]}x{c.stats[1]}", "", c.evidence["grids"]],
            ["rise (Up)", c.rise, f"{c.rise_offset:#x}", c.evidence["rise_fall"]],
            ["fall (Dn)", c.fall, f"{c.fall_offset:#x}", c.evidence["rise_fall"]],
            ["thresholds lo/hi", f"{c.thr_lo}/{c.thr_hi}", f"{c.thr_offset:#x}", c.evidence["thresholds"]],
            ["max speed", c.max_speed, f"{c.thr_offset + 2:#x}", c.evidence["thresholds"]],
            ["global strength", c.global_strength, f"{c.start + 0x2c + c.shift:#x}", c.evidence["meaning"]],
            ["boot strength", c.boot_strength, f"{c.start + 0x2d + c.shift:#x}", c.evidence["boot_strength"]],
            ["style", c.style, f"{c.start + 0x3c + c.shift:#x}", c.evidence["style"]],
            ["spatial weights", ",".join(map(str, c.weights)), f"{c.start + 0x40 + c.shift:#x}", c.evidence["style"]],
            ["min clamp", c.min_clamp, f"{c.start + 0x47 + c.shift:#x}", c.evidence["meaning"]]]
    rep.section("FALD config").tables.append(Table(["field", "value", "app offset", "evidence"], rows))
    rep.notes.append("evidence: [C] read from the image bytes, [I] inferred (A/B split, what a byte does); what a product does with the config is not shown here")
    rep.data = {"found": True, "source": src.kind, "app_length": len(src.app), "app_stream_offset": src.app_stream_offset,
                "config": c.as_dict(), "configs": [x.as_dict() for x in cfgs]}
    return rep


def info_cmd(image: Path = typer.Argument(..., help="firmware image or ZIP, or with --raw a decompressed application"),
             member: str = typer.Option(None, help="member of a ZIP"),
             raw: bool = typer.Option(False, "--raw", help="IMAGE is an already decompressed application, not a firmware image"),
             fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Find the FALD config struct in IMAGE's application and report generation, grids, rise/fall, thresholds, style, boot strength.

    Access: reads files only.
    """
    with handled(as_json or fmt == "json"):
        src = lib.application_of(ident_mod.read_firmware(image, member), raw)
        rep = build_report(image, src, lib.find_configs(src.app, src.base))
        if src.left_out is None:
            rep.add("info", "left-out", BARE, "[U]")
        else:
            rep.data["left_out"] = leftout.show(rep, src.left_out, src.base)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    fald_app.command("info")(info_cmd)
    app.add_typer(fald_app, name="fald")
