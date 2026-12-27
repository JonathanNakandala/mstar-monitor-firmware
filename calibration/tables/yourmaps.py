"""Draws which colours are wrong, and by how much, from your own readings of any monitor. Reads and writes files only.

    PYTHONPATH=calibration python -m tables.yourmaps READINGS.csv --host-scale 1.83 --out out/maps
    PYTHONPATH=calibration python -m tables.yourmaps A.csv B.csv --name "Mode A" "Mode B" --host-scale 1.83 --range-from RGB.csv --out out/maps
    PYTHONPATH=calibration python -m tables.yourmaps SDR.csv --target srgb --out out/maps

READINGS.csv comes from calibration/patches/measure.py (`p3` for HDR, `colours` for SDR), or from another program as plain rows
with the header name,R,G,B,X,Y,Z. There R, G and B are the full-range signal from 0 to 1 and X, Y and Z are in cd/m2; say what the
signal is with --signal hdr or --signal sdr. It writes error-whole.svg, error-colour-alone.svg, error-by-brightness.svg and scores.txt.

HDR is judged against the light its BT.2020 PQ signal asks for, SDR against --target at the brightness of the monitor's own white.
macOS sends HDR brighter or darker than it is asked to, by a factor that depends on the brightness slider. No reading can tell a wrong
factor from a monitor that is too bright or too dark, so the factor has to be given."""

import argparse
import csv
import math
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
from liveloop.cie import D65, rgb_to_xyz
from liveloop.colour import pq_code, pq_nits
from sdr.targets import CURVES, PRIMARIES, Target

from .common import DARK
from .errormaps import BAND_ROW, DARKEST, Chart, Mode, band_rows, greys, legend, pair
from .svg import SOFT, Svg

PLAIN = ["name", "r", "g", "b", "x", "y", "z"]
SERIES_REFUSED = {"e2": "reads while the picture changes", "e7": "shows a second patch beside the first"}
PICTURES = {"whole": "error-whole.svg", "alone": "error-colour-alone.svg", "bands": "error-by-brightness.svg"}
REPORT = "scores.txt"
TYPED, READ = 0.002, 0.005  # how much negative light still counts as inside the range; readings repeat less well than typed values
LAYOUT = {1: (760, 440), 2: (374, 320)}  # maps in a row: distance between them, size; three and more: (241, 226)
LONGEST_NAME = 28


class Problem(Exception):
    """Something the user can put right."""


@dataclass(frozen=True)
class Readings:
    """One file: the signal as it was asked for, full range 0 to 1, and the light in cd/m2."""

    path: Path
    hdr: bool
    from_mac: bool  # written by measure.py
    labels: list[str]
    signal: np.ndarray
    XYZ: np.ndarray

    @property
    def black(self) -> np.ndarray:
        dark = self.XYZ[self.signal.max(axis=1) == 0]
        return dark.mean(axis=0) if len(dark) else np.zeros(3)

    @property
    def grey(self) -> np.ndarray:
        return (np.ptp(self.signal, axis=1) < 1e-9) & (self.signal.max(axis=1) > 0)


@dataclass(frozen=True)
class Range:
    """What the monitor can show: `columns` is the light of red, green and blue."""

    columns: np.ndarray
    source: str
    slack: float

    @classmethod
    def of(cls, corners, source: str, slack: float = TYPED) -> "Range":
        return cls(rgb_to_xyz(corners, D65), source, slack)

    def reach(self, wanted, black) -> np.ndarray:
        amounts = np.linalg.solve(self.columns, (wanted - black).T).T
        return amounts.min(axis=1) >= -self.slack * amounts.max(axis=1)


