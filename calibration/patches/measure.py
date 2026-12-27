#!/usr/bin/env python3
"""Show HDR patches on a monitor (patch.swift) and read them with ArgyllCMS's spotread.

    python calibration/patches/measure.py SERIES -X METER.ccss --execute

Sends nothing to the monitor and changes no settings. Without --execute it prints the patches (label, window, channels, code,
signal) and about how long they take, and opens nothing.

check, ramp, cross, peak, rgb, prim    greys, one-channel ramps, window sizes
one     a single patch: --nits or --code, --window, --channel or --channels; --p3 R,G,B for a linear Display P3 colour
colours greys, pure and mixed SDR colours for an error map: --mode sdr10
p3      Display P3 greys, primaries, secondaries and mixed colours inside the BT.2020 PQ signal (p3.py)
e1      do red, green and blue add up?
e2      how fast does the light follow a direct switch from white to green and back?
e3      does the window size matter?
e7      does a white patch far away change a red one?

Each patch is read at once and again after --settle seconds; e2 reads back to back instead. The rows go to a CSV file in
out/measurements/: the light, the code sent for each channel, the patch and its timing, the correction file, and what the link was.
The link format cannot be read by this script: pass --link-format from what System Settings or link_info.py shows.

--nits is what macOS is asked for, not what reaches the panel: macOS multiplies it by a factor that depends on the
monitor's brightness slider.

-X takes a colorimeter correction for this kind of screen, .ccss or .ccmx; `oeminst -c FILE.edr` makes a .ccss.
What to do with the CSV file: docs/tools/measure-your-monitor.md
"""

import argparse
import csv
import datetime as dt
import os
import pty
import re
import select
import signal
import subprocess
import sys
import time
from pathlib import Path

import p3
from pq import nits_to_pq, pq_to_nits, quantise

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RESULTS = ROOT / "out/measurements"
SPOTREAD = ROOT / "Argyll_V3.5.0/bin/spotread"
RESULT_RE = re.compile(r"Result is XYZ: +(\S+) +(\S+) +(\S+), +Yxy: +(\S+) +(\S+) +(\S+)")
PROMPT = "to take a reading:"
SCREEN = "UP2718Q"
ABORT_NITS = 1600  # far above the Dell's specification: something is wrong (--max-nits for a brighter monitor)
CORRECTIONS = (".ccss", ".ccmx")


class Spotread:
    def __init__(self, ccss: Path | None, fast: bool = False):
        # -Y A: non-adaptive integration (spotread.html): faster, less accurate in the dark.
        command = ([str(SPOTREAD), "-e", "-x"] + (["-Y", "A"] if fast else [])
                   + (["-X", str(ccss)] if ccss else []))
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.execv(command[0], command)
        self.log = ""
        self._until(PROMPT, 60)

    def _until(self, text: str, timeout: float) -> str:
        out, end = "", time.time() + timeout
        while text not in out:
            if not select.select([self.fd], [], [], max(0, end - time.time()))[0]:
                raise RuntimeError(f"spotread did not answer: {out[-400:]!r}")
            chunk = os.read(self.fd, 4096).decode(errors="replace")
            if not chunk:
                raise RuntimeError(f"spotread ended: {out[-400:]!r}")
            out += chunk
        self.log += out
        return out

    def read(self) -> tuple[float, ...]:
        """(X, Y, Z, Y, x, y), absolute cd/m2."""
        os.write(self.fd, b" ")
        out = self._until(PROMPT, 40)
        match = RESULT_RE.search(out)
        if not match:
            raise RuntimeError(f"no reading in: {out[-400:]!r}")
        return tuple(float(v) for v in match.groups())

    def close(self):
        os.kill(self.pid, signal.SIGKILL)
        os.waitpid(self.pid, 0)


