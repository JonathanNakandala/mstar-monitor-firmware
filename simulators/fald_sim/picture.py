"""Simulate local dimming on your own picture, or on a built-in one.

Writes what the screen would show (simulated), the ideal picture, the backlight, the zone levels, the scores and a
comparison sheet. `--compare` puts a second grid, profile or mode beside the first. Offline; nothing here talks to a
monitor. The light is modelled, not measured: see `README.md` beside this file.
"""

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

from . import pictures, profiles
from .layout import Layout
from .picture_run import Variant, frames_of, simulate, write

EXAMPLES = """examples (run from the repository root, with PYTHONPATH=simulators):
  python -m fald_sim.picture --image photo.jpg --zones 32x18 --peak 1000 --out out/photo
  python -m fald_sim.picture --image hdr.png --transfer pq --profile ktc-gp27u --out out/hdr
  python -m fald_sim.picture --scene still_subtitle --compare zones=64x36 --out out/compare
  python -m fald_sim.picture --image frames/ --hold 6 --compare mode=vivid --out out/fade
"""
COMPARE_KEYS = ("profile", "zones", "mode", "up", "down", "blend", "power-limit", "sigma", "sigma-px", "peak",
                "contrast")


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python -m fald_sim.picture", description=__doc__, epilog=EXAMPLES,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--image", help="PNG or JPEG, or a folder / 'name_*.png' of numbered pictures (a sequence)")
    what.add_argument("--scene", help="built-in: still_NAME or vid_NAME (--list-scenes)")
    what.add_argument("--list-scenes", action="store_true", help="print the built-in scenes and stop")
    ap.add_argument("--out", type=Path, help="folder for the results")
    read = ap.add_argument_group("how the picture is read")
    read.add_argument("--transfer", choices=("srgb", "pq"), default="srgb",
                      help="srgb = ordinary SDR (default); pq = HDR, BT.2020 PQ, 16-bit PNG")
    read.add_argument("--white", type=float, default=pictures.SDR_WHITE,
                      help="brightness of SDR white in cd/m2 (default %(default)g, ITU-R BT.2408)")
    read.add_argument("--fit", choices=("fit", "fill"), default="fit",
                      help="fit = whole picture with black bars (default); fill = cover the screen and crop")
    read.add_argument("--ignore-profile", action="store_true",
                      help="read the numbers as they are although the file's colour information is not handled")
    read.add_argument("--hold", type=int, default=1,
                      help="sequence: updates each picture stays, at 60 a second (default %(default)s)")
    mon = ap.add_argument_group("the monitor")
    mon.add_argument("--profile", default=profiles.DEFAULT, help=f"{', '.join(profiles.names())} (default %(default)s)")
    mon.add_argument("--zones", help="ACROSSxDOWN, such as 32x18, 64x36, 8x1 (default: the profile's)")
    mon.add_argument("--mode", default="normal", help="normal (default) or vivid")
    mon.add_argument("--up", type=int, help="share of the old level kept while rising, of 256 (lower is faster)")
    mon.add_argument("--down", type=int, help="the same while falling")
    mon.add_argument("--blend", type=int, choices=range(9), help="zone level: 0 = average pixel .. 8 = brightest")
    mon.add_argument("--power-limit", type=float,
                     help="total backlight as a share of all zones full, 1 = no limit (default: the profile's, "
                          "about 0.31)")
    mon.add_argument("--firmware", type=Path, help="decompressed Dell application, for Dell's curve tables; 'none' = no curves")
    light = ap.add_argument_group("optics (all assumed)")
    spread = light.add_mutually_exclusive_group()
    spread.add_argument("--sigma", type=float, help="light spread of one zone, in zone sizes (default 0.6)")
    spread.add_argument("--sigma-px", type=float, help="the same in pixels of a 3840 x 2160 screen")
    light.add_argument("--tail-weight", type=float, help="share of light in the wide part (default 0.15)")
    light.add_argument("--tail-sigma", type=float, help="width of the wide part, zone sizes (default 1.5)")
    light.add_argument("--peak", type=float, help="brightest white in cd/m2 (default 1200)")
    light.add_argument("--contrast", type=float, help="LCD contrast without dimming (default 1000)")
    ap.add_argument("--compare", metavar="KEY=VALUE[,..]",
                    help=f"a second setting beside the first; keys: {', '.join(COMPARE_KEYS)}")
    return ap