@dataclass(frozen=True)
class Read(Mode):
    """A Mode of errormaps.py that knows its labels, and what an SDR signal asks for."""

    labels: tuple[str, ...] = ()
    black: np.ndarray = field(default_factory=lambda: np.zeros(3))
    target: Target | None = None  # None: BT.2020 PQ
    factor: str = ""
    scale: float = 1.0  # the number in `factor`
    range: Range | None = None

    @property
    def wanted(self) -> np.ndarray:
        return super().wanted if self.target is None else self.target.xyz(self.signal, self.black)

    @property
    def level(self) -> np.ndarray:
        return super().level if self.target is None else self.target.eotf(self.signal).max(axis=1) * self.target.luminance

    def pair(self, error: np.ndarray, which: str, every: bool = False) -> str:
        """`average / worst`; with `every`, of the colours outside the range too."""
        kind = self.grey if which == "greys" else ~self.grey
        chosen = error[kind & (self.level >= DARK) & (self.level <= self.limit) & (self.can | every)]
        return pair((len(chosen), float(chosen.mean()), float(chosen.max()))) if len(chosen) else "none read"


# --- the files -----------------------------------------------------------------------------------------------------


def number(text, where: str) -> float:
    try:
        value = float(text)
    except (TypeError, ValueError):
        raise Problem(f"{where}: {text!r} is not a number (use a point, not a comma, for decimals)") from None
    if not math.isfinite(value):
        raise Problem(f"{where}: {text!r} is not a usable number")
    return value


def read(path: Path, signal: str | None = None) -> Readings:
    """`signal`: "hdr" or "sdr", for plain files, which do not say it."""
    try:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.reader(handle))
    except (OSError, UnicodeDecodeError) as e:
        raise Problem(f"{path}: cannot be read as a CSV text file ({e})") from e
    rows = [(n, row) for n, row in enumerate(rows, 1) if any(c.strip() for c in row)]
    if len(rows) < 2:
        raise Problem(f"{path}: no readings in it")
    header = [c.strip() for c in rows[0][1]]
    if {"code_r", "phase", "mode"} <= set(header):
        found = measured(path, header, rows[1:], signal)
    elif [c.lower() for c in header] == PLAIN:
        if signal is None:
            raise Problem(f"{path}: a plain file does not say what its signal is: add --signal hdr (BT.2020 PQ) or --signal sdr")
        found = signal == "hdr", False, plain(path, rows[1:])
    else:
        raise Problem(f"{path}: the first line is neither that of measure.py nor name,R,G,B,X,Y,Z"
                      + (" (it has semicolons: save it with commas)" if ";" in header[0] else ""))
    hdr, from_mac, data = found
    labels, codes, XYZ = [d[0] for d in data], np.array([d[1] for d in data]), np.array([d[2] for d in data])
    if codes.min() < 0 or codes.max() > 1:
        raise Problem(f"{path}: the signal must lie between 0 and 1. Divide 8-bit codes by 255 and 10-bit codes by 1023")
    if XYZ.min() < -0.05:
        raise Problem(f"{path}: a reading has negative light")
    if not (XYZ[:, 1] > 0).any():
        raise Problem(f"{path}: every reading is black")
    return Readings(path, hdr, from_mac, labels, codes, np.maximum(XYZ, 0))


def plain(path: Path, rows) -> list[tuple]:
    out = []
    for n, row in rows:
        if len(row) != 7:
            raise Problem(f"{path}, line {n}: {len(row)} columns, wanted 7: name,R,G,B,X,Y,Z")
        values = [number(v, f"{path}, line {n}") for v in row[1:]]
        out.append((row[0].strip(), values[:3], values[3:]))
    return out