class Patches:
    def __init__(self, mode: str, screen: str = SCREEN):
        """`screen`: a part of the name macOS shows for the monitor."""
        binary = HERE / "build/patch"
        source = HERE / "patch.swift"
        if not binary.exists() or binary.stat().st_mtime < source.stat().st_mtime:
            binary.parent.mkdir(exist_ok=True)
            subprocess.run(["swiftc", "-O", str(source), "-o", str(binary)], check=True)
        self.process = subprocess.Popen([str(binary), mode, screen], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, text=True)
        self.banner = self._reply("ready")

    def _reply(self, expect: str) -> str:
        line = self.process.stdout.readline().strip()
        if not line.startswith(expect):
            raise RuntimeError(f"patch window: {line!r}")
        return line

    def send(self, command: str) -> str:
        self.process.stdin.write(command + "\n")
        self.process.stdin.flush()
        return self._reply("ok")

    def close(self):
        self.process.stdin.close()
        self.process.wait(timeout=5)


def patch(label, nits=None, code=None, window=10, channels=(1, 1, 1)):
    code = quantise(nits_to_pq(nits) if code is None else code)
    return {"label": label, "code": code, "window": window, "channels": channels}


CHANNELS = {"R": (1, 0, 0), "G": (0, 1, 0), "B": (0, 0, 1), "C": (0, 1, 1), "M": (1, 0, 1),
            "Y": (1, 1, 0), "W": (1, 1, 1)}
E1_PATCHES = ("R", "G", "B", "RG", "GB", "RB", "RGB")
E1_LEVELS = (100, 400)
E1_OTHERS = (0.1, 0.25, 0.5)  # G with the other two channels at this fraction of its code
E3_WINDOWS = (1, 4, 10, 25)
E2_LEVELS = (100, 400)
E7_LEVELS = (100,)
E7_WINDOW = 4  # percent; at 10 % the patch is 1214 px wide and two of them cannot be 400 px apart
E7_MIN_CLEAR_PX = 400  # the Dell's zones are 160 x 135 px: about 2.5 of them
E7_GAP_PX = 600
SCREEN_PX = (3840, 2160)
LINK_FORMATS = ("unknown", "rgb444", "ycbcr444", "ycbcr422", "ycbcr420")
# requested cd/m2, closer together at the dark end; at slider 0.83 macOS sends about twice these
PRIM_LEVELS = (0.25, 0.5, 1, 2, 4, 7, 12, 20, 30, 45, 65, 90, 125, 170, 225, 290, 360, 440, 520, 600)
SERIES = ["check", "ramp", "cross", "peak", "rgb", "one", "e1", "e2", "e3", "e7", "p3", "prim", "colours"]


def channels_of(letters: str) -> tuple[float, float, float]:
    return tuple(float(c in letters) for c in "RGB")


def parse_channels(args) -> tuple[float, float, float]:
    """--channels r,g,b fractions, or --channel R|G|B|C|M|Y|W; default white."""
    if args.channels:
        values = tuple(float(v) for v in args.channels.split(","))
        if len(values) != 3 or not all(0 <= v <= 1 for v in values):
            raise SystemExit("--channels needs three fractions 0..1, e.g. 0.1,1,0.1")
        return values
    if args.channel.upper() not in CHANNELS:
        raise SystemExit(f"--channel is one of {' '.join(CHANNELS)}")
    return CHANNELS[args.channel.upper()]


def parse_p3(text) -> tuple[float, ...]:
    values = tuple(float(v) for v in text.split(","))
    if len(values) != 3 or not all(0 <= v <= 1 for v in values):
        raise SystemExit("--p3 needs three linear fractions 0..1, e.g. 1,0,0")
    return values


