"""Fits the stored model (stock_path.json) to the published readings and says how well it predicts a run
it was not fitted to. Reads files only.

    PYTHONPATH=calibration poetry run python -m liveloop.stock_fit [--write] [--leave-out]"""

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from . import stock_path as sp
from .controls import Controls

READINGS = Path(__file__).resolve().parents[1] / "tables/readings/model.json"
# The file holds 17 sets of tables, in the order they were measured: which run each belongs to, and the fit's weight.
RUNS = {"six-S35": (range(0, 6), 1.0), "curve probe": (range(6, 7), 1.0), "refineA": (range(7, 10), 1.5),
        "refineB": (range(10, 12), 1.5), "ideal3d": (range(12, 14), 1.5), "ideal-sat13": (range(14, 16), 1.5),
        "lut-S35": (range(16, 17), 1.5)}


def groups(path: Path = READINGS) -> dict[str, list[sp.Group]]:
    data = json.loads(path.read_text())["sets"]
    if len(data) != 17:
        raise ValueError(f"{path}: {len(data)} sets, this reader knows 17")
    out = {}
    for name, (indices, weight) in RUNS.items():
        out[name] = [sp.Group(np.array(d["wire"]), Controls(np.array(d["matrix"]), np.array(d["curve"]), np.array(d["tables"])),
                              np.array(d["XYZ"]), sp.Condition(d["strength"], d["curve_off"]), weight)
                     for d in (data[i] for i in indices)]
    return out


def black_reading(path: Path = READINGS) -> np.ndarray:
    return np.array(json.loads(path.read_text())["black"])


def fit_stored(sets: list[sp.Group], black, steps: int = 60) -> sp.StockPath:
    """From the start values alone. The second pass takes the first's primaries as the middle of their prior."""
    zero = np.zeros(sp.PARAMETERS)
    first = sp.fit(sets, sp.StockPath(np.asarray(black), sp.PRIMARIES_START, zero), zero, steps)
    moved = first.p.copy()
    moved[sp.MATRIX] = 0
    return sp.fit(sets, sp.StockPath(first.black, first.panel_primaries(), moved), zero, steps)


def held_out(name: str, steps: int = 40) -> np.ndarray:
    """delta E ITP on the run `name` of the model fitted without it."""
    every = groups()
    model = fit_stored([g for k, v in every.items() if k != name for g in v], black_reading(), steps)
    return np.concatenate([sp.errors(model, g) for g in every[name]])


def line(name: str, e: np.ndarray) -> str:
    return f"  {name:12} {len(e):4} readings  mean {e.mean():4.2f}  95 % under {np.percentile(e, 95):4.1f}  worst {e.max():4.1f}"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help=f"write {sp.STORED.name}")
    parser.add_argument("--leave-out", action="store_true", help="also fit without each run in turn")
    args = parser.parse_args(argv)
    runs = groups()
    every = [g for v in runs.values() for g in v]
    model = fit_stored(every, black_reading())
    print("fitted to all of them:")
    for name, sets in runs.items():
        print(line(name, np.concatenate([sp.errors(model, g) for g in sets])))
    print(line("all", np.concatenate([sp.errors(model, g) for g in every])))
    if args.write:
        model.save(sp.STORED, "made by stock_fit.py from calibration/tables/readings/model.json; the order of stages is inferred")
    if args.leave_out:
        print("each run predicted by the model fitted to the others:")
        with ProcessPoolExecutor(4) as pool:
            out = dict(zip(runs, pool.map(held_out, runs), strict=True))
        for name, e in out.items():
            print(line(name, e))
        print(line("all", np.concatenate(list(out.values()))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
