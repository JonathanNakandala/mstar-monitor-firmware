"""`mstarfw check` and `mstarfw flash-plan`: read-only commands; they write nothing."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.report import Report, Table
from mstarfw.image import flashplan, identify as ident_mod, lint, rules, sigfamily
from mstarfw.core.errors import MstarfwError


def _legacy_text(path: Path, data: bytes, rep: lint.Report) -> str:
    lines = [f"{path}: {rep.size} bytes, sha256 {rep.sha256}"]
    for f in rep.findings:
        lines.append(f"  [{f.level.upper():<4}] {f.code}: {f.message} {f.tag}".rstrip())
    if rep.diff and rep.diff["ranges"]:
        shown = rep.diff["ranges"][:40]
        lines.append("  differing ranges: " + ", ".join(f"{s:#x}-{e - 1:#x}" for s, e in shown)
                     + (f" ... (+{len(rep.diff['ranges']) - 40} more; use --json)" if len(rep.diff["ranges"]) > 40 else ""))
    s16 = f"{lint.sum16(data):04X}"
    if s16 in path.name.upper():
        lines.append(f"  [INFO] name-sum16: the file name carries {s16}, the 16-bit byte sum of the whole file: the vendor names the package by its sum [C for KTC]")
    lines.append(["result: ok", "result: warnings", "result: FAILURES"][rep.exit_code])
    return "\n".join(lines)


def build_report(path: Path, data: bytes, rep: lint.Report, ran: list[rules.Rule] | None = None) -> Report:
    """The `check` result as a Report (the reference conversion: lint.Report -> report.Report)."""
    sig = sigfamily.detect(data, rep.layout.trailer_at)
    if sig is not None:  # INFO so the exit code ladder is unchanged; the text carries the WARNING
        rep.findings.append(lint.Finding(lint.INFO, "signature-family", sig.message(), "[C] shape, [I] updater/boot use"))
    doc = rep.as_dict()
    doc["signature"] = sig.as_dict() if sig else None
    for f, d in zip(rep.findings, doc["findings"]):
        d["rule"] = rules.rule_of(f.code)
    doc["rules"] = [r.id for r in ran] if ran is not None else rules.DEFAULT_IDS
    out = Report("check", f"{path}: {rep.size} bytes, sha256 {rep.sha256}", subject=str(path), exit_policy="ladder",
                 result=["result: ok", "result: warnings", "result: FAILURES"][rep.exit_code],
                 data=doc, legacy_text=_legacy_text(path, data, rep))
    for f in rep.findings:
        out.add(f.level, f.code, f.message, f.tag)
    if rep.diff and rep.diff["ranges"]:
        sec = out.section("Differing ranges", f"{rep.diff['changed_bytes']} bytes in {rep.diff['runs']} runs")
        sec.tables.append(Table(["start", "end"], [[f"{s:#x}", f"{e:#x}"] for s, e in rep.diff["ranges"][:200]],
                                caption="first 200 runs" if len(rep.diff["ranges"]) > 200 else ""))
    return out


def _rules_report(selected: list[rules.Rule]) -> Report:
    rep = Report("check --list-rules", "mstarfw check rules", result="")
    rep.section("Rules", "default rules always run; extra rules need --select; index rules run when --index is passed").tables.append(
        Table(["id", "severity", "evidence", "group", "rationale"], [[r.id, r.severity, r.evidence, r.as_dict()["group"], r.rationale] for r in selected]))
    rep.data = {"rules": [r.as_dict() for r in selected], "groups": rules.groups()}
    return rep


def check_cmd(path: Path = typer.Argument(None, help="the firmware image (or ZIP)"),
              against: Path = typer.Option(None, "--against", help="the original image to compare with"),
              select: str = typer.Option(None, "--select", help="only these rule ids or groups (all, default, extra, index), comma separated"),
              ignore: str = typer.Option(None, "--ignore", help="skip these rule ids or groups, comma separated"),
              list_rules: bool = typer.Option(False, "--list-rules", help="print the rule registry and exit 0"),
              index: Path = typer.Option(None, "--index", help="a function index TSV (address, size, name): adds the index-* rules"),
              index_code_end: str = typer.Option(None, "--index-code-end", help="label where code ends (default: end of the inflated application)"),
              index_accepted: Path = typer.Option(None, "--index-accepted", help="TSV with label (and action) column: overlaps accepted by design"),
              as_json: bool = JSON, member: str = typer.Option(None, help="member of a ZIP"), fmt: str = FORMAT,
              out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Safety lint: CRCs, sizes, inflation, signature flag. Exit 0 ok, 1 warnings, 2 failures, 3 unreadable input. Modifies nothing.

    Access: reads files only.
    """
    j = as_json or fmt == "json"
    if list_rules:
        emit(_rules_report(list(rules.REGISTRY.values())), fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)
    if path is None:
        raise typer.BadParameter("Missing argument 'PATH'.")
    with handled(j):
        data = ident_mod.read_firmware(path, member)
        orig = ident_mod.read_firmware(against) if against else None
        accepted = rules.index.read_accepted(index_accepted) if index_accepted else frozenset()
        rep, ran = rules.run(data, orig, select=select, ignore=ignore, index=str(index) if index else None,
                             index_code_end=int(index_code_end, 0) if index_code_end else None, index_accepted=accepted)
    emit(build_report(path, data, rep, ran), fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def flashplan_cmd(original: Path = typer.Argument(..., help="the image the chip holds now"), modified: Path = typer.Argument(..., help="the image to be written"),
                  as_json: bool = typer.Option(False, "--json", help="same as --format json"),
                  fmt: str = typer.Option("text", "--format", help="text, json or md")) -> None:
    """Which 4 KB sectors differ, what they touch, route (USB or programmer) and time. Prints a plan only.

    Access: reads files only.
    """
    try:
        a = ident_mod.read_firmware(original)
        b = ident_mod.read_firmware(modified)
    except (MstarfwError, OSError) as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2)
    none = flashplan.no_plan(a)
    if none is not None:
        typer.echo(json.dumps(none, indent=2) if as_json or fmt == "json" else none["message"])
        return
    p = flashplan.plan(a, b)
    typer.echo(json.dumps(p, indent=2) if as_json or fmt == "json" else flashplan.render_md(p) if fmt == "md" else flashplan.render(p))


def register(app: typer.Typer) -> None:
    app.command("check")(check_cmd)
    app.command("flash-plan")(flashplan_cmd)
