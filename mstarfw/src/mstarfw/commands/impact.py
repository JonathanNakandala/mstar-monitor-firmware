"""`mstarfw impact`: were the bytes a patch changes ever executed in the Rust emulator? Offline, emulator only.

The patched image (a patch file applied in memory, or a second image) is run through `emu trace --executed` (boot to the main
loop, then ticks, with and without the DisplayPort 4K60 signal model; `EMULATOR_CORE=rust`), and every changed byte range is
overlapped with the executed instructions. Ranges nothing executed are flagged `untested path`. Nothing is sent to any device.
Logic: `image/impact.py`.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Optional

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.core.errors import MstarfwError
from mstarfw.image import access, emurun, identify, impact, leftout, patchfile, patchrun, search
from mstarfw.image.aliases import ALIAS_FILE_HELP, ALIAS_OPTION_HELP, Aliases
from mstarfw.image.model import FirmwareImage
from mstarfw.report import Report, Table

BANNER = "emulator only: the image is run in a model, nothing is sent to any device; the `emu` binary is never built by this tool"
SCOPE = ("runs made: boot to the main loop plus ticks (with and without the DisplayPort 4K60 signal model). Menu, DDC and PM runs do not "
         "write an executed set in `emu`, so code only they reach shows as untested; add their `emu trace --executed` files with --executed-from [U]")
TICKS = typer.Option(3, "--ticks", min=1, help="virtual ticks of the application after the boot")
NO_SIGNAL = typer.Option(False, "--no-signal", help="skip the run with the DisplayPort 4K60 input signal model")
FROM = typer.Option(None, "--executed-from", help="an `emu trace --executed` file to use in addition (repeatable)")
RUN_ON = typer.Option("patched", "--run-on", help="patched (default) or original: which image the emulator runs. A patch that breaks a path stops the run "
                      "(only the stop pc is known); run the original to see what executed the original bytes")
SKIP = typer.Option(False, "--no-run", help="do not start the emulator: use only --executed-from files")


def _where(v: impact.Verdict) -> str:
    c = v.change
    return f"{c.address:#x}" if c.address is not None else "-"


def build_report(chs: list[impact.Change], runs: dict[str, list[tuple[int, int]]], notes: dict[str, str], subject: str, index=None, aliases: Aliases | None = None) -> Report:
    vs = impact.judge(chs, runs, index)
    counts = {s: sum(v.status == s for v in vs) for s in ("executed", "untested", "data", "unmapped")}
    rep = Report("impact", f"{len(vs)} changed range(s): {counts['executed']} executed, {counts['untested']} untested path, "
                           f"{counts['data']} data, {counts['unmapped']} not mapped", subject=subject)
    rep.notes += [BANNER, SCOPE, f"EMULATOR_CORE={impact.EMULATOR_CORE}"]
    if not vs:
        rep.add("info", "no-change", "the two images have no changed bytes outside opaque partitions", "[C]")
    for name, note in notes.items():
        if note.startswith(impact.STOPPED):
            rep.add("warn", "run-stopped", f"{name}: {note}; code after that point was not reached [I]", "[I]")
    if counts["unmapped"]:
        n = sum(v.change.length for v in vs if v.status == "unmapped")
        rep.add("info", "boot-area", f"{counts['unmapped']} range(s), {n} bytes in the boot area head (descriptor, partition table, checksums: "
                "the writer's fix-ups after an edit); no run-time mapping, not judged", "[U]")
    for v in vs:
        c, loc = v.change, f"{v.change.target}+{v.change.offset:#x}"
        if v.status == "untested":
            rep.add("warn", "untested-path", f"{loc} ({c.length} bytes{', ' + v.function if v.function else ''}): no emulated run executed it; "
                    "it may be an unreached path or data read by code", "[U]", _where(v))
        elif v.status == "executed":
            rep.add("ok", "executed", f"{loc} ({c.length} bytes): {v.hits} instruction(s) executed in {', '.join(v.runs)}", "[C]", _where(v))
    cols = ["target", "kind", "offset", "length", "run-time", "function", "status", "instructions", "bytes executed", "runs"]
    body = [[v.change.target, v.change.kind, f"{v.change.offset:#x}", v.change.length, _where(v), v.function or "-",
             "untested path" if v.status == "untested" else v.status, v.hits, v.covered, "; ".join(v.runs) or "-"] for v in vs]
    if aliases is not None:  # our function name stays primary; the alias is one extra column
        cols.insert(6, "alias")
        body = [b[:6] + [aliases.text(v.function) or "-"] + b[6:] for b, v in zip(body, vs)]
    rep.section("Changed ranges").tables.append(Table(cols, body))
    rep.section("Runs").tables.append(Table(["run", "executed instructions", "emulator"], [[n, len(i), notes.get(n, "")] for n, i in runs.items()]))
    rep.data = {"emulator_core": impact.EMULATOR_CORE, "counts": counts, "changes": [v.as_dict() for v in vs],
                "runs": [{"name": n, "instructions": len(i)} for n, i in runs.items()]}
    if aliases is not None:
        for d, v in zip(rep.data["changes"], vs):
            d["alias"], d["alias_pointer"] = aliases.text(v.function), aliases.pointer(v.function)
    rep.result = f"{counts['untested']} untested"
    return rep


def _patched(orig: bytes, patch: Optional[Path], patched: Optional[Path]) -> bytes:
    if (patch is None) == (patched is None):
        raise MstarfwError("give exactly one of --patch FILE (applied in memory) or --patched IMAGE")
    if patch is not None:
        return patchrun.run(orig, patchfile.load(patch), acknowledge_signature=True).out
    return identify.read_firmware(patched)


def flash_bytes(patched: bytes, raw: bytes, orig: bytes) -> bytes:
    """The patched firmware as a 16 MiB flash image: the original file's bytes past the firmware stay, else 0xFF fill (as an erased flash)."""
    tail = raw[len(patched):emurun.FLASH_SIZE] if raw[:len(orig)] == orig and len(patched) == len(orig) else b""
    out = patched + tail
    return out + b"\xff" * (emurun.FLASH_SIZE - len(out)) if len(out) < emurun.FLASH_SIZE else out


