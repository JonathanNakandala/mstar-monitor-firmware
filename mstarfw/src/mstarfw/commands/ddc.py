"""`mstarfw ddc list|compare|lint`: READ-ONLY reference of DDC/CI vendor sub-commands per firmware family.

Offline reference only: no transport, no device access, nothing is ever sent anywhere. The data ships as JSON under
mstarfw/data/ddc/.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.image import ddcref
from mstarfw.core.errors import MstarfwError
from mstarfw.report import Report, Table

ddc_app = typer.Typer(help="READ-ONLY reference of DDC/CI vendor sub-commands per firmware family, with a safety class. "
                           "No transport: nothing is sent to any device.", no_args_is_help=True)
SAFETY_WORD = {"read-only": "read-only", "writes-state": "writes state", "dangerous": "DANGEROUS", "unclassified": "unclassified"}
BANNER = "reference only: this tool never talks to a monitor; safety classes are documentation, not advice to send anything"


def _short(text: str, n: int = 110) -> str:
    return text if len(text) <= n else text[: n - 3] + "..."


def build_list(family: str, basis: str, subject: str, tier: str | None = None, safety: str | None = None) -> Report:
    fams = ddcref.families()["families"]
    rs = [r for r in ddcref.rows(family) if (tier is None or r["tier"] == tier) and (safety is None or r["safety"] == safety)]
    rep = Report("ddc list", f"{fams[family]['name']}: {len(rs)} sub-command(s)", subject=subject)
    rep.notes += [BANNER, f"family {family} from {basis} [I]; source {ddcref.source()}",
                  "F0/F1: " + ddcref.gate_note(family)]
    by_tier: dict[str, list[dict]] = {}
    for r in rs:
        by_tier.setdefault(r["tier"], []).append(r)
    for t in sorted(by_tier, key=lambda x: ddcref.TIER_ORDER[x]):
        sec = rep.section({"dispatch": "Dispatch table (<= 0xb5)"}.get(t, t.replace("tier", "Tier ")))
        cols = ["sub", "safety", "handler", "tag", "what"] + (["opcode gate"] if t == "dispatch" else [])
        sec.tables.append(Table(cols, [[r["sub"], SAFETY_WORD[r["safety"]], r["handler"], r["tag"], _short(r["what"])] + ([r["opcode_gate"]] if t == "dispatch" else [])
                                       for r in by_tier[t]]))
    counts = {s: sum(r["safety"] == s for r in rs) for s in ddcref.SAFETY}
    rep.result = "safety: " + ", ".join(f"{n} {SAFETY_WORD[s]}" for s, n in counts.items() if n)
    rep.data = {"family": family, "basis": basis, "source": ddcref.source(), "counts": counts, "rows": rs,
                "dispatch": fams[family]["dispatch"], "f0_f1": ddcref.gate_note(family)}
    return rep


def build_compare(a: str, b: str) -> Report:
    cmp = ddcref.compare(a, b)
    fams = ddcref.families()["families"]
    na, nb = fams[a]["name"], fams[b]["name"]
    diff = [e for e in cmp["shared"] if "DIFFERENT" in e["relation"]]
    rep = Report("ddc compare", f"{na} vs {nb}: {len(cmp['shared'])} shared tier-1 number(s)", subject=f"{a}, {b}")
    rep.notes += [BANNER, f"source {ddcref.source()}"]
    if "dell" in (a, b):
        rep.add("info", "overlap-meanings-differ", f"{len(cmp['shared'])} numbers appear in both ({' '.join(e['sub'] for e in cmp['shared'])}); "
                f"{len(diff)} of them differ in meaning (number overlap only)", "[C]")
        rep.add("info", "same-number-different-write", "the same number can be a read on one family and a LUT/register write on the other; "
                "never assume a sub-command number carries across firmware families", "[C]")
    sec = rep.section("Shared sub-command numbers (tier 1; for the Dell its dispatch table)")
    sec.tables.append(Table(["sub", f"{a} safety", f"{a} what", f"{b} safety", f"{b} what", "relation"],
                            [[e["sub"], SAFETY_WORD[e[a]["safety"]], _short(e[a]["what"], 60), SAFETY_WORD[e[b]["safety"]], _short(e[b]["what"], 60),
                              _short(e["relation"], 70)] for e in cmp["shared"]]))
    only = rep.section("Numbers in only one family")
    only.text = f"only {a} ({len(cmp['only_a'])}): {' '.join(cmp['only_a']) or '-'}\nonly {b} ({len(cmp['only_b'])}): {' '.join(cmp['only_b']) or '-'}"
    if cmp["other_tier_shared"]:
        rep.section("Also shared outside tier 1 [I, derived from the same tables]", " ".join(cmp["other_tier_shared"]))
    gate = rep.section("F0 / F1")
    gate.text = f"{a}: {cmp['gate_a']}" + ("" if cmp["gate_a"] == cmp["gate_b"] else f"\n{b}: {cmp['gate_b']}") + "\n" + ddcref.families()["f0_f1"]["note"] + " [C]"
    rep.data = cmp
    return rep


def _resolve(arg: str, member: Optional[str], family: Optional[str]) -> tuple[str, str]:
    return (ddcref.parse_family(family), "--family") if family else ddcref.resolve(arg, member)


@ddc_app.command("list")
def list_cmd(image: str = typer.Argument(..., help="a firmware image (or ZIP), or a family: ktc, gp27u, dough, lg, dell"),
             family: Optional[str] = typer.Option(None, "--family", help="override the family detected from the image"),
             member: Optional[str] = typer.Option(None, help="member of a ZIP"),
             tier: Optional[str] = typer.Option(None, "--tier", help="only tier1, tier2, tier3 or dispatch (Dell)"),
             safety: Optional[str] = typer.Option(None, "--safety", help="only read-only, writes-state, dangerous or unclassified"),
             fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """List the DDC/CI sub-commands of the image's firmware family: safety class, handler address, evidence tag. Reference only.

    Access: reads files only. Sends nothing to a monitor.
    """
    if safety is not None and safety not in ddcref.SAFETY:
        raise typer.BadParameter(f"--safety takes {', '.join(ddcref.SAFETY)}", param_hint="--safety")
    with handled(as_json or fmt == "json"):
        fam, basis = _resolve(image, member, family)
        rep = build_list(fam, basis, image, tier, safety)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


@ddc_app.command("compare")
def compare_cmd(a: str = typer.Argument(..., help="image or family"), b: str = typer.Argument(..., help="image or family"),
                fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Compare the sub-command numbers of two firmware families: the overlap and what each number means in each. Reference only.

    Access: reads files only. Sends nothing to a monitor.
    """
    with handled(as_json or fmt == "json"):
        fa, _ = ddcref.resolve(a)
        fb, _ = ddcref.resolve(b)
        rep = build_compare(fa, fb)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