def measured(path: Path, header: list[str], rows, signal: str | None) -> tuple[bool, bool, list[tuple]]:
    """The settled readings of a file of measure.py."""
    rows = [(n, dict(zip(header, row))) for n, row in rows]
    series = {r.get("series") for _, r in rows}
    for name in series & set(SERIES_REFUSED):
        raise Problem(f"{path}: the series {name} {SERIES_REFUSED[name]}. Use `p3` for HDR or `colours` for SDR")
    modes = {r["mode"] for _, r in rows}
    if len(modes) != 1:
        raise Problem(f"{path}: readings of several modes in one file: {', '.join(sorted(map(str, modes)))}")
    mode = modes.pop()
    if mode not in ("pq", "sdr", "sdr10"):
        raise Problem(f"{path}: read with --mode {mode}. Read again with --mode pq (HDR) or --mode sdr10 (SDR)")
    if signal and (signal == "hdr") != (mode == "pq"):
        raise Problem(f"{path}: --signal {signal}, but the file says --mode {mode}. Leave --signal out for files of measure.py")
    rows = [(n, r) for n, r in rows if r["phase"] == "settled"]
    if not rows:
        raise Problem(f"{path}: no settled readings: the run was cut short")
    if len({r.get("window_pct") for _, r in rows}) > 1:
        raise Problem(f"{path}: several patch sizes in one file. The same colour can differ with the size: use one size a file")
    return mode == "pq", True, [(r["label"], *([number(r.get(c), f"{path}, line {n}, {c}") for c in names]
                                               for names in (("code_r", "code_g", "code_b"), ("X", "Y", "Z")))) for n, r in rows]


# --- what the monitor can show ---------------------------------------------------------------------------------------


def pure(files: list[Readings]) -> Range | None:
    """The range from readings of red, green and blue alone; the deepest of each. A Display P3 red inside an HDR signal is not one:
    it holds some green, and a monitor that shows it too pale would seem unable to do better."""
    from mstarfw.picture.gamut import check_panel, uv

    corners = []
    for channel in range(3):
        others = [c for c in range(3) if c != channel]
        found = []
        for f in files:
            alone = (f.signal[:, channel] > 0) & (f.signal[:, others].max(axis=1) == 0) & (f.XYZ[:, 1] >= 1)
            light = np.maximum(f.XYZ[alone] - f.black, 0)
            found += [(xyz[0] / xyz.sum(), xyz[1] / xyz.sum()) for xyz in light if xyz[1] > 0]
        if not found:
            return None
        corners.append(max(found, key=lambda p: math.dist(uv(p), uv(D65))))
    said = "red, green and blue read alone in " + ", ".join(dict.fromkeys(f.path.name for f in files))
    try:
        check_panel(*corners)
    except Exception as e:  # MstarfwError: says what is wrong with them
        raise Problem(f"{said}: {e}") from e
    return Range.of(corners, said, READ)


def stated(args) -> Range | None:
    """The range the user gave: typed values, an EDID, or a file of pure colours."""
    from mstarfw.commands.gamut import read_panel
    from mstarfw.core.errors import MstarfwError

    typed = any((args.red, args.green, args.blue))
    if sum((typed, args.edid is not None, bool(args.range_from))) > 1:
        raise Problem("give the range one way only: --red/--green/--blue, --edid or --range-from")
    if args.range_from:
        found = pure([read(p, args.signal) for p in args.range_from])
        if found is None:
            raise Problem("--range-from: no readings of red, green and blue alone (the other two channels at 0). "
                          "`measure.py rgb` makes them; those of `p3` are Display P3 colours")
        return found
    try:
        corners, _, source = read_panel(args.red, args.green, args.blue, None, args.edid, None, None)
    except (MstarfwError, OSError) as e:
        raise Problem(str(e)) from e
    return Range.of(corners, source) if corners else None


# --- brightness ------------------------------------------------------------------------------------------------------


def estimate(f: Readings) -> tuple[float, float]:
    """(how many times the light asked for the middle greys gave, the largest such number divided by the smallest)."""
    asked, light = pq_nits(f.signal[f.grey]).max(axis=1), f.XYZ[f.grey, 1]
    middle = (asked >= 5) & (light < 0.7 * f.XYZ[:, 1].max())
    if middle.sum() < 3:
        raise Problem(f"{f.path}: fewer than three middle greys, too few to estimate the Mac's factor: type it with --host-scale")
    times = light[middle] / asked[middle]
    return float(np.median(times)), float(times.max() / times.min())


