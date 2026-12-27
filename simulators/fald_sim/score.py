"""Score every registered algorithm with one command:

    PYTHONPATH=simulators poetry run python -m fald_sim.score            # all, all optics
    PYTHONPATH=simulators poetry run python -m fald_sim.score --quick    # default optics
    PYTHONPATH=simulators poetry run python -m fald_sim.score soft-max   # named ones plus stock

Writes out/fald_sim/scores*.{md,json}. Lower is better except where marked (+).
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import firmware, metrics, patterns
from .algorithms import MODEL, REGISTRY
from .optics import Optics, backlight
from .scenarios import SCENES, Stats

FPS = 60
STILLS = ("dot100", "window1", "subtitle", "starfield", "subtitle_dark", "midgrey_spot")
SWEEP = {
    "default": Optics(),
    "narrow-psf": Optics(sigma=0.35, tail_weight=0.05),
    "wide-psf": Optics(sigma=0.9, tail_weight=0.3),
    "contrast700": Optics(contrast=700),
}


def play(cls, fw, scene, optics, latency: int = 1):
    """Per scored frame: {probe name: (light, luminance)} averaged over probes of one name, and
    the same for the steady state of that frame."""
    algo, still = cls(fw), cls(fw)
    queue, seen, ideal, cache = [], [], [], {}
    frames = [scene.frames[0]] * scene.lead_in + scene.frames

    def probe(duty, light, probes):
        estimate = backlight(duty, MODEL) if algo.compensation else None
        out = {}
        for p in probes:
            s = p.slices
            b = float(light[s].mean())
            code = p.code
            if estimate is not None:
                gain = max(float(estimate[s].mean()), 1 / 1024) ** (-1 / MODEL.gamma)
                code = min(255.0, code * min(algo.max_gain, gain))
            value = (b, optics.peak * b * float(optics.transmission(code)) + optics.ambient)
            out.setdefault(p.name, []).append(value)
        return {k: tuple(np.mean(v, axis=0)) for k, v in out.items()}

    for i, stats in enumerate(frames):
        queue.append(algo.step(stats))
        duty = queue[max(len(queue) - 1 - latency, 0)]
        if i < scene.lead_in:
            continue
        probes = scene.probes[i - scene.lead_in]
        seen.append(probe(duty, backlight(duty, optics), probes))
        if id(stats) not in cache:
            d = still.steady(stats)
            cache[id(stats)] = d, backlight(d, optics)
        ideal.append(probe(*cache[id(stats)], probes))
    return seen, ideal


def _series(rows, name, index=0):
    return np.array([r[name][index] for r in rows if name in r])


def _first(condition, default):
    hits = np.flatnonzero(condition)
    return int(hits[0]) if hits.size else default


def scene_scores(name: str, seen: list, ideal: list) -> dict:
    ms = 1000 / FPS
    if name == "step":
        light = _series(seen, "spot")
        rise, fall = light[3:153], light[153:]
        return {"rise90_ms": _first(rise >= 0.9 * rise[-1], 150) * ms,
                "fall10_ms": _first(fall <= 0.1 * rise[-1] + 1e-6, 150) * ms}
    if name in ("fast", "slow", "small"):
        got, want = _series(seen, "object"), _series(ideal, "object")
        # nan: the settings show this object with no backlight at all, even standing still
        lit = want[5:] > 0.005
        ratio = got[5:][lit] / want[5:][lit] if lit.mean() > 0.9 else np.full(1, np.nan)
        out = {f"{name}_brightness": float(ratio.mean()),
               f"{name}_pumping": float(ratio.std() / ratio.mean()),
               f"{name}_nits": float(_series(seen, "object", 1)[5:].mean())}
        if any("trail" in r for r in seen):
            out[f"{name}_trail"] = float(_series(seen, "trail", 1).mean())
        return out
    if name in ("grain", "dark_grain", "sparks", "blink"):
        key = "beside" if name == "blink" else "field"
        light = _series(seen, key, 1)[96 if name == "blink" else 2 :]
        return {f"{name}_flicker": float(np.abs(np.diff(light)).mean() / max(light.mean(), 1e-6)),
                f"{name}_swing": float((light.max() - light.min()) / max(light.mean(), 1e-6))}
    if name == "cut":
        times = []
        for start in (2, 92):
            worst = 0
            for probe in ("a", "corner"):
                got = _series(seen, probe)[start : start + 90]
                want = _series(ideal, probe)[start : start + 90]
                off = np.flatnonzero(np.abs(got - want) > 0.05)
                worst = max(worst, int(off[-1]) + 1 if off.size else 0)
            times.append(worst * ms)
        return {"cut_dark_ms": times[0], "cut_bright_ms": times[1]}
    if name == "fade_up":
        got, want = _series(seen, "centre"), _series(ideal, "centre")
        return {"fade_lag": float(np.abs(got - want).mean())}
    if name == "subtitles":
        beside = _series(seen, "beside", 1)
        jumps = [abs(beside[i + 8] - beside[i - 1]) for i in (30, 60, 90)]
        return {"sub_pop_nits": float(np.mean(jumps)),
                "sub_text_nits": float(_series(seen, "text", 1).mean())}
    if name == "stars":
        per = np.array([[r[f"star{n}"][1] for r in seen] for n in range(30)])
        lit = per[per.mean(axis=1) > 1]
        twinkle = (np.abs(np.diff(lit, axis=1)).mean(axis=1) / lit.mean(axis=1)).mean() \
            if len(lit) else np.nan
        return {"star_nits": float(per.mean()), "star_twinkle": float(twinkle)}
    raise KeyError(name)


class _Still:
    """A still picture with both the statistics and the full frame."""

    def __init__(self, code):
        self.frame = metrics.Frame(code)
        self.stats = Stats(code)


def still_scores(cls, fw, stills, optics) -> dict:
    algo = cls(fw)
    comp = MODEL if algo.compensation else None
    got = {k: metrics.still_metrics(s.frame, algo.steady(s.stats), optics, comp,
                                    max_gain=algo.max_gain) for k, s in stills.items()}
    black = ("dot100", "window1", "subtitle", "starfield")
    return {
        "dot_nits": got["dot100"]["highlight_nits"],
        "dot_halo_px": got["dot100"]["halo_radius_px"],
        "glow_area": float(np.mean([got[k]["glow_area"] for k in black])),
        "halo_nits": float(np.mean([got[k]["halo_max_nits"] for k in black])),
        "dim_error": float(np.mean([got[k]["pq_error"] for k in ("subtitle_dark",
                                                                 "midgrey_spot")])),
        "power": float(np.mean([g["power"] for g in got.values()])),
    }


def evaluate(names, fw, optics, scenes, stills, latency=1) -> dict:
    rows = {}
    for name in names:
        cls = REGISTRY[name]
        row = still_scores(cls, fw, stills, optics)
        for scene_name, scene in scenes.items():
            row |= scene_scores(scene_name, *play(cls, fw, scene, optics, latency))
        rows[name] = row
    return rows


COLUMNS = {
    "response": ["rise90_ms", "fall10_ms", "cut_dark_ms", "cut_bright_ms", "fade_lag"],
    "motion": ["fast_brightness", "fast_pumping", "slow_pumping", "small_brightness",
               "small_pumping", "fast_trail"],
    "flicker": ["grain_flicker", "dark_grain_flicker", "sparks_flicker", "blink_flicker",
                "blink_swing", "sub_pop_nits", "star_twinkle"],
    "picture": ["dot_nits", "dot_halo_px", "glow_area", "halo_nits", "dim_error",
                "sub_text_nits", "star_nits", "small_nits", "power"],
}
HIGHER = {"fast_brightness", "small_brightness", "dot_nits", "sub_text_nits", "star_nits",
          "small_nits"}


def _cell(key, value):
    if value != value:
        return "off"
    if key == "sub_pop_nits":
        return f"{value:.2f}"
    if key.endswith(("_ms", "_px", "nits")) and key != "halo_nits":
        return f"{value:.0f}"
    if key in ("halo_nits", "fast_trail", "dim_error"):
        return f"{value:.2f}"
    return f"{value:.1%}"


def table(rows: dict) -> str:
    out = []
    for group, keys in COLUMNS.items():
        out.append(f"### {group}\n")
        out.append("| algorithm | tier | " + " | ".join(
            k + (" (+)" if k in HIGHER else "") for k in keys) + " |")
        out.append("|---" * (len(keys) + 2) + "|")
        for name, row in rows.items():
            out.append(f"| {name} | {REGISTRY[name].tier} | "
                       + " | ".join(_cell(k, row[k]) for k in keys) + " |")
        out.append("")
    return "\n".join(out)


def job(spec):
    label, names, optics, latency = spec
    fw = firmware.load()
    scenes = {k: make() for k, make in SCENES.items()}
    stills = {k: _Still(patterns.STILLS[k]()) for k in STILLS}
    return label, evaluate(names, fw, optics, scenes, stills, latency)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", choices=[[], *REGISTRY], help="default: all")
    parser.add_argument("--quick", action="store_true", help="default optics only")
    parser.add_argument("--jobs", type=int, default=5)
    args = parser.parse_args()
    names = list(dict.fromkeys(["stock-normal", "stock-vivid", *args.names])) if args.names \
        else list(REGISTRY)
    specs = [("default", names, Optics(), 1)]
    if not args.quick:
        specs += [(k, names, o, 1) for k, o in SWEEP.items() if k != "default"]
        specs += [("latency3", names, Optics(), 3)]
    out = firmware.ROOT / "out/fald_sim"
    out.mkdir(parents=True, exist_ok=True)
    stem = "scores" if not args.names else "scores-partial"
    results = {}
    with ProcessPoolExecutor(args.jobs) as pool:
        for label, rows in pool.map(job, specs):
            results[label] = rows
            (out / f"{stem}.json").write_text(json.dumps(results, indent=1))
            (out / f"{stem}.md").write_text(
                "\n".join(f"## {k}\n\n{table(r)}" for k, r in results.items()))
    print(f"## default\n\n{table(results['default'])}\nAll tables: {out / (stem + '.md')}")


if __name__ == "__main__":
    main()