LINT_BANNER = ("static lint of command text against the known tables: nothing is sent, no device is opened. A vendor-tool 'get' can be a write "
               "(on the Dell F0 writes and F1 reads; on the MStar families the vendor sub-commands are reached with CC and F0 and F1 return 0)")
LINT_ENABLED = True


def _cmd_label(c: ddcref.Cmd) -> str:
    return c.text if len(c.text) <= 40 else c.text[:37] + "..."


def build_lint(cmds: list[ddcref.Cmd], fams: list[str], subject: str) -> Report:
    rep = Report("ddc lint", f"{len(cmds)} command line(s) checked against {len(fams)} family(ies)", subject=subject)
    rep.notes += [LINT_BANNER, "severity: ok read-only, info no effect or inferred read, warn writes or unverified, fail dangerous; " + ddcref.risk()["rule"]]
    table, lines = [], []
    for c in cmds:
        if c.error:
            rep.add("warn", "ddc-unparsed", c.error, "[U]", f"line {c.line}: {_cmd_label(c)}")
            table.append([c.line, _cmd_label(c), *["unparsed"] * len(fams)])
            lines.append({"line": c.line, "text": c.text, "error": c.error, "verdicts": {}})
            continue
        if c.caps:
            cv = ddcref.caps_findings(c.caps)
            table.append([c.line, _cmd_label(c), *["caps-fused" if cv else "caps-ok"] * len(fams)])
            for v in cv:
                rep.add(v.severity, v.code, v.text, v.tag, f"line {c.line}")
            lines.append({"line": c.line, "text": c.text, "caps": True, "error": "",
                          "verdicts": {"caps": [{"severity": v.severity, "code": v.code, "text": v.text, "tag": v.tag} for v in cv]}})
            continue
        vs = {f: ddcref.evaluate(c, f) for f in fams}
        table.append([c.line, _cmd_label(c), *[vs[f].cls for f in fams]])
        groups: dict[tuple, list[str]] = {}
        for f, v in vs.items():
            groups.setdefault((v.severity, v.code, v.text, v.tag), []).append(f)
        for (sev, code, text, tag), fl in groups.items():
            rep.add(sev, code, text, tag, f"line {c.line} [{', '.join(fl)}]")
        lines.append({"line": c.line, "text": c.text, "opcode": c.opcode, "sub": c.sub, "error": "",
                      "verdicts": {f: {"severity": v.severity, "code": v.code, "class": v.cls, "text": v.text, "tag": v.tag, "handler": v.handler} for f, v in vs.items()}})
    sg: dict[tuple, list[str]] = {}
    for f in fams:
        for v in ddcref.script_findings(cmds, f):
            sg.setdefault((v.severity, v.code, v.text, v.tag), []).append(f)
    for (sev, code, text, tag), fl in sg.items():
        rep.add(sev, code, text, tag, f"script [{', '.join(fl)}]")
    rep.section("Per-family verdicts").tables.append(Table(["line", "command", *fams], table))
    counts = {s: sum(x.severity == s for x in rep.findings) for s in ("ok", "info", "warn", "fail")}
    rep.result = "worst: " + rep.worst + " (" + ", ".join(f"{n} {s}" for s, n in counts.items() if n) + ")"
    rep.data = {"families": fams, "counts": counts, "worst": rep.worst, "lines": lines, "ladder": ddcref.risk()["ladder"], "source": ddcref.source()}
    return rep