def collect(patched: bytes, raw: bytes, orig: bytes, st: emurun.Settings, ticks: int, signal: bool, run: bool, files: list[Path]) -> tuple[dict, dict]:
    runs: dict[str, list[tuple[int, int]]] = {}
    notes: dict[str, str] = {}
    if run:
        binary = emurun.locate()
        with tempfile.TemporaryDirectory(prefix="mstarfw-impact-img-") as tmp:
            img = Path(tmp) / "patched.bin"
            img.write_bytes(flash_bytes(patched, raw, orig))
            for spec in impact.default_runs(ticks, signal):
                runs[spec.name], notes[spec.name] = impact.trace(binary, img, spec, st)
    for f in files:
        try:
            runs[f"file {f.name}"] = impact.parse_executed(json.loads(f.read_text()))
        except ValueError as e:
            raise MstarfwError(f"{f}: not JSON ({e})") from None
        notes[f"file {f.name}"] = "executed set from a file"
    return runs, notes


def impact_cmd(image: Path = typer.Argument(..., help="the ORIGINAL firmware image (16 MiB flash dump for a real run)"),
               patch: Optional[Path] = typer.Option(None, "--patch", help="a patch file; applied in memory, never written"),
               patched: Optional[Path] = typer.Option(None, "--patched", help="the patched image instead of a patch file"),
               run_on: str = RUN_ON, ticks: int = TICKS, no_signal: bool = NO_SIGNAL, executed_from: Optional[list[Path]] = FROM, no_run: bool = SKIP,
               index: Optional[Path] = typer.Option(None, "--index", help="function index (TSV with columns label, size and name) to name the functions"),
               eeprom: Optional[Path] = typer.Option(None, "--eeprom", help="a 0x20000-byte I2C EEPROM image for the machine"),
               eeprom_blank: bool = typer.Option(False, "--eeprom-blank", help="an erased EEPROM"),
               timeout: float = typer.Option(emurun.DEFAULT_TIMEOUT, "--timeout", help="seconds allowed for each emu call"),
               alias: bool = typer.Option(False, "--alias", help=ALIAS_OPTION_HELP),
               alias_file: Optional[Path] = typer.Option(None, "--alias-file", help=ALIAS_FILE_HELP),
               fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Report which changed byte ranges of a patched image the emulator executed; flags the rest as untested paths. Emulator only.

    Access: reads files; runs the emulator on temporary copies. Changes no input file.
    """
    with handled(as_json or fmt == "json"):
        orig = identify.read_firmware(image)
        new = _patched(orig, patch, patched)
        if run_on not in ("patched", "original"):
            raise MstarfwError("--run-on takes patched or original")
        if no_run and not executed_from:
            raise MstarfwError("--no-run needs at least one --executed-from file")
        st = emurun.Settings(ticks=ticks, eeprom=eeprom, eeprom_blank=eeprom_blank, timeout=timeout)
        before = FirmwareImage.parse(orig)
        chs = impact.changes(before, FirmwareImage.parse(new))
        runs, notes = collect(new if run_on == "patched" else orig, identify.load(image), orig, st, ticks, not no_signal, not no_run, list(executed_from or []))
        rep = build_report(chs, runs, notes, f"{image} + {patch or patched}", search.load_index(index) if index else None,
                          Aliases.load(alias_file) if alias or alias_file else None)
        rep.data["left_out"] = leftout.show(rep, leftout.closed_parts(before.closed(access.closed_ids(orig))))
        rep.notes.append("A change inside a left-out partition is not looked at and not reported: `mstarfw preflight` checks that those partitions are untouched.")
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.command("impact")(impact_cmd)