def factors(files: list[Readings], given: list[str] | None, colour_only: bool) -> list[tuple[float, str]]:
    """(factor, where it is from) for each file."""
    if given and len(given) not in (1, len(files)):
        raise Problem(f"--host-scale: {len(given)} values for {len(files)} files. Give one for all, or one for each")
    given = given * len(files) if given and len(given) == 1 else given or [None] * len(files)
    out = []
    for f, text in zip(files, given, strict=True):
        if text is None and not f.from_mac:
            out.append((1.0, "not given: a plain file is taken to hold the signal as it was sent"))
        elif text is None and not colour_only:
            raise Problem(f"""{f.path}: how much brighter than asked did the Mac send this? It depends on the brightness slider. One of:
  --host-scale NUMBER     the factor: SDR white in cd/m2, as macOS records it for this monitor, divided by 100
  --host-scale estimate   from the greys. That takes the monitor's own middle greys as right: too bright or too dark no longer shows
  --colour-only           draw the error of colour alone, which does not depend on the factor""")
        elif text is None or text == "estimate":
            value, spread = estimate(f)
            words = "estimated from the greys, taking their middle as right" + ("; only chooses what counts" if colour_only else "")
            if spread > 1.1:
                words += f"; NOT reliable: they are {spread:.2f} times apart, so this monitor does not follow the signal"
            out.append((value, words))
        else:
            value = number(text, "--host-scale")
            if not 0.05 <= value <= 20:
                raise Problem(f"--host-scale {text}: a factor, such as 1.83, not a brightness")
            out.append((value, "given"))
    return out


def ceiling(f: Readings, factor: float) -> float | None:
    """cd/m2 this monitor gets to: where its greys stop rising, or the brightest grey that was asked for if they still rise."""
    asked, light = pq_nits(f.signal[f.grey]).max(axis=1) * factor, f.XYZ[f.grey, 1]
    if len(asked) < 2:
        return None
    order = np.argsort(asked)
    (a, b), (y, z) = asked[order[-2:]], np.maximum(light[order[-2:]], 1e-6)
    rising = b > a * 1.001 and math.log(z / y) > 0.5 * math.log(b / a)
    return float(b if rising else light.max())


# --- readings to modes -------------------------------------------------------------------------------------------------


def modes_of(files: list[Readings], names: list[str], args) -> tuple[list[Read], str]:
    """(what to draw, where the upper end of the scored brightness is from)."""
    given, out = stated(args), []
    if files[0].hdr:
        if args.target or args.luminance:
            raise Problem("--target and --luminance are for SDR. HDR is judged against its own signal, BT.2020 PQ")
        scales = factors(files, args.host_scale, args.colour_only)
        tops = [ceiling(f, s) for f, (s, _) in zip(files, scales, strict=True)]
        limit, source = args.limit, "given with --limit"
        if limit is None:
            if None in tops:
                raise Problem("too few greys to see how bright the monitor gets: give --limit in cd/m2")
            limit = min(tops)
            source = "from the greys" + (", the least bright of the files, so that all are scored alike" if len(files) > 1 else "")
        for f, name, (scale, said), top in zip(files, names, scales, tops, strict=True):
            signal = pq_code(np.minimum(pq_nits(f.signal) * scale, 10000))
            out.append(mode(f, name, signal, limit * 1.01, max(limit, top or 0) * 1.01, None, given, f"{scale:.3g}, {said}", scale))
        return out, f"{limit:.0f} cd/m2, {source}"
    if args.host_scale or args.limit:
        raise Problem("--host-scale and --limit are for HDR. SDR is judged at the brightness of the monitor's own white")
    if not args.target:
        raise Problem(f"SDR readings need --target: what the picture should be. One of {', '.join(PRIMARIES)}")
    for f, name in zip(files, names, strict=True):
        white = f.XYZ[f.signal.min(axis=1) == 1]
        if args.luminance is None and not len(white):
            raise Problem(f"{f.path}: no reading of full white: give --luminance in cd/m2")
        level = args.luminance or float(white[:, 1].mean())
        target = Target.named(args.target, level, curve=args.curve)
        out.append(mode(f, name, f.signal, level * 1.01, level * 1.01, target, given))
    return out, "white of the monitor" if args.luminance is None else "given with --luminance"