def series(name: str, args) -> list[dict]:
    if (name == "p3" or name == "one" and args.p3) and args.mode != "pq":
        raise SystemExit("Display P3 patches are a PQ signal: --mode pq")
    if name == "colours":
        return sdr_colours(args.mode, args.window)
    if name == "p3":
        return p3.series(args.window)
    if name == "one" and args.p3:
        return [p3.patch("one", parse_p3(args.p3), args.nits, args.window)]
    if name == "one":
        return [patch("one", nits=args.nits, code=args.code, window=args.window,
                      channels=parse_channels(args))]
    if name == "e1":
        out = []
        for n in E1_LEVELS:
            out += [patch(f"{k}{n}", nits=n, channels=channels_of(k)) for k in E1_PATCHES]
            out += [patch(f"G{n}_others{f:g}", nits=n, channels=(f, 1, f)) for f in E1_OTHERS]
        return out
    if name == "e3":
        return [patch(f"{k}100_w{w}", nits=100, window=w, channels=CHANNELS[k])
                for w in E3_WINDOWS for k in "GW"]
    if name == "check":
        return [patch("black", code=0), patch("check", nits=100)]
    if name == "ramp":
        levels = [0, 0.5, 1, 2, 5, 10, 25, 50, 100, 150, 200, 300, 400, 500, 600, 800, 1000, 1500]
        return [patch(f"grey{n}", nits=n) for n in levels] + [patch("grey10000", nits=10000)]
    if name == "cross":  # run with --mode pq and --mode linear to compare the two routes
        return [patch(f"cross{n}", nits=n) for n in (25, 100, 200, 300, 400, 500, 700)]
    if name == "peak":
        return [patch(f"peak{n}", nits=n, window=w)
                for w in (1, 4, 10, 25, 50, 100) for n in (1000, 10000)]
    if name == "rgb":
        colours = {"R": (1, 0, 0), "G": (0, 1, 0), "B": (0, 0, 1), "W": (1, 1, 1)}
        return [patch(f"{k}{n}", nits=n, channels=c, window=args.window)
                for n in (100, 400, 1000) for k, c in colours.items()]
    if name == "prim":  # per-channel curves: each primary and white at the same 20 levels
        colours = {"R": (1, 0, 0), "G": (0, 1, 0), "B": (0, 0, 1), "W": (1, 1, 1)}
        levels = args.levels or PRIM_LEVELS
        return [patch(f"{k}{n:g}", nits=n, channels=c, window=args.window)
                for n in levels for k, c in colours.items()]
    raise SystemExit(f"unknown series {name}")


def sdr_colours(mode: str, window: float) -> list[dict]:
    """The colours that check an SDR calibration (calibration/sdr/score.py), named by their 8-bit codes."""
    if not mode.startswith("sdr"):
        raise SystemExit("colours are SDR patches: add --mode sdr10. For HDR use the series p3")
    if str(HERE.parent) not in sys.path:
        sys.path.insert(0, str(HERE.parent))
    try:
        from sdr.score import verification_patches
    except ModuleNotFoundError as e:
        raise SystemExit(f"{e.name} is missing: poetry install --with calibration") from None
    out = []
    for rgb in verification_patches():
        top = float(max(rgb))
        channels = tuple(float(v) / top for v in rgb) if top else (1, 1, 1)
        out.append({"label": "-".join(f"{v * 255:.0f}" for v in rgb), "code": top, "window": window, "channels": channels})
    return out


def check_tools(correction: Path | None) -> None:
    """Says what is missing before a window or the meter is opened."""
    if sys.platform != "darwin":
        raise SystemExit("the patch window runs on a Mac only. On Windows or Linux read the colours with another program "
                         "and write them as name,R,G,B,X,Y,Z")
    if not SPOTREAD.is_file():
        raise SystemExit(f"ArgyllCMS's spotread is not at {SPOTREAD}")
    if correction is None:
        return
    ending = correction.suffix.lower()
    if ending not in CORRECTIONS:
        why = {".icc": ". An ICC profile corrects the computer's picture, not the meter", ".edr": ": `oeminst -c FILE.edr` makes one"}
        raise SystemExit(f"-X {correction}: a colorimeter correction is a .ccss or .ccmx file"
                         + why.get(".icc" if ending == ".icm" else ending, ""))
    if not correction.is_file():
        raise SystemExit(f"-X {correction}: no such file")


def side_px(window, screen_px):
    """(width, height) in pixels of a centred window of `window` percent of the area."""
    s = (window / 100) ** 0.5
    return round(screen_px[0] * s), round(screen_px[1] * s)


