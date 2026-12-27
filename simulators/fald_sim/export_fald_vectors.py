"""Golden vectors for the Rust `fald-core` crate, written from this Python model (the oracle).

    PYTHONPATH=simulators poetry run python -m fald_sim.export_fald_vectors [--out DIR]

Writes `emulator-rs/crates/fald-core/vectors/{stages,scenes,metrics}.tsv`. One line per field:
`case<TAB>field<TAB>token token ...`; integers are written exactly, floats with `repr`. No firmware bytes
are used: the curve tables are synthetic.
"""

import argparse
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from . import algorithm as A
from .export_fald_scenes import export_metrics, export_scenes
from .vector_writer import Writer

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "emulator-rs/crates/fald-core/vectors"
SEED = 20261219


def table_a() -> np.ndarray:
    """A synthetic gamma-like byte table (not a firmware table)."""
    return np.round(255 * (np.arange(256) / 255) ** 0.8).astype(np.int64)


def table_b() -> np.ndarray:
    """A synthetic stepped, non-monotonic table to exercise the interpolation."""
    return (np.arange(256) * 7 % 251).astype(np.int64)


def fw():
    ins = [None] * 16
    ins[1] = table_a()
    outs = [None] * 16
    outs[2] = table_b()
    outs[3] = table_a()
    return SimpleNamespace(input_curves=tuple(ins), output_curves=tuple(outs))


def zone_maps(rng, count, hi) -> list:
    """Random, sparse, flat and extreme maps."""
    maps = [rng.integers(0, hi + 1, (A.ZONES_Y, A.ZONES_X)) for _ in range(count)]
    maps.append(np.zeros((A.ZONES_Y, A.ZONES_X), np.int64))
    maps.append(np.full((A.ZONES_Y, A.ZONES_X), hi, np.int64))
    lone = np.zeros((A.ZONES_Y, A.ZONES_X), np.int64)
    lone[8, 12] = hi
    maps.append(lone)
    corner = np.zeros((A.ZONES_Y, A.ZONES_X), np.int64)
    corner[0, 0] = hi
    corner[15, 23] = hi // 2
    maps.append(corner)
    return [m.astype(np.int64) for m in maps]


def params_text(p: A.Params, fw_curves: dict) -> str:
    """Stable text of the Params fields used by the Rust test parser."""
    spatial = p.spatial
    return " ".join([
        f"blend={p.blend}", f"in={fw_curves['in']}", f"out={fw_curves['out']}",
        "weights=" + ",".join(map(str, p.weights)), f"spatial={spatial}", f"up={p.up}",
        f"down={p.down}", f"low={p.low_th}", f"high={p.high_th}", f"per_zone={int(p.per_zone)}",
        f"max_speed={p.max_speed}", f"strength={p.strength}", f"min_clamp={p.min_clamp}",
        f"global={p.global_strength}", f"level16={p.level16}", f"budget={p.budget}",
        f"flat={int(p.flat)}"])


