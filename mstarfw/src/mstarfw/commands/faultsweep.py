"""`mstarfw fault-sweep`: for every sector a write of PATH over --reference would touch, what the chip is left
holding if power dies mid-sector, and what the Rust emulator's boot judge (`emu boot`) does with it. Offline:
every image is built in memory and booted in the emulator; nothing is written and nothing is contacted. Needs the
`emu` binary (EMU_BIN, else the newest `emulator-rs/target*/release/emu`; never built here). Logic: `image/faultsweep.py`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.image import faultsweep as lib
from mstarfw.image import identify as ident_mod
from mstarfw.report import Report, Table

BANNER = "builds torn-write images in memory and asks the Rust emulator's boot judge (`emu boot`) what each would do; nothing is written and nothing is contacted"
COVERAGE_NOTE = ("covers a torn write (power lost mid-sector) of every sector a write would touch, plus the two clean endpoints; "
                  "the module-load, stock-flash-read and no-signal-sleep cases of the Rust fixture (21 of its 31) are not covered here, "
                  "only the boot/torn-write cases (its other 10, generalised from the fixed loader sector to any candidate image's sectors)")

REFERENCE = typer.Option(..., "--reference", help="the base image the chip holds; the sector diff against this is what gets swept")
FAMILY = typer.Option(None, "--family", help="mstarfw.image.flashplan family id: write order follows its USB write plan (sectors that plan refuses are excluded, since tearing "
                      "a sector the USB route never writes is not a scenario that route can produce); without it, sectors are swept in ascending address order")
SECTORS = typer.Option(None, "--sectors", help="comma list of sector addresses (hex or decimal) to restrict the sweep to; default: every sector the write would touch, up to --max-sectors")
CUT = typer.Option(None, "--cut", help=f"repeatable: a cut offset within a sector (hex or decimal); default {', '.join(hex(c) for c in lib.CUT_POINTS)}")
ZERO_CUT = typer.Option(hex(lib.DEFAULT_ZERO_FILL_CUT), "--zero-fill-cut", help="one extra case per sector with this cut filled with zero bytes instead of erased 0xff; '' to skip it")
MAX_SECTORS = typer.Option(lib.DEFAULT_MAX_SECTORS, "--max-sectors", min=1, help="cap how many sectors (first in write order) are swept; combine with --sectors to pick specific ones instead")
TIMEOUT = typer.Option(lib.DEFAULT_TIMEOUT, "--timeout", help="seconds allowed for each boot-judge call")
EMU_BINARY = typer.Option(None, "--emu-binary", help="override the emu binary (else EMU_BIN or the newest release build, as `mstarfw emu` uses)")


def _ints(text: Optional[str]) -> Optional[list[int]]:
    return None if not text else [int(x.strip(), 0) for x in text.split(",") if x.strip()]


def build_report(path: Path, reference: Path, res: lib.SweepResult) -> Report:
    risky = res.at_risk
    rep = Report("fault-sweep", f"{path}: {res.swept_sectors} sector(s) swept against {reference}"
                 + (f"; {len(risky)} case(s) do not reach the application entry" if risky else "; every case reaches the application entry"),
                 subject=str(path), result=f"result: {'AT RISK' if risky else 'safe: every torn-write case reaches the application entry'}")
    if res.truncated:
        rep.add("info", "truncated", f"only the first {res.swept_sectors} of {res.changed_sectors} sector(s) this write would touch were swept (--max-sectors); "
                "use --sectors to pick the rest", "[C]")
    for r in res.results:
        c, o = r.case, r.outcome
        if c.sector is None:
            rep.add("ok" if o.result == lib.APP else "warn", "endpoint", f"{c.label}: {o.result}" + (f" ({o.detail})" if o.detail else ""), "[C]")
        elif o.result != lib.APP:
            rep.add("warn", "torn-write-stuck", f"{c.label}: {o.result}" + (f" ({o.detail})" if o.detail else "") + f", {o.instructions} instructions", "[C]",
                    location=f"{c.sector:#x}")
    rep.section("Cases").tables.append(Table(
        ["label", "sector", "position", "cut", "fill", "result", "detail", "instructions"],
        [[r.case.label, "" if r.case.sector is None else f"{r.case.sector:#x}",
          "" if r.case.position is None else f"{r.case.position}/{r.case.of}",
          "" if r.case.cut is None else f"{r.case.cut:#x}", r.case.fill or "",
          r.outcome.result, r.outcome.detail, r.outcome.instructions] for r in res.results]))
    rep.notes += [BANNER, COVERAGE_NOTE]
    rep.data = res.as_dict()
    return rep


def faultsweep_cmd(path: Path = typer.Argument(..., help="the image to be written (or a ZIP)"), reference: Path = REFERENCE,
                   member: str = typer.Option(None, help="member of a ZIP"),
                   family: str = FAMILY, sectors: str = SECTORS, cut: Optional[list[str]] = CUT, zero_fill_cut: str = ZERO_CUT,
                   max_sectors: int = MAX_SECTORS, timeout: float = TIMEOUT, emu_binary: Path = EMU_BINARY,
                   fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """For every sector a write of PATH would touch over --reference, sweep torn-write cut points through the Rust emulator's boot judge.

    Access: reads files; runs the emulator on temporary copies. Changes no input file.
    """
    with handled(as_json or fmt == "json"):
        candidate = ident_mod.read_firmware(path, member)
        base = ident_mod.read_firmware(reference)
        cuts = _ints(",".join(cut)) if cut else lib.CUT_POINTS
        zfc = None if zero_fill_cut in (None, "") else int(zero_fill_cut, 0)
        judge = lib.default_boot_judge(emu_binary, timeout)
        res = lib.sweep(base, candidate, judge, family=family, sectors=_ints(sectors), cuts=cuts, zero_fill_cut=zfc, max_sectors=max_sectors)
    emit(build_report(path, reference, res), fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color, exit_code=1 if res.at_risk else 0)


def register(app: typer.Typer) -> None:
    app.command("fault-sweep")(faultsweep_cmd)