def e7_geometry(window, screen_px=SCREEN_PX, gap_px=E7_GAP_PX):
    """Where the second patch goes: left of the centred R patch, `gap_px` clear of it, same size.

    Returns centre fractions (cx, cy from the top left, as patch.swift `second` takes them) and the
    clear distance. Exits if the gap is under E7_MIN_CLEAR_PX or the patch would leave the screen.
    """
    w, h = side_px(window, screen_px)
    r_left = (screen_px[0] - w) // 2
    left = r_left - gap_px - w
    if gap_px < E7_MIN_CLEAR_PX:
        raise SystemExit(f"--second-gap-px {gap_px} is under {E7_MIN_CLEAR_PX} px (2.5 zones)")
    if left < 0:
        raise SystemExit(f"e7: a {window:g}% window is {w} px wide, so a second one {gap_px} px "
                         f"from it does not fit on a {screen_px[0]} px screen; use a smaller "
                         f"--window (6.9 % at most for 400 px) or a smaller --second-gap-px")
    return {"cx": (left + w / 2) / screen_px[0], "cy": 0.5, "clear_px": gap_px,
            "zones": gap_px / 160, "w": w, "h": h}


def parse_px(text):
    try:
        w, h = (int(v) for v in text.lower().split("x"))
    except ValueError:
        raise SystemExit(f"resolution must look like 3840x2160, got {text!r}") from None
    return w, h


def session_meta(args, banner=""):
    """The columns that say what the link and the display mode were; "unknown" when not given."""
    found = re.search(r"pixels=(\d+x\d+)", banner or "")
    return {"link_format": args.link_format, "bit_depth": args.bit_depth or "unknown",
            "refresh_hz": f"{args.refresh:g}" if args.refresh else "unknown",
            "resolution": args.resolution or (found.group(1) if found else "unknown")}


HEADER = ["label", "mode", "window_pct", "r", "g", "b", "signal", "requested_nits",
          "phase", "t_start_s", "t_end_s", "X", "Y", "Z", "x", "y", "edr_headroom", "rect",
          "series", "settle_s", "code_r", "code_g", "code_b", "ccss", "fast",
          "link_format", "bit_depth", "refresh_hz", "resolution", "second"]


META_COLUMNS = ("link_format", "bit_depth", "refresh_hz", "resolution")


class Recorder:
    """Takes one reading of the shown patch and writes its CSV row."""

    def __init__(self, writer, handle, meter, patches, args, clock, meta=None):
        self.writer, self.handle, self.meter, self.patches = writer, handle, meter, patches
        self.args, self.clock = args, clock
        self.meta = meta or session_meta(args)

    def read(self, p, phase, shown, settle):
        info = dict(kv.split("=") for kv in self.patches.send("info").split()[1:])
        start = self.clock() - shown
        X, Y, Z, _, x, y = self.meter.read()
        end = self.clock() - shown
        nits = pq_to_nits(p["code"])
        sdr = self.args.mode.startswith("sdr")  # an SDR code stands for no brightness of its own
        asked = f"code {p['code']:.3f}" if sdr else f"{nits:8.2f}"
        rgb = [signal_of(p, self.args.mode) * c for c in p["channels"]]
        self.writer.writerow([p["label"], self.args.mode, p["window"], *p["channels"],
                              f"{p['code']:.6f}", "" if sdr else f"{nits:.3f}", phase, f"{start:.2f}", f"{end:.2f}",
                              X, Y, Z, x, y, info["headroom"], info["rect"], self.args.series,
                              settle, *(f"{v:.6f}" for v in rgb), self.args.ccss or "",
                              int(self.args.fast), *(self.meta[k] for k in META_COLUMNS),
                              p.get("second", "")])
        self.handle.flush()
        print(f"{p['label']:>14} {p['window']:>4}% {phase:9} t={start:5.2f}-{end:5.2f}s "
              f"req {asked}  Y {Y:9.3f}  x {x:.4f} y {y:.4f}  edr {info['headroom']}",
              flush=True)
        if Y > self.args.max_nits:
            raise RuntimeError(f"a reading above {self.args.max_nits:g} cd/m2, stopping (--max-nits for a brighter monitor)")