def export_stages() -> Writer:
    rng = np.random.default_rng(SEED)
    w = Writer()
    w.put("tables", "A", table_a())
    w.put("tables", "B", table_b())
    # blend
    for a in range(9):
        avg = rng.integers(0, 256, (16, 24))
        peak = rng.integers(0, 256, (16, 24))
        w.put(f"blend{a}", "avg", avg)
        w.put(f"blend{a}", "peak", peak)
        w.put(f"blend{a}", "a", a)
        w.put(f"blend{a}", "out", A.blend(avg, peak, a))
    # curves
    for n, z in enumerate(zone_maps(rng, 4, 0xFF00)):
        for name, tab in (("A", table_a()), ("B", table_b())):
            w.put(f"curve{n}{name}", "in", z)
            w.put(f"curve{n}{name}", "out", A.apply_curve(z, tab))
        w.put(f"curve{n}I", "in", z)
        w.put(f"curve{n}I", "out", A.apply_curve(z, None))
    # clamp weights and blur
    wsets = [(92, 48, 34, 0, 0), (256, 0, 0, 0, 0), (0, 128, 0, 0, 0), (100, 90, 80, 70, 60),
             (40, 60, 50, 30, 20), (92, 48, 34, 10, 5), (0, 0, 0, 0, 0), (300, 5, 5, 5, 5)]
    for n, ws in enumerate(wsets):
        w.put(f"clampw{n}", "in", ws)
        w.put(f"clampw{n}", "out", A.clamp_weights(ws))
        for m, z in enumerate(zone_maps(rng, 1, 0xFF00)):
            w.put(f"blur{n}_{m}", "w", ws)
            w.put(f"blur{n}_{m}", "in", z)
            w.put(f"blur{n}_{m}", "out", A.spatial_blur(z, ws))
    # rings
    dsets = [(10, 20, 40, 80, 160), (0, 255, 255, 255, 255), (255, 255, 255, 255, 255), (5, 5, 5, 5, 5),
             (255, 30, 255, 60, 255)]
    for n, ds in enumerate(dsets):
        for m, z in enumerate(zone_maps(rng, 1, 0xFF00)):
            w.put(f"rings{n}_{m}", "w", ds)
            w.put(f"rings{n}_{m}", "in", z)
            w.put(f"rings{n}_{m}", "out", A.spatial_rings(z, ds))
    # strength, led copy, duty
    for n, (s, mc) in enumerate([(255, 0), (128, 0), (129, 3), (0, 0), (64, 20), (200, 255), (1, 0)]):
        z = rng.integers(0, 0xFF01, (16, 24))
        w.put(f"strength{n}", "args", (s, mc))
        w.put(f"strength{n}", "in", z)
        w.put(f"strength{n}", "out", A.apply_strength(z, s, mc))
    for n, (gs, level, budget) in enumerate([(255, 0xFFFF, 190080), (200, 0xFFFF, 190080), (255, 20480, 190080),
                                             (255, 0xFFFF, 100000), (17, 1792, 50), (255, 0xFFFF, 400000)]):
        z = rng.integers(0, 0x10000, (16, 24))
        if n == 5:
            z = z // 4
        p = A.Params(global_strength=gs, level16=level, budget=budget)
        leds = A.led_copy(z, p)
        duty, status = A.led_duty(leds, p)
        w.put(f"duty{n}", "args", (gs, level, budget))
        w.put(f"duty{n}", "in", z)
        w.put(f"duty{n}", "leds", leds)
        w.put(f"duty{n}", "duty", duty)
        w.put(f"duty{n}", "status", status)
        w.put(f"duty{n}", "byte", A.led_byte(duty))
    for n, gs in enumerate((255, 200, 0)):  # the flag that flattens the zones
        z = np.random.default_rng(SEED + n).integers(0, 0xFF01, (16, 24))  # own stream: later cases keep theirs
        w.put(f"flat{n}", "args", gs)
        w.put(f"flat{n}", "in", z)
        w.put(f"flat{n}", "out", A.led_copy(z, A.Params(global_strength=gs, flat=True)))
    w.put("level16", "args", [(o, k, m) for o in range(0, 101, 5) for k, m in ((74, 128), (60, 100))])
    w.put("level16", "out", [A.brightness_level16(o, k, m) for o in range(0, 101, 5)
                              for k, m in ((74, 128), (60, 100))])
    export_temporal(w, rng)
    export_dimmer(w, rng)
    return w


def sequence(rng, count: int) -> list:
    """Maps with steps, ramps and noise: black to white, fall back, moving blobs."""
    maps = []
    for i in range(count):
        z = np.zeros((16, 24), np.int64)
        if i % 12 in (3, 4, 5, 6, 7):
            z[6:10, 9:15] = 0xFF00
        if i % 12 in (9, 10):
            z += rng.integers(0, 0x4000, (16, 24))
        if i % 12 == 11:
            z[:] = 0x8000
        z[2, (i * 2) % 24] = 0xE000
        maps.append(z)
    return maps


