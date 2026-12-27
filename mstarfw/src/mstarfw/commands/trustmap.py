"""`mstarfw trust-map`: every checked range of an image, its checker, and which edits invalidate which check (read only)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.core.io import sha256
from mstarfw.image import identify as ident_mod
from mstarfw.image import trustmap as lib
from mstarfw.report import Report, Table


def _rng(r: lib.Range) -> str:
    return f"{r[0]:#x}-{r[1]:#x}"


def _ranges(c: lib.Check) -> str:
    return ", ".join(_rng(r) for r in c.ranges) or "-"


def _hex(v: Optional[int], c: lib.Check) -> str:
    return "-" if v is None else f"{v:0{2 * c.width}x}"


def parse_edit(text: str) -> tuple[int, int]:
    """`OFFSET` or `OFFSET:LENGTH` (decimal or 0x hex); length defaults to 1."""
    try:
        a, _, b = text.partition(":")
        return int(a, 0), int(b, 0) if b else 1
    except ValueError:
        raise typer.BadParameter(f"--edit expects OFFSET or OFFSET:LENGTH, got {text!r}") from None


def build_report(data: bytes, subject: str, edits: tuple[tuple[int, int], ...] = ()) -> Report:
    tm = lib.build(data)
    stored = [c for c in tm.checks if c.stored is not None]
    bad = [c for c in stored if c.state not in ("ok", "not-used")]
    used = [c for c in stored if c.state != "not-used"]
    rep = Report("trust-map", f"{len(tm.checks)} checks, {len(used)} stored values recomputed, {len(bad)} stale; family {tm.family}", subject=subject)
    for c in bad:
        rep.add("fail" if c.checker in lib.DEVICE_CHECKERS else "warn", "stale", f"{c.id}: stored {_hex(c.stored, c)}, computed {_hex(c.computed, c)}", c.tag,
                f"{c.stored_at:#x}")
    if not bad:
        rep.add("ok", "recomputed", f"all {len(used)} stored checksum values match their recomputation", "[C]")
    rep.section("Checks").tables.append(Table(
        ["check", "range", "algorithm", "stored at", "stored", "computed", "state", "checker", "enforced"],
        [[c.id, _ranges(c), c.algorithm, "-" if c.stored_at is None else f"{c.stored_at:#x}", _hex(c.stored, c), _hex(c.computed, c), c.state, c.checker, c.enforced]
         for c in tm.checks]))
    rep.section("Failure and evidence").tables.append(Table(
        ["check", "what it is", "on failure", "tag", "source"], [[c.id, c.title, c.on_failure, c.tag, c.source] for c in tm.checks]))
    rows = []
    for name, (lo, hi) in tm.zones:
        hit = lib.affected(tm, lo, hi - lo)
        reads = [c.id for c in hit if c.checker != "nobody"]
        stale = [c.id for c in hit if c.checker == "nobody" and c.stored_at is not None]
        rows.append([name, _rng((lo, hi)), ", ".join(reads) or "-", ", ".join(stale) or "-"])
    rep.section("What an edit invalidates").tables.append(Table(
        ["zone", "range", "checks that read it", "stored values left stale (nothing reads them)"], rows,
        caption="an edit anywhere in the zone; also edits of a stored value itself invalidate its own check"))
    if edits:
        erows = []
        for off, ln in edits:
            hit = lib.affected(tm, off, ln)
            erows.append([f"{off:#x}+{ln}", ", ".join(c.id for c in hit if c.checker != "nobody") or "-",
                          ", ".join(c.id for c in hit if c.checker == "nobody" and c.stored_at is not None) or "-"])
        rep.section("Your edits").tables.append(Table(["edit", "checks that read it", "stored values left stale"], erows))
    dev, both = tm.coverage(("device",)), tm.coverage(("device", "host"))
    cov = [["device code", sum(hi - lo for lo, hi in dev), ", ".join(_rng(g) for g in dev) or "none"],
           ["device code or vendor updater", sum(hi - lo for lo, hi in both), ", ".join(_rng(g) for g in both) or "none"]]
    rep.section("Bytes no check reads").tables.append(Table(["enforced by", "bytes", "gaps"], cov, caption=f"image size {tm.size:#x}"))
    rep.notes += [tm.label, tm.note, "signatures are shown as offset, length and a hash prefix only; opaque partitions (0109, 0817, 0827) as offset and length only; no key bytes are read or printed"]
    rep.data = {"sha256": sha256(data), "size": len(data), "edits": [[o, n] for o, n in edits], **tm.as_dict()}
    return rep


def trustmap_cmd(path: Path = typer.Argument(..., help="a firmware image (or a ZIP with --member)"), member: Optional[str] = typer.Option(None, help="member of a ZIP"),
                 edit: Optional[list[str]] = typer.Option(None, "--edit", help="OFFSET[:LENGTH] you plan to change; repeatable; lists the checks it invalidates"),
                 fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Every checked range of the image (boot CRC-32, partition CRC-16s, trailer CRC-32, signature tail), who checks it (stage 2, application, updater, nobody) and which edits invalidate which check. Read only.

    Access: reads files only.
    """
    with handled(as_json or fmt == "json"):
        edits = tuple(parse_edit(e) for e in edit or ())
        rep = build_report(ident_mod.read_firmware(path, member), str(path), edits)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.command("trust-map")(trustmap_cmd)