def signal_of(p, mode):
    # linear mode: 1.0 is SDR white, so the signal is nits / 100 (nominal).
    return p["code"] if mode != "linear" else pq_to_nits(p["code"]) / 100


def show(patches, p, mode):
    rgb = [signal_of(p, mode) * c for c in p["channels"]]
    patches.send(f"show {rgb[0]} {rgb[1]} {rgb[2]} {p['window']}")


def run_series(steps, args, rec, patches, clock, sleep, settle):
    for p in steps:
        patches.send("black")
        sleep(args.gap)
        show(patches, p, args.mode)
        shown = clock()
        for phase in ("immediate", "settled"):
            if phase == "settled":
                sleep(max(0, settle - (clock() - shown)))
            rec.read(p, phase, shown, settle)
        patches.send("black")


def run_e2(args, rec, patches, clock, sleep, settle):
    """White held, then G with no black in between, then white again.

    Per level: W is held `--hold` s and read once (pre_W); G is shown directly and read back to
    back for `--watch` s (to_G; each row has its own start and end, so a reading is as early as the
    meter allows, not at a fixed 0.25 s); the hold continues to `--hold` s and G is read (G_settled);
    then W is shown directly and treated the same (to_W, W_settled). All times are from the switch.
    """
    mode = args.mode
    for n in args.levels or E2_LEVELS:
        w = patch(f"W{n:g}", nits=n, channels=CHANNELS["W"])
        g = patch(f"G{n:g}", nits=n, channels=CHANNELS["G"])
        patches.send("black")
        sleep(args.gap)
        show(patches, w, mode)
        shown = clock()
        sleep(max(0, args.hold - (clock() - shown)))
        rec.read(w, "pre_W", shown, settle)
        for target, fast_phase, slow_phase in ((g, "to_G", "G_settled"), (w, "to_W", "W_settled")):
            show(patches, target, mode)
            shown = clock()
            while clock() - shown < args.watch:
                rec.read(target, fast_phase, shown, settle)
            sleep(max(0, args.hold - (clock() - shown)))
            rec.read(target, slow_phase, shown, settle)
        patches.send("black")


def run_e7(args, rec, patches, clock, sleep, settle):
    """R patch alone, then with a white patch far away, then alone again (read the R patch only).

    Per level: black; R shown alone; `immediate` and `settled` reads; then `--cycles` times the
    second patch is switched on (same size, same code, white, `--second-gap-px` clear of R) and
    read the same way, and switched off and read. Phases are named `alone0`, `withW1`, `alone1`,
    ... each with an `_immediate` and a `_settled` read. The second patch is a `second` command to
    patch.swift; its geometry comes from e7_geometry. A global limiter or statistic moves R when
    the far patch toggles; a local backlight zone or pixel stage does not.
    """
    mode = args.mode
    geo = e7_geometry(args.window, args.screen_px, args.second_gap_px)
    states = ["alone0"]
    for k in range(1, args.cycles + 1):
        states += [f"withW{k}", f"alone{k}"]
    for n in args.levels or E7_LEVELS:
        r = patch(f"R{n:g}", nits=n, window=args.window, channels=CHANNELS["R"])
        w = [signal_of(r, mode) * c for c in CHANNELS["W"]]
        tag = f"W@{geo['cx']:.4f},{geo['cy']:g}x{args.window:g}%"
        patches.send("black")
        sleep(args.gap)
        show(patches, r, mode)
        for state in states:
            on = state.startswith("withW")
            if state != "alone0":
                patches.send(f"second {w[0]} {w[1]} {w[2]} {args.window:g} {geo['cx']:.6f} "
                             f"{geo['cy']:g}" if on else "second off")
            shown = clock()
            for phase in ("immediate", "settled"):
                if phase == "settled":
                    sleep(max(0, settle - (clock() - shown)))
                rec.read(dict(r, second=tag if on else ""), f"{state}_{phase}", shown, settle)
        patches.send("black")


