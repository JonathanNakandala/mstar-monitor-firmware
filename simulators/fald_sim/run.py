"""`poetry run python -m fald_sim.run` with `PYTHONPATH=simulators`, from the repository root.

Writes tables and images to out/fald_sim/.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import firmware, images, metrics, patterns
from .optics import Optics
from .variants import MODEL, build

OUT = firmware.ROOT / "out/fald_sim"

SWEEP = {
    "default": Optics(),
    "narrow-psf": Optics(sigma=0.35, tail_weight=0.05),
    "wide-psf": Optics(sigma=0.9, tail_weight=0.3),
    "contrast700": Optics(contrast=700),
    "contrast1500": Optics(contrast=1500),
    "ambient0.3": Optics(ambient=0.3),
}
BLACK_PATTERNS = ["dot100", "window1", "subtitle", "starfield"]  # mostly black around
SMALL = ["dot20", "dot100", "subtitle", "starfield"]


def evaluate(variants, fw, optics, stills, moving, latency=1) -> dict:
    rows = {}
    for v in variants:
        make = v.dimmer(fw)
        per = {}
        for name, original in stills.items():
            frame = v.host(original, make) if v.host else original
            per[name] = metrics.still_metrics(frame, make().steady(frame)[0], optics, v.comp,
                                              original)

        def mean(key, names):
            return float(np.mean([per[n][key] for n in names if key in per[n]]))

        row = {
            "halo_nits": mean("halo_max_nits", BLACK_PATTERNS),
            "halo_radius_px": mean("halo_radius_px", BLACK_PATTERNS),
            "glow_area": mean("glow_area", BLACK_PATTERNS),
            "small_highlight_nits": mean("highlight_nits", SMALL),
            "window10_nits": per["window10"]["highlight_nits"],
            "pq_error": mean("pq_error", list(per)),
            "power": mean("power", list(per)),
            "clipped": mean("clipped", list(per)),
        }
        row |= metrics.step_metrics(make, optics, latency)
        if v.params.strength == 0:
            row["rise90_ms"] = row["fall10_ms"] = 0.0  # the backlight never changes
        row |= metrics.moving_metrics(make, optics, moving, latency, v.comp, host=v.host)
        row["halo_per_1000"] = 1000 * per["dot100"]["halo_max_nits"] / per["dot100"][
            "highlight_nits"]
        row["flicker"] = metrics.flicker_metric(make, optics, latency, v.comp, host=v.host)
        rows[v.name] = {"kind": v.kind, "apply": v.apply, **row, "stills": per}
    return rows


COLUMNS = [
    ("halo_nits", "halo cd/m2", "{:.2f}"),
    ("halo_per_1000", "halo per 1000 cd/m2", "{:.2f}"),
    ("halo_radius_px", "radius px", "{:.0f}"),
    ("glow_area", "glow area", "{:.1%}"),
    ("small_highlight_nits", "small hl cd/m2", "{:.0f}"),
    ("window10_nits", "10% win", "{:.0f}"),
    ("pq_error", "PQ err", "{:.1f}"),
    ("rise90_ms", "rise90 ms", "{:.0f}"),
    ("fall10_ms", "fall10 ms", "{:.0f}"),
    ("moving_vs_still", "moving/still", "{:.0%}"),
    ("pumping", "pumping", "{:.0%}"),
    ("max_frame_jump", "max jump", "{:.0%}"),
    ("trail_nits", "trail cd/m2", "{:.2f}"),
    ("flicker", "flicker", "{:.0%}"),
    ("power", "power", "{:.1%}"),
    ("clipped", "clipped", "{:.0%}"),
]


def table(rows) -> str:
    lines = ["| variant | " + " | ".join(c[1] for c in COLUMNS) + " |",
             "|---" * (len(COLUMNS) + 1) + "|"]
    for name, row in rows.items():
        lines.append(f"| {name} | " + " | ".join(f.format(row[k]) for k, _, f in COLUMNS) + " |")
    return "\n".join(lines)


LATENCY_PICKS = ("stock-normal", "stock-vivid", "up192-down230", "up128-down200",
                 "per-zone-20/54", "vivid-up128-down200", "fast-cover+comp")


def job(spec) -> tuple:
    """One table: (name, optics, latency, variant names or None). Runs in its own process."""
    name, optics, latency, picked = spec
    fw = firmware.load()
    variants = [v for v in build() if picked is None or v.name in picked]
    stills = {k: metrics.Frame(f()) for k, f in patterns.STILLS.items()}
    return name, evaluate(variants, fw, optics, stills, metrics.moving_frames(), latency)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true", help="default optics only")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    sweep = {"default": SWEEP["default"]} if args.quick else SWEEP
    specs = [(name, optics, 1, None) for name, optics in sweep.items()]
    if not args.quick:
        specs += [(f"latency{n}", MODEL, n, LATENCY_PICKS) for n in (0, 3)]
    results = {}
    with ProcessPoolExecutor(args.jobs) as pool:
        for name, rows in pool.map(job, specs):
            results[name] = rows
            print(f"\n## {name}\n{table(rows)}", flush=True)
            (OUT / "metrics.json").write_text(json.dumps(results, indent=1))
            (OUT / "tables.md").write_text(
                "\n".join(f"## {k}\n\n{table(r)}\n" for k, r in results.items()))

    fw = firmware.load()
    named = {v.name: v for v in build()}
    show = [named[n] for n in ("stock-normal", "stock-vivid", "sdr-uniform", "comp-psf",
                               "comp-vivid", "psf-cover+comp", "psf-optimise+comp",
                               "host-precomp")]
    for pattern in ("dot100", "subtitle", "starfield", "midgrey_spot", "window10"):
        frame = metrics.Frame(patterns.STILLS[pattern]())
        images.comparison(frame, show, fw, MODEL, OUT / f"{pattern}.png")


if __name__ == "__main__":
    main()