def mode(f: Readings, name: str, signal, limit: float, brightest: float, target: Target | None, given: Range | None,
         factor: str = "", scale: float = 1.0) -> Read:
    reach = given or pure([f])
    everything = np.ones(len(signal), dtype=bool)
    whole = Read(name, "", signal, f.XYZ, everything, ~everything, limit, True, tuple(f.labels), f.black, target, factor, scale, reach)
    keep = (whole.level >= DARKEST) & (whole.level <= brightest)
    if not (keep & (whole.level >= DARK) & (whole.level <= limit)).any():
        raise Problem(f"{f.path}: nothing between {DARK} and {limit:.0f} cd/m2 to score. Is the factor or the limit right?")
    can = reach.reach(whole.wanted, f.black) if reach else whole.can
    return replace(whole, signal=signal[keep], XYZ=f.XYZ[keep], can=can[keep], dark=whole.level[keep] < DARK,
                   labels=tuple(label for label, k in zip(f.labels, keep, strict=True) if k))


# --- pictures ------------------------------------------------------------------------------------------------------------


def corners_of(m: Read) -> list:
    return list(m.range.columns.T) if m.range else []


def judged(modes: list[Read], target: str) -> str:
    if modes[0].target is None:
        return "Judged against the light the BT.2020 PQ signal asks for."
    levels = " and ".join(dict.fromkeys(f"{m.target.luminance:.0f}" for m in modes))
    return f"SDR, judged against {target}, curve {modes[0].target.curve}, at a white of {levels} cd/m2. Not comparable with HDR maps."


def notes(modes: list[Read], target: str) -> list[str]:
    """The lines below each picture: what it was judged against, and with which assumptions."""
    lines = [judged(modes, target)]
    if modes[0].target is None and any(m.factor.startswith("1,") is False for m in modes):
        said = list(dict.fromkeys(m.factor.split(",")[0] + (" (estimated)" if "estimated" in m.factor else " (given)") for m in modes))
        lines.append("What the computer was asked for, times " + (said[0] if len(said) == 1 else ", ".join(said) + ", in this order") + ".")
    with_range = [m.range is not None for m in modes]
    lines.append("Grey triangle: what the monitor can show, " + ("read from red, green and blue alone." if modes[0].range.slack == READ else "as given, not read.")
                 if all(with_range) else "No range" + ("" if not any(with_range) else " for some")
                 + ": colours the monitor cannot show at all look like errors here.")
    return lines


def begin(title: str, about: str, height: float, modes: list[Read]) -> Svg:
    s = Svg(760, round(height), title)
    s.text(10, 24, title, size=17, weight="bold")
    legend(s, 50, "square: outside what the monitor can show" if any(m.range for m in modes) else "")
    s.text(10, 80, about, size=13, fill=SOFT)
    return s


def end(s: Svg, y: float, lines: list[str]) -> str:
    for i, line in enumerate(lines):
        s.text(10, y + 17 * i, line, size=12, fill=SOFT)
    return s.document()