READ_S = 0.3  # a bright patch is read in 0.2 to 0.4 s; dark ones take up to 6.5 s


def describe(steps, args, settle) -> None:
    """Prints what --execute would show, in order, and the estimated time. Opens nothing."""
    print(f"series {args.series}, screen {args.screen}, mode {args.mode}, gap {args.gap:g} s, settle {settle:g} s"
          + (", fast meter" if args.fast else ""))
    meta = session_meta(args)
    print("  session metadata: " + ", ".join(f"{k} {v}" for k, v in meta.items())
          + ("  (pass --link-format; the CSV cannot tell otherwise)"
             if meta["link_format"] == "unknown" else ""))
    if args.series == "e7":
        levels = args.levels or E7_LEVELS
        geo = e7_geometry(args.window, args.screen_px, args.second_gap_px)
        print(f"  e7: R patch {args.window:g}% window ({geo['w']}x{geo['h']} px, centred), second "
              f"white patch the same size and code centred at x {geo['cx']:.4f}, y {geo['cy']:g} of "
              f"the screen, {geo['clear_px']} px clear ({geo['zones']:.1f} zones); meter on the "
              f"R patch (screen centre) only")
        for n in levels:
            print(f"  e7 level {n:g} nits: R{n:g} alone, then {args.cycles} x (R with W on, R with "
                  f"W off); each state read immediately and after {settle:g} s")
        seconds = len(levels) * (args.gap + (1 + 2 * args.cycles) * (settle + READ_S))
        count = f"{len(levels)} levels, {len(levels) * (1 + 2 * args.cycles)} states x 2 readings"
    elif args.series == "e2":
        levels = args.levels or E2_LEVELS
        for n in levels:
            print(f"  e2 level {n:g} nits: W{n:g} held {args.hold:g} s (read pre_W), then G{n:g} "
                  f"shown directly and read back to back for {args.watch:g} s (to_G) and once at "
                  f"{args.hold:g} s (G_settled), then W{n:g} the same (to_W, W_settled); black "
                  f"before and after")
        seconds = len(levels) * (args.gap + 3 * args.hold)
        count = f"{len(levels)} levels"
    else:
        for p in steps:
            rgb = [signal_of(p, args.mode) * c for c in p["channels"]]
            sdr = args.mode.startswith("sdr")
            print(f"  {p['label']:>14}  window {p['window']:g}%  channels "
                  f"{','.join(f'{c:g}' for c in p['channels'])}  {'' if sdr else 'PQ '}code {p['code']:.4f}  "
                  f"signal {' '.join(f'{v:.4f}' for v in rgb)}"
                  + ("" if sdr else f"  (~{pq_to_nits(p['code']):.1f} nits requested)"))
        seconds = len(steps) * (args.gap + settle + READ_S)
        count = f"{len(steps)} patches, 2 readings each"
    print(f"{count}, about {seconds / 60:.1f} min of meter time at {READ_S:g} s per bright read "
          f"(dark patches read for up to 6.5 s); plus start-up. Dry run: nothing was opened. "
          f"Add --execute.")


