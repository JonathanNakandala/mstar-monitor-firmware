"""`mstarfw gamut`: coverage of the colour standards by a panel's primaries, and the two diagrams as SVG. Offline.

The primaries come from the command line, from an EDID file (only its chromaticity bytes are read, so that no serial
number can reach the output) or from the `gamut_panel` record of a firmware image. Logic: `picture/gamut.py`.
"""

from __future__ import annotations

from enum import Enum
from pathlib import Path

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled, refuse_existing, write_new
from mstarfw.core.errors import MstarfwError
from mstarfw.formats import edid_full
from mstarfw.picture import gamut, run
from mstarfw.picture.render import gamut_svg
from mstarfw.report import Report, Table


class Diagram(str, Enum):
    both = "both"
    gamut = "gamut"
    white = "white"


FILES = {Diagram.gamut: "chromaticity.svg", Diagram.white: "white-points.svg"}


def from_edid(path: Path) -> list[gamut.Point]:
    data = path.read_bytes()
    try:
        edid_full.read_file(data)  # header, length
    except edid_full.EdidFileError as e:
        raise MstarfwError(f"{path}: {e}") from e
    if sum(data[:128]) % 256:
        raise MstarfwError(f"{path}: the checksum of the base block is wrong")
    return gamut.edid_chromaticity(data[:128])


def from_firmware(path: Path, member: str | None) -> list[gamut.Point]:
    table = run.load_set(path, member=member).tables.get("gamut_panel")
    if table is None:
        raise MstarfwError(f"{path}: no gamut_panel record found (the finders do not know every firmware)")
    return table.points()


def read_panel(red, green, blue, white, edid, firmware, member) -> tuple[list[gamut.Point] | None, gamut.Point | None, str]:
    """(R, G, B; white or None; where from). None for all three when no panel was given."""
    typed = any(v is not None for v in (red, green, blue))
    if sum((typed, edid is not None, firmware is not None)) > 1:
        raise MstarfwError("give the panel one way only: --red/--green/--blue, --edid or --firmware")
    if typed:
        if None in (red, green, blue):
            raise MstarfwError("--red, --green and --blue go together")
        points = [gamut.parse_xy(v, n) for v, n in ((red, "red"), (green, "green"), (blue, "blue"))]
        w, source = None, "typed values"
    elif edid is not None:
        *points, w = from_edid(edid)
        source = "EDID: what the monitor reports about itself, not measured"
    elif firmware is not None:
        *points, w = from_firmware(firmware, member)
        source = "firmware gamut_panel record: what the program assumes, not measured"
    else:
        if member is not None:
            raise MstarfwError("--member goes with --firmware")
        points, w, source = None, None, ""
    if white is not None:
        w = gamut.parse_xy(white, "white")
    if points is not None:
        gamut.check_panel(*points, w)
    elif w is not None:
        gamut.check_panel(*gamut.STANDARDS["BT.2020"], w)
    return points, w, source


def gamut_cmd(red: str = typer.Option(None, "--red", metavar="X,Y", help="the panel's red as CIE 1931 x,y"),
              green: str = typer.Option(None, "--green", metavar="X,Y", help="the panel's green"),
              blue: str = typer.Option(None, "--blue", metavar="X,Y", help="the panel's blue"),
              white: str = typer.Option(None, "--white", metavar="X,Y", help="the panel's white; drawn, no part of the coverage"),
              edid: Path = typer.Option(None, "--edid", metavar="FILE", help="take red, green, blue and white from a binary EDID file"),
              firmware: Path = typer.Option(None, "--firmware", metavar="IMAGE", help="take them from the gamut_panel record of a firmware"),
              member: str = typer.Option(None, help="member of a ZIP, with --firmware"),
              label: str = typer.Option("Panel", "--label", help="the panel's name in the pictures"),
              diagram: Diagram = typer.Option(Diagram.both, "--diagram", help="which picture to draw"),
              out_dir: Path = typer.Option(None, "--out-dir", help="write the pictures into this folder, as new files"),
              fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Compare a panel's red, green and blue with sRGB, Display P3, Adobe RGB and BT.2020, and draw diagrams.

    Coverage is the share of a standard's triangle that the panel's triangle overlaps; the area ratio only compares sizes.
    Both are given in the CIE 1976 u'v' diagram and in the CIE 1931 xy diagram, which differ. The pictures are
    chromaticity.svg and white-points.svg; the second needs no panel (`--diagram white`).

    Access: reads files; writes the pictures into --out-dir.
    """
    with handled(as_json or fmt == "json"):
        points, w, source = read_panel(red, green, blue, white, edid, firmware, member)
        if points is None and diagram != Diagram.white:
            raise MstarfwError("no panel given: use --red/--green/--blue, --edid or --firmware (or --diagram white)")
        wanted = [d for d in (Diagram.gamut, Diagram.white) if diagram in (d, Diagram.both)]
        files = []
        if out_dir is not None:
            targets = [out_dir / FILES[d] for d in wanted]
            refuse_existing(*targets)
            for d, target in zip(wanted, targets):
                text = gamut_svg.gamut_picture(points, label, w) if d == Diagram.gamut else gamut_svg.white_picture(w, label)
                write_new(target, text.encode("utf-8"))
                files.append(str(target))
    rep = Report("gamut", f"{label}: " + (source if points else "white points, no panel"))
    rep.data = {"files": files}
    if points:
        rows = gamut.table(points)
        rep.section("Coverage, percent").tables.append(Table(
            ["standard", "covered u'v'", "covered xy", "area ratio u'v'", "area ratio xy"],
            [[r["standard"], *(f"{r[k]:.1f}" for k in ("coverage_uv", "coverage_xy", "area_ratio_uv", "area_ratio_xy"))] for r in rows],
            "Covered: overlap with the standard. Area ratio: the sizes divided, which can be high where coverage is not."))
        rep.data.update({"panel": {n: list(p) for n, p in zip(("red", "green", "blue"), points)}, "white": list(w) if w else None,
                         "source": source, "standards": rows})
    for f in files:
        rep.notes.append(f"wrote {f}")
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.command("gamut")(gamut_cmd)