def maps(modes: list[Read], lines: list[str], alone: bool) -> str:
    """One chart for each file, with the greys below it, or with a line to the colour read if `alone`."""
    across = 2 if len(modes) == 4 else min(len(modes), 3)
    pitch, size = LAYOUT.get(across, (241, 226))
    block = size + (62 if alone else 138)
    lines = [*lines, f"Numbers: average / worst, from {DARK} to {" and ".join(dict.fromkeys(f'{m.limit / 1.01:.0f}' for m in modes))} cd/m2" + (", without squares." if any(m.range for m in modes) else ".")]
    rows = math.ceil(len(modes) / across)
    title = "Colour alone: the error without brightness" if alone else "Which colours are off"
    about = ("Line: from the colour asked for to the colour read. Dots: greys and colours." if alone
             else "A dot is a colour asked for. The bigger and darker, the further off it was shown.")
    s = begin(title, about, (118 if alone else 106) + rows * block + 17 * len(lines), modes)
    span = max(3700, *(m.level.max() * 1.1 / 0.35 for m in modes))
    for k, m in enumerate(modes):
        left, top = 34 + k % across * pitch, 134 + k // across * block
        error = m.error_of_colour() if alone else m.error()
        s.text(left, top - 23, m.name, size=15, weight="bold")
        s.text(left, top - 8, f"greys {m.pair(error, 'greys')}, colours {m.pair(error, 'colours')}", size=12)
        chart = Chart(s, left, top, size, (True, k % across == 0), corners_of(m))
        chart.words()
        if alone:
            chart.dots(m, m.level >= DARK, error, trail=True)
        else:
            chart.dots(m, ~m.grey, error)
            greys(s, left, top + size + 38, size, m, error, span)
    return end(s, (118 if alone else 106) + rows * block, lines)


def by_brightness(modes: list[Read], lines: list[str]) -> str:
    lines = [*lines, "Brightness: asked of the strongest of red, green and blue. Numbers: average / worst, without squares; no greys."]
    s = begin("The same dots, split by brightness", "", len(modes) * BAND_ROW + 126 + 17 * len(lines), modes)
    return end(s, band_rows(s, modes, [corners_of(m) for m in modes]) + 126, lines)


# --- the report ----------------------------------------------------------------------------------------------------------------


def report(files: list[Readings], modes: list[Read], limit: str, args) -> str:
    sdr = modes[0].target is not None
    out = ["Errors in delta E ITP, average / worst. 1 is about the smallest difference an eye can see.", judged(modes, args.target), ""]
    if not sdr:
        out += [f"Scored up to {limit}", ""]
    for f, m in zip(files, modes, strict=True):
        whole, alone = m.error(), m.error_of_colour()
        scored = (m.level >= DARK) & (m.level <= m.limit)
        out += [f"{m.name}  ({f.path.name})"]
        if not sdr:
            out.append(f"  Mac's factor         {m.factor}" if f.from_mac else f"  factor               {m.factor}")
            above = int((pq_nits(f.signal).max(axis=1) * m.scale > m.limit).sum())
            if above:
                out.append(f"  too bright to score  {above} readings asked for more than {m.limit:.0f} cd/m2; brightest reading {f.XYZ[:, 1].max():.0f}")
        out.append("  range                " + (m.range.source if m.range else "none: colours outside it cannot be told from errors"))
        out.append(f"  black                {f.black[1]:.3g} cd/m2" if (f.signal.max(axis=1) == 0).any() else "  black                not read, taken as 0")
        for which, kind in (("greys", m.grey), ("colours", ~m.grey)):
            count = int((m.counted & kind).sum())
            left_out = int((scored & kind & ~m.can).sum())
            if not args.colour_only:
                out.append(f"  {which:20} {m.pair(whole, which):13} {count} read" + (f", {left_out} outside the range left out" if left_out else ""))
                if left_out:
                    out.append(f"    with those         {m.pair(whole, which, every=True)}")
            out.append(f"    colour alone       {m.pair(alone, which)}")
        error = alone if args.colour_only else whole
        worst = sorted(np.flatnonzero(m.counted), key=lambda i: -error[i])[:5]
        out += ["  worst                " + ", ".join(f"{m.labels[i]} {error[i]:.1f}" for i in worst), ""]
    return "\n".join(out)


# --- the command ------------------------------------------------------------------------------------------------------------------