def main(argv=None, open_patches=None, open_meter=None, clock=time.time, sleep=time.sleep,
         results=RESULTS):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("series", choices=SERIES)
    parser.add_argument("-X", "--ccss", "--correction", type=Path, metavar="FILE",
                        help="colorimeter correction, .ccss or .ccmx (needed with --execute)")
    parser.add_argument("--no-correction", action="store_true",
                        help="read without one: the colours are then less sure")
    parser.add_argument("--execute", action="store_true",
                        help="really start the patch window and the meter (default: dry run)")
    parser.add_argument("--mode", default="pq", choices=["pq", "linear", "sdr", "sdr10"],
                        help="pq: HDR. sdr10: SDR with the Mac's video table made straight, so that the monitor alone is "
                             "read. sdr: SDR through that table, which a profile can bend")
    parser.add_argument("--screen", default=SCREEN, metavar="NAME",
                        help=f"the monitor to draw on: a part of the name macOS shows for it ({SCREEN})")
    parser.add_argument("--nits", type=float, default=100)
    parser.add_argument("--code", type=float)
    parser.add_argument("--window", type=float, default=None,
                        help="window size, percent of the screen area (10; 4 for e7)")
    parser.add_argument("--channel", default="W", help="one: R G B C M Y or W (default)")
    parser.add_argument("--channels", help="one: R,G,B fractions of the code, e.g. 0.1,1,0.1")
    parser.add_argument("--p3", help="one: linear Display P3 R,G,B at a white level of --nits")
    parser.add_argument("--settle", type=float, default=None,
                        help="s before the settled reading (3; 6 for e1, e2, e3)")
    parser.add_argument("--gap", type=float, default=2.0, help="black time between patches, s")
    parser.add_argument("--fast", action="store_true",
                        help="spotread -Y A: non-adaptive integration, shorter reads, less "
                             "accurate when dark")
    parser.add_argument("--hold", type=float, default=10.0, help="e2: s each patch is held")
    parser.add_argument("--watch", type=float, default=6.0,
                        help="e2: s of back-to-back reads after each switch")
    parser.add_argument("--levels", type=lambda t: [float(v) for v in t.split(",")],
                        help="e2: requested nits, default 100,400; e7: default 100")
    parser.add_argument("--cycles", type=int, default=1,
                        help="e7: times the second patch is switched on and off")
    parser.add_argument("--second-gap-px", type=int, default=E7_GAP_PX,
                        help=f"e7: clear pixels between the R patch and the white one "
                             f"(at least {E7_MIN_CLEAR_PX})")
    parser.add_argument("--screen-px", type=parse_px, default=SCREEN_PX,
                        help="e7: screen size in pixels, WxH (3840x2160)")
    parser.add_argument("--max-nits", type=float, default=ABORT_NITS,
                        help=f"stop at a reading above this ({ABORT_NITS})")
    parser.add_argument("--link-format", choices=LINK_FORMATS, default="unknown",
                        help="what macOS sends over the link; recorded in every CSV row")
    parser.add_argument("--bit-depth", help="link bit depth, e.g. 8 or 10; recorded")
    parser.add_argument("--refresh", type=float, help="refresh rate in Hz; recorded")
    parser.add_argument("--resolution", help="WxH of the mode (default: from the patch window)")
    args = parser.parse_args(argv)
    settle = args.settle if args.settle is not None else (6.0 if args.series in ("e1", "e2", "e3", "e7")
                                                          else 3.0)
    if args.window is None:
        args.window = E7_WINDOW if args.series == "e7" else 10.0
    if args.resolution:
        parse_px(args.resolution)
    steps = [] if args.series in ("e2", "e7") else series(args.series, args)
    if not args.execute:
        describe(steps, args, settle)
        return None
    if args.ccss and args.no_correction:
        parser.error("-X and --no-correction exclude each other")
    if args.ccss is None and not args.no_correction:
        parser.error("--execute needs -X FILE, a .ccss or .ccmx for this kind of screen, or --no-correction")
    if open_meter is None:
        check_tools(args.ccss)

    results.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    path = results / f"{stamp}_{args.series}_{args.mode}.csv"
    patches = meter = None
    awake = subprocess.Popen(["caffeinate", "-d"])
    try:
        patches = (open_patches or (lambda: Patches(args.mode, args.screen)))()
        print(getattr(patches, "banner", ""))
        meter = (open_meter or (lambda: Spotread(args.ccss, args.fast)))()
        with path.open("w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(HEADER)
            rec = Recorder(writer, handle, meter, patches, args, clock,
                           session_meta(args, getattr(patches, "banner", "")))
            if args.series == "e7":
                run_e7(args, rec, patches, clock, sleep, settle)
            elif args.series == "e2":
                run_e2(args, rec, patches, clock, sleep, settle)
            else:
                run_series(steps, args, rec, patches, clock, sleep, settle)
    finally:
        if patches:
            patches.close()
        if meter:
            meter.close()
        awake.terminate()
    print(path)
    return path


if __name__ == "__main__":
    main()