def lint_cmd(script: Optional[Path] = typer.Argument(None, help="a text file of command lines (`F0 79`, `51 82 F1 79`, `sub F7`, a capability string `(prot(monitor)...cmds(...)`; # comments), or - for stdin"),
             cmd: list[str] = typer.Option([], "--cmd", help="one command line (repeatable), instead of or after a script"),
             family: list[str] = typer.Option([], "--family", help="limit to a family (repeatable): ktc, gp27u, dough, lg, dell; default all five. Also hp and lg27gl850 (policy rows only, named explicitly)"),
             fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Flag each command line per firmware family as read, write or DANGEROUS (F0/F1, F7/FA flash, FB reset, A7 register write). Static: nothing is sent.

    Access: reads files only. Sends nothing to a monitor.
    """
    with handled(as_json or fmt == "json"):
        text = ""
        if script is not None:
            text = sys.stdin.read() if str(script) == "-" else script.read_text(encoding="utf-8")
        text += "".join("\n" + c for c in cmd)
        if not text.strip():
            raise MstarfwError("nothing to lint: give a script file, - for stdin, or --cmd")
        fams = [ddcref.parse_lint_family(f) for f in family] or list(ddcref.FAMILIES)
        cmds = ddcref.parse_script(text)
        if not cmds:
            raise MstarfwError("no command lines found (only comments or blanks)")
        rep = build_lint(cmds, list(dict.fromkeys(fams)), "stdin" if str(script) == "-" else str(script or "--cmd"))
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def attach_lint(app: typer.Typer) -> None:
    app.command("lint")(lint_cmd)


def register(app: typer.Typer) -> None:
    if LINT_ENABLED:
        attach_lint(ddc_app)
    app.add_typer(ddc_app, name="ddc")