def variant(args) -> Variant:
    """The monitor the options describe."""
    layout = Layout.parse(args.zones) if args.zones else None
    profile = profiles.load(args.profile, args.mode, layout)
    changes = {k: getattr(args, k) for k in ("up", "down", "blend") if getattr(args, k) is not None}
    for key in ("up", "down"):
        if not 0 <= changes.get(key, 0) <= 255:
            raise ValueError(f"--{key} is 0 to 255")
    profile = replace(profile, params=replace(profile.params, **changes))
    if args.power_limit is not None:
        profile = profiles.with_power_limit(profile, args.power_limit)
    optics = profile.optics
    over = {k: getattr(args, k) for k in ("sigma", "tail_weight", "tail_sigma", "peak", "contrast")
            if getattr(args, k) is not None}
    if args.sigma_px is not None:  # the wide part keeps its ratio to the core
        over["sigma"] = args.sigma_px / profile.layout.pitch
        over.setdefault("tail_sigma", optics.tail_sigma * over["sigma"] / optics.sigma)
    optics = replace(optics, **over)
    bad = [k for k in ("sigma", "tail_sigma", "peak") if not getattr(optics, k) > 0]
    if bad or not optics.contrast >= 1 or not 0 <= optics.tail_weight <= 1:
        raise ValueError("--sigma, --tail-sigma and --peak are above 0, --contrast at least 1, --tail-weight 0 to 1")
    grid = "" if str(profile.layout) in profile.title else f", {profile.layout} zones"
    label = f"{profile.title}{grid}, {args.mode}"
    extra = [f"{k} {v}" for k, v in changes.items()]
    return Variant(", ".join([label, *extra]), profile, optics)


def compare_args(args, text: str):
    """A copy of `args` with the `--compare` settings applied."""
    other = argparse.Namespace(**vars(args))
    for part in text.split(","):
        key, sep, value = part.strip().partition("=")
        if not sep or key not in COMPARE_KEYS:
            raise ValueError(f"--compare takes KEY=VALUE with keys {', '.join(COMPARE_KEYS)}; got {part!r}")
        name = key.replace("-", "_")
        if name == "sigma":
            other.sigma_px = None
        if name == "sigma_px":
            other.sigma = None
        kind = {"profile": str, "zones": str, "mode": str, "up": int, "down": int, "blend": int}.get(name, float)
        setattr(other, name, kind(value))
    if "profile=" in text and "zones=" not in text:
        other.zones = None  # a profile brings its own grid
    return other


def main(argv=None) -> int:
    ap = parser()
    args = ap.parse_args(argv)
    try:
        if args.list_scenes:
            from .picture_run import scene_names

            print("\n".join(scene_names()))
            return 0
        if args.out is None:
            ap.error("--out is required")
        if not 1 <= args.hold <= 600:
            raise ValueError("--hold is 1 to 600")
        variants = [variant(args)]
        if args.compare:
            variants.append(variant(compare_args(args, args.compare)))
        source = frames_of(args)
        results = [simulate(source, v, args) for v in variants]
        report = write(args.out, source, results)
    except (ValueError, OSError) as exc:  # PictureError is a ValueError
        print(f"fald_sim.picture: {exc}", file=sys.stderr)
        return 1
    print(report["text"])
    (args.out / "scores.json").write_text(json.dumps(report["json"], indent=1) + "\n")
    print(f"files are in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
