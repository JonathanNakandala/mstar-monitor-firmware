"""Scene, statistics and metric vectors for `fald-core` (see export_fald_vectors)."""

import numpy as np

from . import patterns, scenarios, video
from .algorithm import SCREEN_H, SCREEN_W, block_stats
from .vector_writer import Writer

N = SCREEN_H * SCREEN_W
WEIGHTS = (np.arange(N, dtype=np.uint64) * np.uint64(2654435761)) & np.uint64(0xFFFFFFFF)


def checksum(code: np.ndarray) -> tuple:
    flat = code.ravel()
    return int(flat.sum(dtype=np.uint64)), int((flat.astype(np.uint64) * WEIGHTS).sum(dtype=np.uint64))


def sample(n: int) -> list:
    return sorted(set(range(min(n, 3))) | set(range(0, n, 10)) | {n - 1})


class Rec:
    """Stands in for `scenarios.Stats`: records the checksum next to the real statistics."""

    def __init__(self, code):
        self.sums = checksum(code)
        self.real = scenarios.REAL_STATS(code)
        self.avg, self.max = self.real.avg, self.real.max


def stats_fields(w: Writer, case: str, s) -> None:
    w.put(case, "avg", s.avg)
    w.put(case, "max", s.max)
    w.put(case, "sub_avg", s.sub_avg)
    w.put(case, "sub_max", s.sub_max)


def probe_text(probes) -> str:
    return ";".join(f"{p.name}:{p.box[0]}:{p.box[1]}:{p.box[2]}:{p.box[3]}:{p.code!r}" for p in probes)