def options() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tables.yourmaps", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="+", type=Path, metavar="CSV", help="readings: one file for each monitor or picture mode")
    parser.add_argument("--name", nargs="+", metavar="NAME", help="what to call them, in the same order (default: the file names)")
    parser.add_argument("--out", type=Path, required=True, metavar="FOLDER")
    parser.add_argument("--force", action="store_true", help="replace pictures and scores that are already in the folder")
    parser.add_argument("--signal", choices=("hdr", "sdr"), help="what the signal of a plain file is: BT.2020 PQ, or SDR")
    hdr = parser.add_argument_group("HDR")
    hdr.add_argument("--host-scale", nargs="+", metavar="FACTOR",
                     help="how many times the light asked for the Mac sends, one for all files or one each; or `estimate`")
    hdr.add_argument("--limit", type=float, metavar="CDM2", help="score up to this brightness (default: what the greys reach)")
    hdr.add_argument("--colour-only", action="store_true", help="only the error of colour, with brightness set aside")
    sdr = parser.add_argument_group("SDR")
    sdr.add_argument("--target", choices=tuple(PRIMARIES), help="; ".join(f"{k}: curve {v}" for k, v in CURVES.items()))
    sdr.add_argument("--curve", help="another brightness curve: srgb, or a power such as 2.2")
    sdr.add_argument("--luminance", type=float, metavar="CDM2", help="judge against this white (default: the white that was read)")
    panel = parser.add_argument_group("what the monitor can show (default: red, green and blue read alone, if the file has them)")
    for name in ("red", "green", "blue"):
        panel.add_argument(f"--{name}", metavar="X,Y", help=f"the panel's {name} as CIE 1931 x,y")
    panel.add_argument("--edid", type=Path, metavar="FILE", help="take them from a saved EDID: what the monitor says, not measured")
    panel.add_argument("--range-from", type=Path, nargs="+", metavar="CSV", help="take them from other readings, such as `measure.py rgb`")
    return parser


def run(args) -> list[Path]:
    names = args.name or [p.stem for p in args.files]
    if len(names) != len(args.files):
        raise Problem(f"--name: {len(names)} names for {len(args.files)} files")
    if long := next((n for n in names if len(n) > LONGEST_NAME), None):
        raise Problem(f"the name {long!r} is too long for the picture: give one of up to {LONGEST_NAME} letters with --name")
    for option in ("limit", "luminance"):
        if getattr(args, option) is not None and not getattr(args, option) > 0:
            raise Problem(f"--{option} must be above 0")
    if args.curve is not None and args.curve != "srgb" and not 1 <= number(args.curve, "--curve") <= 4:
        raise Problem("--curve: srgb, or a power from 1 to 4")
    files = [read(p, args.signal) for p in args.files]
    if len({f.hdr for f in files}) > 1:
        raise Problem("HDR and SDR files together: they are judged against different things. Draw them in two commands")
    if files[0].hdr and args.curve:
        raise Problem("--curve is for SDR")
    modes, limit = modes_of(files, names, args)
    lines = notes(modes, args.target)
    drawn = {"alone": maps(modes, lines, True)}
    if not args.colour_only:
        drawn |= {"whole": maps(modes, lines, False), "bands": by_brightness(modes, lines)}
    texts = {PICTURES[k]: v for k, v in drawn.items()} | {REPORT: report(files, modes, limit, args)}
    there = [n for n in texts if (args.out / n).exists()]
    if there and not args.force:
        raise Problem(f"{args.out} already holds {', '.join(there)}. Name another folder, or add --force to replace them")
    try:
        args.out.mkdir(parents=True, exist_ok=True)
        for name, text in texts.items():
            (args.out / name).write_text(text, encoding="utf-8")
    except OSError as e:
        raise Problem(f"cannot write into {args.out}: {e}") from e
    print(texts[REPORT])
    return [args.out / n for n in texts]


def main(argv=None) -> int:
    args = options().parse_args(argv)
    try:
        for path in run(args):
            print(path)
    except Problem as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
