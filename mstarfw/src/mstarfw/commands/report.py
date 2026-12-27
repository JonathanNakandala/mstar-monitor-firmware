"""`mstarfw report FILE --out out/report.html`: one offline page with what is known about a firmware file.

The sections are made in `image/report_sections.py` (to keep) and `image/report_share.py` (`--share`, for others), from the readers
behind the other commands; `image/report_html.py` writes the page.
"""

from __future__ import annotations

import os
from pathlib import Path

import typer

from mstarfw import __version__
from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, QUIET, emit, handled, write_new
from mstarfw.core.errors import RefusedError
from mstarfw.image import guide, report_html, report_page, report_sections, report_share
from mstarfw.image.report_source import Source
from mstarfw.report import Report, Table
from mstarfw.report.model import EXIT_NOT_FIRMWARE

KEEP = ("Keep this page to yourself: it repeats texts and names from the firmware, which are the maker's work, and the name of your file. "
        "For a page to show to others, run the command again with --share.")
SHARED = ("Made to be shared: it holds counts, sizes and names from fixed lists only. Texts, pictures, dates, serial numbers, file names and paths "
          "are not in it, and the commands say FILE where you put the name of your own copy.")


def make_page(src: Source, share: bool) -> report_page.Page:
    if share:
        return report_page.Page("Firmware report", [SHARED], report_page.run(report_share.SPECS, src, details=False))
    return report_page.Page(f"Firmware report: {src.path.name}", [KEEP], report_page.run(report_sections.SPECS, src, details=True))


def check_target(source: Path, out: Path, force: bool) -> None:
    """Refuse before the long reading. The firmware itself is never written over, not even with --force."""
    if out.exists() and os.path.samefile(source, out):
        raise RefusedError(f"{out} is the firmware file itself; give another name to --out")
    if out.is_dir():
        raise RefusedError(f"{out} is a folder; give a file name to --out")
    if os.path.lexists(out) and not force:
        raise RefusedError(f"{out} exists; pass --force to overwrite")


def report_cmd(path: Path = typer.Argument(..., help="a firmware file, or a ZIP holding one"),
               page: Path = typer.Option(..., "--out", help="the HTML file to write"),
               share: bool = typer.Option(False, "--share", help="a page for others: no texts, pictures, dates, serial numbers, file names or paths; no hash of a flash copy"),
               force: bool = typer.Option(False, "--force", help="overwrite an existing file"),
               fmt: str = FORMAT, as_json: bool = JSON, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Write one HTML page with what is known about a firmware file: map, chip, EDIDs, menu texts, codes, dimming, code, and what was not read.

    The page works offline and holds no script. A section that fails says so, and the others are written all the same (exit 1). Exit 4
    when the file is not firmware at all.

    Access: reads files; writes the page to --out.
    """
    with handled(as_json or fmt == "json"):
        src = Source(path)
        check_target(path, page, force)
        doc = make_page(src, share)
        data = report_html.render(doc, __version__).encode("utf-8", "backslashreplace")
        if force:
            page.parent.mkdir(parents=True, exist_ok=True)
            page.write_bytes(data)
        else:
            write_new(page, data)
    rep = Report("report", f"wrote {page}", subject=str(path))
    for s in doc.sections:
        if s.state == report_page.FAILED:
            rep.add("warn", "section-failed", f"{s.title}: {s.message}", "[C]")
    rep.section("Sections").tables.append(Table(["section", "state"], [[s.title, s.state] for s in doc.sections]))
    rep.notes.append("this page may be shared" if share else "keep this page to yourself; --share makes one for others")
    rep.data = {"page": str(page), "bytes": len(data), "share": share, "sections": [{"id": s.ident, "state": s.state} for s in doc.sections]}
    try:
        if src.case == guide.NOT_FIRMWARE:
            rep.exit_override = EXIT_NOT_FIRMWARE
    except Exception:  # noqa: BLE001 - the page says that this could not be worked out
        pass
    emit(rep, fmt=fmt, as_json=as_json, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.command("report")(report_cmd)
