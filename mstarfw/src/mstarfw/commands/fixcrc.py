"""`mstarfw fixcrc`: recompute partition CRC-16s and the trailer CRC-32 (verify-only unless `--out` is given)."""

from __future__ import annotations

from pathlib import Path

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, QUIET, emit, fail, handled
from mstarfw.core.errors import RefusedError
from mstarfw.image import emulator_only
from mstarfw.image import fixcrc as lib
from mstarfw.image import identify as ident_mod
from mstarfw.report import Report, Table

IMAGE_OUT = typer.Option(None, "--out", help="write the fixed image to this NEW file (never overwritten); without it fixcrc only verifies")


def build_report(path: Path, fields: list[lib.Field], result: lib.FixResult | None, wrote: Path | None) -> Report:
    bad = [f for f in fields if not f.ok]
    rep = Report("fixcrc", f"{path}: {len(fields)} checksum fields, {len(bad)} stale", subject=str(path))
    if result is None:  # verify-only
        for f in bad:
            sev = "warn" if f.fixable else "fail"
            rep.add(sev, f.name, f"{f.label}: stored {f.stored:#0{2 * f.width + 2}x}, computed {f.computed:#0{2 * f.width + 2}x}"
                    + ("" if f.fixable else " (the loader checks this; fixcrc never rewrites it)"), "[C]", f"{f.offset:#x}")
        if not bad:
            rep.add("ok", "no-change", "every checksum field is consistent; nothing to change", "[C]")
        rep.data = {"mode": "verify", "stale": len(bad), "fields": [f.as_dict() for f in fields]}
    else:
        for c in result.changes:
            rep.add("info", c.field, f"{c.label}: {c.old:#0{2 * c.width + 2}x} -> {c.new:#0{2 * c.width + 2}x}", "[C]", f"{c.offset:#x}")
        if not result.changes:
            rep.add("ok", "no-change", "no checksum field needed a change; the image is byte-identical", "[C]")
        rep.data = {"mode": "fix", "changes": [c.as_dict() for c in result.changes], "written": str(wrote) if wrote else None,
                    "sum16": {"old": f"{result.sum16_old:04x}", "new": f"{result.sum16_new:04x}"}}
        rep.notes.append(f"16-bit byte sum (the Dell updater's file sum): {result.sum16_old:#06x} -> {result.sum16_new:#06x}")
        if wrote:
            rep.notes.append(f"wrote {wrote}")
    rep.section("Fields").tables.append(Table(["field", "where", "offset", "stored", "computed", "state"],
        [[f.name, f.label, f"{f.offset:#x}", f"{f.stored:0{2 * f.width}x}", f"{f.computed:0{2 * f.width}x}", f.state]
         for f in fields], caption="values as read, before any fix"))
    rep.notes.append("signatures, Secure R2 and opaque partitions are never read, recomputed or changed")
    return rep


def fixcrc_cmd(path: Path = typer.Argument(..., help="firmware image or ZIP"), out: Path = IMAGE_OUT, member: str = typer.Option(None, help="member of a ZIP"),
               fmt: str = FORMAT,
               as_json: bool = JSON, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Recompute partition CRC-16s and the trailer CRC-32. Verify-only (exit 1 if stale) unless --out; refuses if the boot-range CRC-32 is stale.

    Access: reads files; writes a fixed image only with --out; without it, it only checks.
    """
    j = as_json or fmt == "json"
    with handled(j):
        data = ident_mod.read_firmware(path, member)
        fields = lib.inspect(data)
    result = None
    wrote = None
    if out is not None:
        try:
            result = lib.fix(data)
            if out.exists():
                raise RefusedError(f"{out} exists; never overwritten")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(result.data)
            wrote = out
        except (RefusedError, OSError) as e:
            fail(e, as_json=j)
    rep = build_report(path, fields, result, wrote)
    if result is not None:
        emulator_only.mark(rep, data, result.data)
    emit(rep, fmt=fmt, as_json=as_json, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.command("fixcrc")(fixcrc_cmd)
