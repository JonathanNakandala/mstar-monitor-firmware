"""Golden vectors for the Rust `fald-sim` crate (optics, luminance maps, still metrics, video drivers).

    PYTHONPATH=simulators poetry run python -m fald_sim.export_fald_optics [--out DIR]

Writes `emulator-rs/crates/fald-sim/vectors/optics.tsv`. One line per field `case<TAB>field<TAB>tokens`.
Curve tables are synthetic (see export_fald_vectors); no firmware bytes. Luminance maps are written on a
stride-4 grid (108 x 192) as float32 with 9 significant digits; the full-map facts (sums, mask counts,
distance transform) are written exactly. Deterministic: a re-run gives identical bytes.
"""

import argparse
from itertools import islice
from pathlib import Path

import numpy as np

from . import optics as O
from . import patterns, video
from .algorithm import Dimmer, Params
from .export_fald_vectors import fw as synthetic_fw
from .metrics import Frame, render, still_metrics
from .optics import Optics
from .vector_writer import Writer

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "emulator-rs/crates/fald-sim/vectors/optics.tsv"
STRIDE = 4
STRIDE2 = 8  # for the secondary maps (target, light, video luminance)
PARAMS = Params(input_curve=1, output_curve=3)  # synthetic tables A and A: gamma-like, monotonic
WRONG = Optics(sigma=0.3, tail_weight=0.05, tail_sigma=1.0)

# case -> (still name, optics, comp, max_gain); comp is None, "zones" or an Optics
CASES = {
    "dot20": ("dot20", Optics(), None, np.inf),
    "window10": ("window10", Optics(), None, np.inf),
    "subtitle": ("subtitle", Optics(), None, np.inf),
    "midgrey_spot": ("midgrey_spot", Optics(), None, np.inf),
    "starfield": ("starfield", Optics(), None, np.inf),
    "dot100_zones": ("dot100", Optics(), "zones", np.inf),
    "midgrey_model": ("midgrey_spot", Optics(), Optics(), 4.0),
    "subtitle_wrong": ("subtitle_dark", Optics(sigma=0.9, ambient=0.3), WRONG, np.inf),
    "window1_ambient": ("window1", Optics(contrast=3000.0, gamma=2.4, peak=800.0, ambient=0.5), None, np.inf),
}


def fmt(a: np.ndarray) -> str:
    return " ".join("%.9g" % v for v in np.asarray(a, np.float32).ravel())


def optics_text(o: Optics) -> str:
    return " ".join(f"{k}={getattr(o, k)!r}" for k in
                    ("sigma", "tail_weight", "tail_sigma", "contrast", "gamma", "peak", "ambient"))


def put_float(w: Writer, case: str, field: str, a) -> None:
    w.text(case, field, fmt(a))


def export_case(w: Writer, case: str, spec: tuple) -> None:
    still, optics, comp, max_gain = spec
    frame = Frame(patterns.STILLS[still]())
    duty = Dimmer(synthetic_fw(), PARAMS).steady(frame)[0]
    lum, clipped = render(frame, duty, optics, comp, max_gain)
    m = still_metrics(frame, duty, optics, comp, None, max_gain)
    w.text(case, "still", still)
    w.text(case, "optics", optics_text(optics))
    comp_text = "none" if comp is None else "zones" if comp == "zones" else "model " + optics_text(comp)
    w.text(case, "comp", comp_text)
    w.text(case, "max_gain", repr(float(max_gain)))
    w.put(case, "duty", duty)
    put_float(w, case, "lum", lum[::STRIDE, ::STRIDE])
    w.put(case, "lum_sum", np.float64(lum.astype(np.float64).sum()))
    w.put(case, "clipped", np.float64(clipped))
    w.put(case, "black_count", int(frame.black.sum()))
    w.put(case, "top_count", int(frame.top.sum()))
    dist = frame.distance
    w.put(case, "distance_sum", int(dist.sum()))
    w.put(case, "distance_max_black", int(dist[frame.black].max()) if frame.black.any() else -1)
    w.text(case, "metrics", " ".join(f"{k}={v!r}" for k, v in m.items()))
    put_float(w, case, "target", frame.target(optics)[::STRIDE2, ::STRIDE2])
    put_float(w, case, "light", O.backlight(duty, optics)[::STRIDE2, ::STRIDE2])


def export_weights(w: Writer) -> None:
    for name, (samples, zones, zone_px, s) in {"x": (768, 24, 160, 0.6 * O.PITCH),
                                                "y": (432, 16, 135, 1.5 * O.PITCH)}.items():
        m = O.weights(samples, zones, zone_px, s)
        rows = list(range(0, samples, 37)) + [samples - 1]
        w.text(f"weights_{name}", "shape", f"{samples} {zones} {zone_px} {s!r}")
        w.text(f"weights_{name}", "rows", " ".join(map(str, rows)))
        put_float(w, f"weights_{name}", "values", m[rows])


class Algo:
    """The `video.play` class interface around the plain Dimmer (synthetic tables)."""

    compensation = False
    max_gain = np.inf

    def __init__(self, _fw):
        self.d = Dimmer(synthetic_fw(), PARAMS)

    def step(self, f):
        return self.d.frame(f)[0]

    def steady(self, f):
        return self.d.steady(f)[0]


class AlgoComp(Algo):
    compensation = True
    max_gain = 4.0


def put_row(w: Writer, case: str, d: dict) -> None:
    w.text(case, "row", " ".join(f"{k}={float(v)!r}" for k, v in sorted(d.items())))


def export_video(w: Writer) -> None:
    gen = video.SCENES["highlight"]()
    code = next(islice(gen, 30, None))
    vf = video.VFrame(code)
    w.text("vlinear", "scene", "highlight 30")
    put_float(w, "vlinear", "linear", vf.linear.astype(np.float32)[::STRIDE, ::STRIDE])
    w.put("vlinear", "linear_sum", np.float64(vf.linear.astype(np.float64).sum()))
    optics = Optics()
    duty = Algo(None).steady(vf)
    for tag, cls in (("plain", Algo), ("comp", AlgoComp)):
        a = cls(None)
        light, gain = video.light_of(a, vf, duty, optics)
        lum = video.luminance(vf.linear.astype(np.float32), light, gain, optics)
        w.put(f"vlum_{tag}", "duty", duty)
        put_float(w, f"vlum_{tag}", "lum", lum[::STRIDE2, ::STRIDE2])
    for name, count in (("blink", 70), ("highlight", 50)):
        frames = [video.VFrame(c) for c in islice(video.SCENES[name](), count)]
        for tag, cls in (("plain", Algo), ("comp", AlgoComp)):
            w.text(f"play_{name}_{tag}", "scene", f"{name} {count}")
            put_row(w, f"play_{name}_{tag}", video.play(cls, None, frames, optics, 1))
    put_row(w, "step_response", video.step_response(Algo, None, optics, 1))
    still = video.still_response(Algo, None, optics)
    put_row(w, "still_response", still)
    put_row(w, "still_response_comp", video.still_response(AlgoComp, None, optics))


def export() -> Writer:
    w = Writer()
    w.text("meta", "stride", f"{STRIDE} {STRIDE2}")
    w.text("meta", "grid", f"{O.H} {O.W}")
    export_weights(w)
    for case, spec in CASES.items():
        export_case(w, case, spec)
    export_video(w)
    return w


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    export().save(args.out)
    print(f"wrote {args.out} ({args.out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