def export_scenes() -> Writer:
    w = Writer()
    for name in patterns.STILLS:
        code = patterns.STILLS[name]()
        w.put(f"still_{name}", "sum", checksum(code))
        avg, peak = block_stats(code)
        w.put(f"still_{name}", "avg", avg)
        w.put(f"still_{name}", "max", peak)
    scenarios.REAL_STATS = scenarios.Stats
    scenarios.Stats = Rec
    try:
        for name, make in scenarios.SCENES.items():
            if name in ("grain", "dark_grain"):
                continue
            sc = make()
            case = f"scn_{name}"
            w.put(case, "len", len(sc.frames))
            w.put(case, "lead_in", sc.lead_in)
            idx = sample(len(sc.frames))
            w.put(case, "idx", idx)
            w.put(case, "sums", [v for i in idx for v in sc.frames[i].sums])
            for i in idx:
                w.text(case, f"probes{i}", probe_text(sc.probes[i]))
            if name in ("stars", "fast"):
                for i in (0, len(sc.frames) // 2):
                    stats_fields(w, f"{case}_stats{i}", sc.frames[i].real)
            sc.frames.clear()
    finally:
        scenarios.Stats = scenarios.REAL_STATS
    for name, make in video.SCENES.items():
        frames = list(make())
        case = f"vid_{name}"
        idx = sample(len(frames))
        w.put(case, "len", len(frames))
        w.put(case, "idx", idx)
        w.put(case, "sums", [v for i in idx for v in checksum(frames[i])])
        if name in ("game_hud", "desktop"):
            vf = video.VFrame(frames[len(frames) // 2])
            w.put(case, "stats_at", len(frames) // 2)
            stats_fields(w, case + "_vstats", vf)
    return w


def first(c, none):
    hits = np.flatnonzero(c)
    return int(hits[0]) if hits.size else none


def step_times(series, lead, frames):
    """metrics.step_metrics / video.step_response, after the renders."""
    rise, fall = np.array(series[lead : lead + frames]), np.array(series[lead + frames :])
    final = rise[-1]
    return (first(rise >= 0.9 * final, frames) * 1000 / 60, first(fall <= 0.1 * final, frames) * 1000 / 60)


def moving_summary(means, still, trail):
    """The tail of metrics.moving_metrics."""
    m, ref = np.array(means[5:]), np.array(still[5:])
    ratio = m / ref
    return [float(m.mean()), float(ratio.mean()), float((ratio.max() - ratio.min()) / ratio.mean()),
            float((ref.max() - ref.min()) / ref.mean()), float(np.abs(np.diff(m)).max() / m.mean()),
            float(np.mean(trail)) if trail else 0.0]


def frame_row(lum, lin, target, code_pq, steady, prev_lin, prev_pq, duty_sum, duty_len):
    """The per-frame row of video.play (float64 here), transcribed."""
    from .algorithm import PWM_FULL
    row = {"lag": float(np.abs(code_pq - steady).mean()),
           "error": float(np.abs(code_pq - video.pq(target)).mean()),
           "power": float(duty_sum / (duty_len * PWM_FULL))}
    bright = lin >= video.BRIGHT
    if bright.any():
        row["highlight"] = float(lum[bright].mean())
    seen = target > 1.0
    if seen.any():
        row["underlit"] = float((lum[seen] < 0.5 * target[seen]).mean())
    black = lin == 0
    dim = lin <= (32 / 255) ** video.GAMMA
    if black.any():
        row["black"] = float(lum[black].mean())
        row["black99"] = float(np.percentile(lum[black], 99))
    elif dim.any():
        row["black"] = float(lum[dim].mean())
    static = np.abs(lin - prev_lin) < 1e-4
    if static.any():
        jump = np.abs(code_pq - prev_pq)[static]
        row["flicker"] = float(jump.mean())
        row["flicker99"] = float(np.percentile(jump, 99))
    return row


def export_metrics() -> Writer:
    w = Writer()
    rng = np.random.default_rng(11)
    nits = np.concatenate([[0, 0.001, 0.05, 1, 100, 203, 1000, 10000, 20000, -3], 10 ** rng.uniform(-3, 4, 40)])
    w.put("pq", "in", nits)
    w.put("pq", "out", video.pq(nits))
    data = rng.normal(5, 3, 1000)
    w.put("percentile", "in", data)
    qs = [0, 1, 50, 99, 99.9, 100]
    w.put("percentile", "q", qs)
    w.put("percentile", "out", [float(np.percentile(data, q)) for q in qs])
    for name, tau, lead, frames in (("a", 9.0, 3, 150), ("b", 25.0, 3, 180), ("c", 2.0, 5, 40)):
        k = np.arange(frames)
        series = [0.0] * lead + list(1 - np.exp(-k / tau)) + list(np.exp(-k / (tau * 1.7)))
        w.put(f"step_{name}", "series", series)
        w.put(f"step_{name}", "args", (lead, frames))
        w.put(f"step_{name}", "out", step_times(series, lead, frames))
    for name, n, trail in (("a", 60, True), ("b", 40, False)):
        means = list(100 + 10 * rng.random(n))
        still = list(95 + 12 * rng.random(n))
        tr = list(rng.random(20) * 3) if trail else []
        w.put(f"moving_{name}", "means", means)
        w.put(f"moving_{name}", "still", still)
        w.put(f"moving_{name}", "trail", tr)
        w.put(f"moving_{name}", "out", moving_summary(means, still, tr))
    seen = list(5 + rng.random(40))
    w.put("flicker", "in", seen)
    w.put("flicker", "out", (max(seen) - min(seen)) / np.mean(seen))
    lb = np.abs(rng.normal(0.02, 0.05, 5000))
    w.put("halo", "in", lb)
    w.put("halo", "out", (float(np.percentile(lb, 99.9)), float((lb > 0.05).mean())))
    rows = []
    for name, kind in (("black", 0), ("dim", 1), ("bright", 2)):
        n = 600
        lin = rng.random(n) ** 2
        if kind == 0:
            lin[:100] = 0.0
        elif kind == 1:
            lin = 0.0005 + 0.015 * rng.random(n)
        else:
            lin = 0.6 + 0.4 * rng.random(n)
        target = 1000 * lin
        lum = target * rng.uniform(0.2, 1.5, n) + 0.01
        steady = video.pq(lum * rng.uniform(0.9, 1.1, n))
        code = video.pq(lum)
        prev_lin = np.where(rng.random(n) < 0.7, lin, lin + 0.01)
        prev_pq = code + rng.normal(0, 3, n)
        args = dict(lum=lum, lin=lin, target=target, code_pq=code, steady=steady, prev_lin=prev_lin,
                    prev_pq=prev_pq)
        duty_sum, duty_len = 300.0 + 100 * kind, 384
        row = frame_row(**args, duty_sum=duty_sum, duty_len=duty_len)
        rows.append(row)
        for k, v in args.items():
            w.put(f"frame_{name}", k, v)
        w.put(f"frame_{name}", "duty", (duty_sum, duty_len))
        w.text(f"frame_{name}", "row", " ".join(f"{k}={v!r}" for k, v in sorted(row.items())))
    keys = sorted({k for r in rows for k in r})
    agg = {k: float(np.mean([r[k] for r in rows if k in r])) for k in keys}
    agg["power_max"] = max(r["power"] for r in rows)
    w.text("aggregate", "out", " ".join(f"{k}={v!r}" for k, v in sorted(agg.items())))
    return w
