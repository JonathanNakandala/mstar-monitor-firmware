#!/usr/bin/env python3
"""The same 12 HDR patches drawn three ways on the Mac, read with the colorimeter.

pq      patch.swift, 10-bit PQ Metal layer (the method all earlier readings used)
linear  patch.swift, float extended linear BT.2020 (macOS does the PQ encoding)
video   patch_video.swift, 10-bit Y'CbCr through AVSampleBufferDisplayLayer

`--set mixes --methods pq` reads other patches: full BT.2020 yellow, magenta and cyan, the primaries low
down, and mixes that no fit used.

Dry run by default: it prints the plan and opens nothing. `--execute -X meter.ccss` draws on the
Dell and reads the meter. Sends nothing to the monitor and changes no settings.
What came out is in docs/tools/calibration-on-a-mac.md.
"""

import argparse
import csv
import datetime as dt
import subprocess
import time

import measure
from pq import nits_to_pq, pq_to_nits, quantise

METHODS = ("pq", "linear", "video")
WINDOW = 10
# label, requested nits for red, green, blue
PATCHES = (("W50", 50, 50, 50), ("W100", 100, 100, 100), ("R100", 100, 0, 0),
           ("G100", 0, 100, 0), ("B100", 0, 0, 100), ("W200", 200, 200, 200),
           ("W400", 400, 400, 400), ("R200", 200, 0, 0), ("G200", 0, 200, 0),
           ("B200", 0, 0, 200), ("R200+G50", 200, 50, 0), ("R400+G50", 400, 50, 0))

MIXES = (("W200", 200, 200, 200),  # the state check: 138 in Reference with the backlight steady
         ("Y200", 200, 200, 0), ("M200", 200, 0, 200), ("C200", 0, 200, 200),
         ("Y100", 100, 100, 0), ("M100", 100, 0, 100), ("C100", 0, 100, 100),
         ("R25", 25, 0, 0), ("G25", 0, 25, 0), ("B25", 0, 0, 25),
         ("Y25", 25, 25, 0), ("M25", 25, 0, 25), ("C25", 0, 25, 25),
         ("mix1", 100, 50, 50), ("mix2", 50, 100, 50), ("mix3", 50, 50, 100),
         ("mix4", 100, 100, 25), ("mix5", 25, 100, 100), ("mix6", 100, 25, 100),
         ("mix7", 50, 25, 10), ("mix8", 10, 50, 25), ("mix9", 25, 10, 50))
SETS = {"source": PATCHES, "mixes": MIXES}


def signals(method, nits):
    """What `show` takes: PQ signal, or for linear the same luminance with 1.0 = 100 nits."""
    codes = [quantise(nits_to_pq(n)) for n in nits]
    return [pq_to_nits(c) / 100 for c in codes] if method == "linear" else codes


class VideoPatches(measure.Patches):
    def __init__(self):
        binary = measure.HERE / "build/patch_video"
        source = measure.HERE / "patch_video.swift"
        if not binary.exists() or binary.stat().st_mtime < source.stat().st_mtime:
            binary.parent.mkdir(exist_ok=True)
            subprocess.run(["swiftc", "-O", str(source), "-o", str(binary)], check=True)
        self.process = subprocess.Popen([str(binary), "pq"], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, text=True)
        self.banner = self._reply("ready")


def summary(y):
    """{label: Y} of one method -> the three numbers that decide."""
    return {"sum/W 100": (y["R100"] + y["G100"] + y["B100"]) / y["W100"],
            "sum/W 200": (y["R200"] + y["G200"] + y["B200"]) / y["W200"],
            "R400+G50 / R200+G50": y["R400+G50"] / y["R200+G50"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-X", "--ccss")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--methods", default=",".join(METHODS))
    parser.add_argument("--set", choices=SETS, default="source")
    parser.add_argument("--settle", type=float, default=3.0)
    args = parser.parse_args(argv)
    methods = args.methods.split(",")
    patches_wanted = SETS[args.set]
    if not set(methods) <= set(METHODS):
        parser.error(f"--methods is from {','.join(METHODS)}")
    if not args.execute:
        print(f"DRY RUN: nothing opened. {len(patches_wanted)} patches x {len(methods)} methods, "
              f"{WINDOW} % window, about "
              f"{len(patches_wanted) * len(methods) * (args.settle + 2) / 60:.0f} min")
        for label, *nits in patches_wanted:
            print(f"  {label:>9}  " + "  ".join(
                f"{m} " + "/".join(f"{v:.4f}" for v in signals(m, nits)) for m in methods))
        return 0
    if not args.ccss:
        parser.error("--execute needs -X meter.ccss")
    measure.RESULTS.mkdir(parents=True, exist_ok=True)
    path = measure.RESULTS / f"{dt.datetime.now():%Y%m%d-%H%M%S}_{args.set}_test.csv"
    awake = subprocess.Popen(["caffeinate", "-d"])
    meter = None
    try:
        meter = measure.Spotread(args.ccss)
        with path.open("w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["method", "label", "r_nits", "g_nits", "b_nits", "X", "Y", "Z",
                             "x", "y", "edr_headroom", "rect", "ccss"])
            for method in methods:
                patches = VideoPatches() if method == "video" else measure.Patches(method)
                luminance = {}
                try:
                    for label, *nits in patches_wanted:
                        patches.send("black")
                        time.sleep(0.5)
                        r, g, b = signals(method, nits)
                        patches.send(f"show {r} {g} {b} {WINDOW}")
                        time.sleep(args.settle)
                        info = dict(kv.split("=") for kv in patches.send("info").split()[1:])
                        X, Y, Z, _, x, y = meter.read()
                        if Y > measure.ABORT_NITS:
                            raise RuntimeError("reading far above specification, stopping")
                        luminance[label] = Y
                        writer.writerow([method, label, *nits, X, Y, Z, x, y, info["headroom"],
                                         info["rect"], args.ccss])
                        handle.flush()
                        print(f"{method:>6} {label:>9}  Y {Y:8.2f}  x {x:.4f} y {y:.4f}  "
                              f"edr {info['headroom']}", flush=True)
                finally:
                    patches.close()
                if args.set == "source":
                    print(method, {k: round(v, 3) for k, v in summary(luminance).items()})
    finally:
        if meter:
            meter.close()
        awake.terminate()
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
