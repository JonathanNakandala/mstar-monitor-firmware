"""Renderers: `render(report, fmt)` -> str for fmt in text, json, md, html. Pure functions; no I/O."""

from __future__ import annotations

import html
import json

from .model import Finding, Report, Section, Table

FORMATS = ("text", "json", "md", "html")
_COLOR = {"ok": "32", "info": "36", "warn": "33", "fail": "31"}


def _tag(f: Finding, color: bool) -> str:
    t = f"{f.severity.upper():<4}"
    return f"\x1b[{_COLOR[f.severity]}m{t}\x1b[0m" if color else t


def _finding_line(f: Finding, color: bool = False) -> str:
    loc = f" ({f.location})" if f.location else ""
    return f"  [{_tag(f, color)}] {f.code}: {f.message}{loc} {f.evidence}".rstrip()


def _cell(v) -> str:
    return "" if v is None else str(v)


def _table_text(t: Table) -> list[str]:
    cells = [[_cell(c) for c in r] for r in t.rows]
    widths = [max([len(h)] + [len(r[i]) for r in cells if i < len(r)]) for i, h in enumerate(t.columns)]
    out = [t.caption] if t.caption else []
    out.append("  ".join(h.ljust(w) for h, w in zip(t.columns, widths)).rstrip())
    out += ["  ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip() for r in cells]
    return out


def render_text(r: Report, *, color: bool = False, generic: bool = False) -> str:
    """Plain text. A report that carries `legacy_text` returns it unless `generic=True`."""
    if r.legacy_text is not None and not generic:
        return r.legacy_text
    lines = [r.title]
    lines += [_finding_line(f, color) for f in r.findings]
    lines += r.notes
    for s in r.sections:
        lines += ["", s.title] if s.title else [""]
        if s.text:
            lines.append(s.text)
        for t in s.tables:
            lines += _table_text(t)
        lines += [_finding_line(f, color) for f in s.findings]
    if r.result:
        lines.append(r.result)
    return "\n".join(lines)


def render_json(r: Report) -> str:
    return json.dumps(r.as_dict(), indent=2, ensure_ascii=False)


def _md_cell(v) -> str:
    return _cell(v).replace("|", "\\|").replace("\n", " ")


def _md_table(t: Table) -> list[str]:
    out = [f"*{t.caption}*", ""] if t.caption else []
    out.append("| " + " | ".join(_md_cell(c) for c in t.columns) + " |")
    out.append("|" + "|".join("---" for _ in t.columns) + "|")
    out += ["| " + " | ".join(_md_cell(c) for c in row) + " |" for row in t.rows]
    return out


def _md_findings(fs: list[Finding]) -> list[str]:
    return [f"- **{f.severity.upper()}** `{f.code}`: {f.message}" + (f" ({f.location})" if f.location else "")
            + (f" {f.evidence}" if f.evidence else "") for f in fs]


def render_markdown(r: Report) -> str:
    lines = [f"# {r.title}", ""]
    if r.subject:
        lines += [f"Subject: `{r.subject}`", ""]
    if r.findings:
        lines += ["## Findings", ""] + _md_findings(r.findings) + [""]
    for s in r.sections:
        lines += [f"## {s.title}", ""] if s.title else []
        if s.text:
            lines += (["```", s.text, "```", ""] if s.pre else [s.text, ""])
        for t in s.tables:
            lines += _md_table(t) + [""]
        if s.findings:
            lines += _md_findings(s.findings) + [""]
    if r.notes:
        lines += [n for n in r.notes] + [""]
    lines.append(f"Result: **{r.worst}** (exit code {r.exit_code})")
    return "\n".join(lines) + "\n"


_CSS = ("body{font:14px/1.45 system-ui,sans-serif;margin:2rem auto;max-width:60rem;padding:0 1rem;color:#222}"
        "table{border-collapse:collapse;margin:.5rem 0}td,th{border:1px solid #bbb;padding:.2rem .5rem;text-align:left}"
        "th{background:#eee}.ok{color:#176f2c}.info{color:#0b5b7a}.warn{color:#9a6a00}.fail{color:#b00020;font-weight:600}"
        "code,pre{background:#f3f3f3;padding:0 .2rem}pre{padding:.5rem;overflow:auto}")


def _h_findings(fs: list[Finding]) -> list[str]:
    out = ["<ul>"]
    for f in fs:
        loc = f" ({html.escape(f.location)})" if f.location else ""
        out.append(f'<li><span class="{f.severity}">{f.severity.upper()}</span> <code>{html.escape(f.code)}</code>: '
                   f"{html.escape(f.message)}{loc} {html.escape(f.evidence)}</li>")
    return out + ["</ul>"]


def _h_table(t: Table) -> list[str]:
    out = ["<table>"]
    if t.caption:
        out.append(f"<caption>{html.escape(t.caption)}</caption>")
    out.append("<tr>" + "".join(f"<th>{html.escape(c)}</th>" for c in t.columns) + "</tr>")
    out += ["<tr>" + "".join(f"<td>{html.escape(_cell(c))}</td>" for c in row) + "</tr>" for row in t.rows]
    return out + ["</table>"]


def render_html(r: Report) -> str:
    """One self-contained page: inline CSS, no scripts, no external requests."""
    body = [f"<h1>{html.escape(r.title)}</h1>"]
    if r.subject:
        body.append(f"<p>Subject: <code>{html.escape(r.subject)}</code></p>")
    if r.findings:
        body += ["<h2>Findings</h2>"] + _h_findings(r.findings)
    for s in r.sections:
        if s.title:
            body.append(f"<h2>{html.escape(s.title)}</h2>")
        if s.text:
            body.append(f"<pre>{html.escape(s.text)}</pre>" if s.pre else f"<p>{html.escape(s.text)}</p>")
        for t in s.tables:
            body += _h_table(t)
        if s.findings:
            body += _h_findings(s.findings)
    body += [f"<p>{html.escape(n)}</p>" for n in r.notes]
    body.append(f'<p>Result: <span class="{r.worst}">{r.worst}</span> (exit code {r.exit_code})</p>')
    return ("<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            f"<title>{html.escape(r.title)}</title><style>{_CSS}</style></head><body>\n" + "\n".join(body) + "\n</body></html>\n")


def render(r: Report, fmt: str = "text", *, color: bool = False) -> str:
    if fmt == "text":
        return render_text(r, color=color)
    if fmt == "json":
        return render_json(r)
    if fmt in ("md", "markdown"):
        return render_markdown(r)
    if fmt == "html":
        return render_html(r)
    raise ValueError(f"unknown format {fmt!r}; use one of {FORMATS}")


__all__ = ["FORMATS", "Section", "render", "render_html", "render_json", "render_markdown", "render_text"]
