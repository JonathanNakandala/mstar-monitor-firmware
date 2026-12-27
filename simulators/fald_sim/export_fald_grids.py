"""Golden vectors for other zone grids, for the Rust `fald-core` / `fald-sim` crates.

    PYTHONPATH=simulators python -m fald_sim.export_fald_grids [--out FILE]

Writes `emulator-rs/crates/fald-sim/vectors/grids.tsv`: per case the zone statistics, the duty, the luminance on a
stride-16 grid and the still metrics, all from the Python model without curve tables. Deterministic.
"""

import argparse
from pathlib import Path

from . import patterns, profiles
from .algorithm import Dimmer, block_stats
from .core import identity_firmware
from .layout import Layout
from .metrics import Frame, render, still_metrics
from .optics import Optics
from .vector_writer import Writer

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "emulator-rs/crates/fald-sim/vectors/grids.tsv"
STRIDE = 16
GRIDS = ((1, 1), (8, 1), (7, 5), (24, 16), (32, 18), (64, 36))
STILLS = ("window1", "subtitle", "midgrey_spot")


def cases():
    for cols, rows in GRIDS:
        for still in STILLS:
            name = "ktc-gp27u" if (cols, rows) == (32, 18) else "dell-up2718q"
            yield f"{cols}x{rows}_{still}", name, Layout(cols, rows), still


def export() -> Writer:
    w = Writer()
    w.text("meta", "stride", str(STRIDE))
    for case, name, layout, still in cases():
        profile = profiles.load(name, layout=layout)
        code = patterns.STILLS[still]()
        avg, peak = block_stats(code, layout)
        duty = Dimmer(identity_firmware(), profile.params, layout=layout).steady(Frame(code, layout))[0]
        frame = Frame(code, layout)
        lum = render(frame, duty, Optics())[0]
        w.text(case, "profile", name)
        w.text(case, "grid", f"{layout.cols} {layout.rows}")
        w.text(case, "still", still)
        w.put(case, "avg", avg)
        w.put(case, "peak", peak)
        w.put(case, "duty", duty)
        w.text(case, "lum", " ".join("%.9g" % v for v in lum[::STRIDE, ::STRIDE].ravel()))
        m = still_metrics(frame, duty, Optics())
        w.text(case, "metrics", " ".join(f"{k}={v!r}" for k, v in m.items()))
    return w


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog="example: PYTHONPATH=simulators python -m fald_sim.export_fald_grids")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    export().save(args.out)
    print(f"wrote {args.out} ({args.out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
