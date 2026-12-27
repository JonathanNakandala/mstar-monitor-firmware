"""`mstarfw bisect`: which edit of a patch first breaks the emulated boot? Offline, emulator only.

The edits of a patch file are applied in file order to the original image in memory; the emulator (`emu trace`, as in
`mstarfw impact`, `EMULATOR_CORE=rust`) runs each candidate in a scratch folder, and a run that stops early (fault, strict
register table) is broken. A prefix search names the first breaking edit in at most ceil(log2 n)+1 runs. Nothing is sent to
any device. Logic: `image/bisect.py`; the run is `image/impact.py`'s `trace`.
"""

from __future__ import annotations

import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Optional

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.commands.impact import BANNER, flash_bytes
from mstarfw.core.errors import MstarfwError
from mstarfw.image import bisect, emurun, identify, impact, patchfile, patchrun
from mstarfw.image.codescan import header_base
from mstarfw.image.emurun import EmuError
from mstarfw.image.model import FirmwareImage
from mstarfw.report import Report, Table



def make_breaks(orig: bytes, raw: bytes, patch: patchfile.PatchFile, st: emurun.Settings, ticks: int, signal: bool):
    """(breaks(k), alone(k)): run the first k edits, or edit k alone, in the emulator; broken = a run stopped early."""
    binary = emurun.locate()
    runs = impact.default_runs(ticks, signal)
    specs = runs[-1:]  # the signal run alone when asked, else the plain boot run

    def candidate(edits: tuple[patchfile.Edit, ...]) -> tuple[bool, str]:
        new = orig if not edits else patchrun.run(orig, replace(patch, edits=edits), acknowledge_signature=True).out
        with tempfile.TemporaryDirectory(prefix="mstarfw-bisect-") as tmp:
            img = Path(tmp) / "candidate.bin"
            img.write_bytes(flash_bytes(new, raw, orig))
            for spec in specs:
                try:
                    _, note = impact.trace(binary, img, spec, st)
                except EmuError as e:
                    if str(e).startswith("emu trace exited"):  # a stop without any pc: still a broken run
                        return True, str(e)
                    raise
                if note.startswith(impact.STOPPED):
                    return True, note
        return False, "ran to the end of the run"

    return (lambda k: candidate(patch.edits[:k])), (lambda k: candidate((patch.edits[k - 1],)))


def edit_row(patch: patchfile.PatchFile, k: int, base: int = impact.APP_BASE) -> dict:
    e = patch.edits[k - 1]
    return {"index": k, "target": e.target, "offset": e.offset, "length": e.length, "address": base + e.offset if e.target == "app" else None,
            "old": e.old[:16].hex(), "new": e.new[:16].hex(), "note": e.note, "evidence": e.evidence or patch.evidence}


def build_report(res: bisect.Result, patch: patchfile.PatchFile, subject: str, mode: str, base: int = impact.APP_BASE) -> Report:
    rep = Report("bisect", "", subject=subject)
    rep.notes += [BANNER, f"a candidate is broken when its emulated run stops early ({mode}); EMULATOR_CORE={impact.EMULATOR_CORE}"]
    if res.status == "baseline-broken":
        rep.title = "the unpatched image already stops early in the emulator; nothing to bisect"
        rep.add("fail", "baseline-broken", f"the original image breaks the run: {res.steps[0].note}", "[C]")
    elif res.status == "clean":
        rep.title = f"all {res.n} edit(s) applied: the emulated run does not stop early"
        rep.add("ok", "no-break", "the full patch set runs to the end of the emulated run; nothing to isolate. A boot-and-ticks run does not prove "
                "every edit is right (see `mstarfw impact` for edits no run executed)", "[I]")
    else:
        row = edit_row(patch, res.culprit, base)
        where = f"{row['target']}+{row['offset']:#x}"
        rep.title = f"first breaking edit: #{res.culprit} of {res.n} ({where}) after {res.runs} run(s)"
        scope = {True: "it breaks the run by itself", False: "it passes by itself: it breaks only together with earlier edits", None: "not checked alone (--alone)"}[res.alone]
        rep.add("fail", "breaking-edit", f"edit #{res.culprit} ({where}, {row['length']} bytes{', ' + row['note'] if row['note'] else ''}) is the first edit "
                f"whose addition turns a passing prefix (edits 1..{res.culprit - 1}) into a breaking one; {scope}", "[C]",
                f"{row['address']:#x}" if row["address"] is not None else where)
        rep.data["culprit"] = row
    rep.data.update({"emulator_core": impact.EMULATOR_CORE, "status": res.status, "edits": res.n, "runs": res.runs, "run_bound": res.bound,
                     "alone": res.alone, "steps": [{"edits": s.edits, "broken": s.broken, "purpose": s.purpose, "note": s.note} for s in res.steps]})
    rep.section("Runs").tables.append(Table(["step", "purpose", "edits applied", "result", "emulator"],
        [[i + 1, s.purpose, f"1..{s.edits}" if s.purpose != "culprit alone" else f"#{s.edits} only", "broken" if s.broken else "ok", s.note]
         for i, s in enumerate(res.steps)]))
    rep.result = f"culprit: edit #{res.culprit}" if res.culprit else res.status
    return rep


def bisect_cmd(image: Path = typer.Argument(..., help="the ORIGINAL firmware image (16 MiB flash dump for a real run)"),
               patch: Path = typer.Option(..., "--patch", help="the patch file; its edits are applied in file order, in memory, never written"),
               alone: bool = typer.Option(False, "--alone", help="one more run: the culprit edit by itself (tells an interaction from a single bad edit)"),
               signal: bool = typer.Option(False, "--signal", help="run each candidate with the DisplayPort 4K60 input signal model instead of the plain run"),
               no_baseline: bool = typer.Option(False, "--no-baseline", help="do not run the unpatched image first (assume it passes)"),
               ticks: int = typer.Option(3, "--ticks", min=1, help="virtual ticks of the application after the boot"),
               eeprom: Optional[Path] = typer.Option(None, "--eeprom", help="a 0x20000-byte I2C EEPROM image for the machine"),
               eeprom_blank: bool = typer.Option(False, "--eeprom-blank", help="an erased EEPROM"),
               timeout: float = typer.Option(emurun.DEFAULT_TIMEOUT, "--timeout", help="seconds allowed for each emu call"),
               fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Name the first edit of a patch that makes the emulated run stop early (delta debugging over the edit list). Emulator only.

    Access: reads files; runs the emulator on temporary copies. Changes no input file.
    """
    with handled(as_json or fmt == "json"):
        orig = identify.read_firmware(image)
        pf = patchfile.load(patch)
        if not pf.edits:
            raise MstarfwError("the patch file has no edits")
        st = emurun.Settings(ticks=ticks, eeprom=eeprom, eeprom_blank=eeprom_blank, timeout=timeout)
        breaks, one = make_breaks(orig, identify.load(image), pf, st, ticks, signal)
        res = bisect.search(len(pf.edits), breaks, baseline=not no_baseline, alone=one if alone else None)
        rep = build_report(res, pf, f"{image} + {patch}", "dp4k60 signal run" if signal else f"boot + {ticks} ticks",
                           header_base(FirmwareImage.parse(orig)))
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.command("bisect")(bisect_cmd)