TEMPORAL = {
    "default": A.Params(),
    "fade": A.Params(up=192, down=240),
    "slow": A.Params(up=255, down=252),
    "fast": A.Params(up=64, down=246),
    "zone": A.Params(per_zone=True, low_th=2, high_th=200),
    "speed": A.Params(max_speed=12),
    "wide": A.Params(low_th=0, high_th=255, up=200, down=100),
    "thin": A.Params(low_th=60, high_th=60),
}


def export_temporal(w: Writer, rng) -> None:
    for name, p in TEMPORAL.items():
        f = A.TemporalFilter()
        seq = sequence(rng, 36)
        outs, diffs = [], []
        for z in seq:
            outs.append(f.step(z, p))
            diffs.append(f.mean)
        w.text(f"temporal_{name}", "params", params_text(p, {"in": "i0", "out": "i2"}))
        w.put(f"temporal_{name}", "in", np.stack(seq))
        w.put(f"temporal_{name}", "out", np.stack(outs))
        w.put(f"temporal_{name}", "mean", diffs)
        # a constant step: black then white, to see the rise and fall constants
        g = A.TemporalFilter()
        on = np.full((16, 24), 0xFF00, np.int64)
        off = np.zeros((16, 24), np.int64)
        trace = [int(g.step(on, p)[0, 0]) for _ in range(40)] + [int(g.step(off, p)[0, 0]) for _ in range(40)]
        w.put(f"temporal_{name}", "trace", trace)


DIMMERS = {
    "stock": (A.Params(), {"in": "i0", "out": "i2"}),
    "tables": (A.Params(blend=3, input_curve=1, output_curve=3, weights=(100, 40, 30, 10, 5), up=230,
                        down=200), {"in": "i1", "out": "i3"}),
    "rings": (A.Params(spatial="rings", weights=(10, 20, 255, 255, 255), strength=180, min_clamp=2,
                       global_strength=230), {"in": "i0", "out": "i2"}),
    "nospread": (A.Params(spatial="none", blend=8, level16=A.brightness_level16(80), budget=60000),
                 {"in": "i0", "out": "i2"}),
    "explicit": (A.Params(input_curve=tuple(int(v) for v in table_b()), output_curve=2, per_zone=True,
                          max_speed=20), {"in": "tB", "out": "i2"}),
}


def export_dimmer(w: Writer, rng) -> None:
    firm = fw()
    for name, (p, tags) in DIMMERS.items():
        d, st = A.Dimmer(firm, p), A.Dimmer(firm, p)
        avgs, peaks, duties, stats, steadies = [], [], [], [], []
        for i, z in enumerate(sequence(rng, 30)):
            peak = np.minimum(z >> 8, 255)
            avg = np.minimum(peak * (i % 5 + 1) // 6, peak)
            frame = SimpleNamespace(avg=avg, max=peak)
            duty, status = d.frame(frame)
            sd, _ = st.steady(frame)
            avgs.append(avg), peaks.append(peak), duties.append(duty), stats.append(status)
            steadies.append(sd)
        w.text(f"dimmer_{name}", "params", params_text(p, tags))
        w.put(f"dimmer_{name}", "avg", np.stack(avgs))
        w.put(f"dimmer_{name}", "max", np.stack(peaks))
        w.put(f"dimmer_{name}", "duty", np.stack(duties))
        w.put(f"dimmer_{name}", "status", stats)
        w.put(f"dimmer_{name}", "steady", np.stack(steadies))
    w.put("firmware", "in1", table_a())
    w.put("firmware", "out2", table_b())
    w.put("firmware", "out3", table_a())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--only", choices=["stages", "scenes", "metrics"])
    args = parser.parse_args()
    jobs = {"stages": export_stages, "scenes": export_scenes, "metrics": export_metrics}
    for name, job in jobs.items():
        if args.only in (None, name):
            job().save(args.out / f"{name}.tsv")
            print("wrote", args.out / f"{name}.tsv")


if __name__ == "__main__":
    main()
