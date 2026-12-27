"""`mstarfw publish-check`: fail when a tracked file looks like firmware, key material or an image. Offline."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.image import library as lib
from mstarfw.image import publishcheck
from mstarfw.report import Report, Table

ALLOWLIST_NAME = "publish_allowlist.txt"
REVIEWED_NAME = "publish_reviewed.tsv"


def publish_check(repo: Optional[Path] = typer.Option(None, "--repo", help="repository root (default: found from the current folder)"),
                  allowlist: Optional[Path] = typer.Option(None, "--allowlist", help=f"glob list of synthetic fixtures (default: <repo>/{ALLOWLIST_NAME} if present)"),
                  reviewed: Optional[Path] = typer.Option(None, "--reviewed", help=f"reviewed false positives, one exact path per line with a content pin and a reason (default: <repo>/{REVIEWED_NAME} if present)"),
                  fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """List git-tracked files that must not be published (binaries, images under firmware-library/, high entropy, long hex runs, HDCP key shapes and name/size tripwire, recipe anchors over the 32-byte cap).

    CI gate: exit 0 when nothing is listed, 1 when anything is, 3 on an input error (not a git repository, malformed allowlist). `--json` gives
    `data.findings`, `data.by_rule`, `data.allowed` (reviewed exceptions with their reasons) and `data.unused_allowlist`.

    Access: reads git-tracked files only.
    """
    with handled(as_json or fmt == "json"):
        r = (repo or lib.find_repo()).resolve()
        res = publishcheck.run_full(r, allowlist or r / ALLOWLIST_NAME, reviewed=reviewed or r / REVIEWED_NAME)
    findings, n = res.findings, res.checked
    rep = Report("publish-check", f"{len(findings)} finding(s) in {n} tracked file(s)", subject=str(r))
    rep.notes.append("names and counts only; file content is never printed.")
    for f in findings:
        rep.add("fail", f.rule, f.detail, "[C]", f.path)
    if findings:
        rep.section("findings").tables.append(Table(["file", "line", "rule", "detail"], [[f.path, str(f.line or ""), f.rule, f.detail] for f in findings]))
    if res.allowed:
        rep.notes.append(f"{len(res.allowed)} file(s) are suppressed by reviewed exceptions in {REVIEWED_NAME} (each pinned to its content hash, with a reason)")
    if res.unused:
        rep.notes.append(f"{len(res.unused)} reviewed exception(s) suppress nothing (file removed or rule no longer fires): " + ", ".join(e.path for e in res.unused))
    by_rule: dict[str, int] = {}
    for f in findings:
        by_rule[f.rule] = by_rule.get(f.rule, 0) + 1
    rep.data = {"checked": n, "gate": "fail" if findings else "pass", "by_rule": dict(sorted(by_rule.items())),
                "findings": [{"path": f.path, "rule": f.rule, "detail": f.detail, "line": f.line} for f in findings],
                "allowed": [{"path": e.path, "rules": list(e.rules), "reason": e.reason, "found": [f.rule for f in fs]} for e, fs in res.allowed],
                "unused_allowlist": [e.path for e in res.unused]}
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color, exit_code=1 if findings else 0)


def register(app: typer.Typer) -> None:
    app.command("publish-check")(publish_check)
