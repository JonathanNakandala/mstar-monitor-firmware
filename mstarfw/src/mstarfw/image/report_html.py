"""Write a report page as one HTML file: no script, nothing loaded from the net, light and dark, printable.

The only place that makes HTML. Every string goes through `esc`, whoever wrote it, and the page forbids scripts by a content policy
besides, so that a text such as `<script>` in a firmware stays a text.
"""

from __future__ import annotations

import html
from typing import Any

from mstarfw.image import report_map
from mstarfw.image.report_page import FAILED, NOT_HERE, NOTHING, SHOWN, Facts, Grid, Lines, Map, Page, Section, Text

POLICY = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
DARK = ("color-scheme:dark;--page:#0b0b0b;--card:#191919;--ink:#efefef;--soft:#b0b0b0;--line:#474747;--k-start:#338ced;--k-program:#e76624;--k-part:#00a888;"
        "--k-other:#9c9c9c;--k-empty:#303030;--k-closed:#474747;--hatch:#b0b0b0;--link:#84b9f3;--mark:#303030")
CSS = """
:root{color-scheme:light;--page:#f9f9f9;--card:#fff;--ink:#191919;--soft:#595959;--line:#c2c2c2;--k-start:#257de0;--k-program:#f47230;--k-part:#00b894;
--k-other:#8c8c8c;--k-empty:#e7e7e7;--k-closed:#e0e0e0;--hatch:#595959;--link:#1757ac;--mark:#e7f0fb}
@media (prefers-color-scheme:dark){:root{""" + DARK + """}}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
.skip{position:absolute;left:-99em}.skip:focus{left:1em;top:1em;background:var(--card);padding:.5em}
header,main,footer,nav{max-width:68rem;margin:0 auto;padding:0 1.25rem}
header{padding-top:2rem}h1{font-size:1.7rem;line-height:1.25;margin:0 0 .5rem;overflow-wrap:anywhere}h2{font-size:1.25rem;margin:0 0 .25rem}
h3{font-size:1rem;margin:1.25rem 0 .4rem}p{margin:.4rem 0;max-width:46rem}
a{color:var(--link)}a:focus-visible,[tabindex]:focus-visible{outline:3px solid var(--link);outline-offset:2px}
nav ol{columns:2 18rem;padding-left:1.4rem;margin:1rem 0}
section{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:1rem 1.25rem 1.25rem;margin:1rem 0}
.explain,.small,footer{color:var(--soft)}.small{font-size:.875rem}.note{border-left:4px solid var(--k-program);padding-left:.75rem}
.state{border:1px solid var(--line);border-radius:6px;padding:.5rem .75rem}
.wide{overflow-x:auto;margin:.75rem 0}
table{border-collapse:collapse;font-size:.9rem;font-variant-numeric:tabular-nums}caption{text-align:left;font-weight:600;padding:.25rem 0}
th,td{border-bottom:1px solid var(--line);padding:.3rem .9rem .3rem 0;text-align:left;vertical-align:top;overflow-wrap:break-word;max-width:34rem}
th{font-weight:600}.n{text-align:right}.s{white-space:nowrap}tr:target{background:var(--mark);outline:2px solid var(--link)}
pre{white-space:pre-wrap;overflow-wrap:anywhere;margin:.2rem 0;font:.875rem/1.5 ui-monospace,Menlo,Consolas,monospace}
.steps{list-style:none;padding:0;margin:.5rem 0}.steps li{margin:.5rem 0}
svg.map{width:100%;min-width:44rem;height:auto;display:block;font:13px system-ui,-apple-system,"Segoe UI",sans-serif}
svg a:hover rect,svg a:focus rect{stroke:var(--ink);stroke-width:2}svg a:focus{outline:none}
.axis{fill:var(--soft)}.label{fill:#0b0b0b}
.k-start{fill:var(--k-start)}.k-program{fill:var(--k-program)}.k-part{fill:var(--k-part)}.k-other{fill:var(--k-other)}.k-empty{fill:var(--k-empty)}
.k-closed{fill:var(--k-closed)}.hatch{fill:var(--hatch)}
.legend{list-style:none;display:flex;flex-wrap:wrap;gap:.25rem 1.25rem;padding:0;margin:.5rem 0;font-size:.875rem}
.swatch{display:inline-block;width:14px;height:14px;border-radius:3px;margin-right:.4rem;vertical-align:-2px;background:var(--k-other)}
.s-start{background:var(--k-start)}.s-program{background:var(--k-program)}.s-part{background:var(--k-part)}.s-empty{background:var(--k-empty)}
.s-closed{background:repeating-linear-gradient(45deg,var(--hatch) 0 3px,var(--k-closed) 3px 8px)}
footer{padding-bottom:2rem}
@media print{:root{color-scheme:light;--page:#fff;--card:#fff;--ink:#000;--soft:#444;--line:#999;--link:#000;--k-start:#257de0;--k-program:#f47230;--k-part:#00b894;
--k-other:#8c8c8c;--k-empty:#e7e7e7;--k-closed:#e0e0e0;--hatch:#595959}
body{font-size:10pt}nav,.skip{display:none}section{border:0;border-top:1px solid #999;border-radius:0;padding:.5rem 0}h2,h3,caption{break-after:avoid}
tr,li,svg.map{break-inside:avoid}.wide{overflow:visible}svg.map{min-width:0}svg,.swatch{print-color-adjust:exact;-webkit-print-color-adjust:exact}}
"""


SHORT = 24  # a cell this short stays on one line


def _plain(c: str) -> str:
    """Characters that cannot be seen, or that turn the direction of the text, as their number."""
    return c if c.isprintable() else f"\\x{ord(c):02x}" if ord(c) < 256 else f"\\u{ord(c):04x}"


def esc(value: object) -> str:
    return html.escape("".join(map(_plain, "yes" if value is True else "no" if value is False else "-" if value is None else str(value))), quote=True)


def _cell(value: Any, tag: str = "td", number: bool = False) -> str:
    text = f"{value:,}" if isinstance(value, int) and not isinstance(value, bool) else value
    kind = "n" if number else "s" if len(str(text)) <= SHORT else ""
    return f"<{tag}{' scope=\"col\"' if tag == 'th' else ''}{f' class=\"{kind}\"' if kind else ''}>{esc(text)}</{tag}>"


def _grid(g: Grid) -> str:
    numbers = [bool(g.rows) and all(isinstance(r[i], int) and not isinstance(r[i], bool) or r[i] is None for r in g.rows) for i in range(len(g.columns))]
    head = "".join(_cell(c, "th", n) for c, n in zip(g.columns, numbers, strict=True))
    body = "".join(f"<tr{f' id=\"{esc(g.anchors)}-{k}\"' if g.anchors else ''}>" + "".join(_cell(c, number=n) for c, n in zip(r, numbers, strict=True)) + "</tr>"
                   for k, r in enumerate(g.rows))
    return (f'<div class="wide" role="region" tabindex="0" aria-label="{esc(g.caption)}"><table><caption>{esc(g.caption)}</caption>'
            f"<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>")


def _facts(f: Facts) -> str:
    sure = any(r.sure for r in f.rows)
    rows = "".join(f'<tr><th scope="row">{esc(r.name)}</th>{_cell(r.value)}{_cell(r.sure) if sure else ""}</tr>' for r in f.rows)
    head = '<thead><tr><th scope="col">What</th><th scope="col">Answer</th><th scope="col">How sure</th></tr></thead>' if sure else ""
    return f'<div class="wide"><table>{head}<tbody>{rows}</tbody></table></div>'


def _item(item: Any, anchors: str) -> str:
    match item:
        case Facts():
            return _facts(item)
        case Grid():
            return _grid(item)
        case Text():
            return f"<p>{esc(item.text)}</p>"
        case Lines():
            return f"<h3>{esc(item.title)}</h3><ul>" + "".join(f"<li><bdi>{esc(x)}</bdi></li>" for x in item.lines) + "</ul>"
        case Map():
            return report_map.draw(item, anchors, esc)
    raise TypeError(f"no way to show {type(item).__name__}")


def _section(s: Section) -> str:
    anchors = next((i.anchors for i in s.items if isinstance(i, Grid) and i.anchors), "")
    out = [f'<section id="{esc(s.ident)}" aria-labelledby="{esc(s.ident)}-title"><h2 id="{esc(s.ident)}-title">{esc(s.title)}</h2>',
           f'<p class="explain">{esc(s.explain)}</p>']
    if s.state != SHOWN:
        label = {NOTHING: "Nothing found", NOT_HERE: "Does not apply to this file", FAILED: "Failed"}.get(s.state, "Not available here")
        out.append(f'<p class="state"><strong>{esc(label)}.</strong> {esc(s.message)}</p>')
    out += [_item(i, anchors) for i in s.items]
    if s.steps:
        out.append("<h3>More about this</h3>" + '<ul class="steps">' + "".join(f"<li><pre><code>{esc(x.command)}</code></pre>{esc(x.why)}</li>" for x in s.steps) + "</ul>")
    return "\n".join([*out, "</section>"])


def render(page: Page, version: str) -> str:
    links = "".join(f'<li><a href="#{esc(s.ident)}">{esc(s.title)}</a>{"" if s.state == SHOWN else f" ({esc(s.state)})"}</li>' for s in page.sections)
    notes = "".join(f'<p class="note">{esc(n)}</p>' for n in page.notes)
    body = "\n".join(_section(s) for s in page.sections)
    return (f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="{esc(POLICY)}">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(page.title)}</title><style>{CSS}</style></head>\n<body>'
            f'<a class="skip" href="#main">Skip to the report</a>\n<header><h1>{esc(page.title)}</h1>{notes}</header>\n'
            f'<nav aria-label="Sections"><ol>{links}</ol></nav>\n<main id="main">\n{body}\n</main>\n'
            f"<footer><p>Made by mstarfw {esc(version)} from the file alone. No monitor was asked.</p></footer>\n</body></html>\n")
