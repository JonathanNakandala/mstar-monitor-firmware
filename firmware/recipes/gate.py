#!/usr/bin/env python3
"""gate.py: does a firmware patch behave like stock everywhere it should, in the emulator?

    poetry run python -I firmware/recipes/gate.py PATCH.toml|RECIPE.json [--tier quick|full] [--control]

Exit 0 pass, 1 unexpected difference, 2 no conclusion, 3 recipe expected a difference and saw none, 4 an expected difference is
missing, 5 no difference found but no scenario executed the patched code. GATE.md has the rest. Emulator only, offline.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import compare  # noqa: E402
import gate_flash  # noqa: E402
import gate_persist  # noqa: E402
import gate_report  # noqa: E402
import gate_run  # noqa: E402
import gate_suite  # noqa: E402

ROOT = compare.ROOT
WORK = ROOT / ".mstarfw" / "patch-gate"
PATCH_PY = ROOT / "compiler" / "patchkit" / "patch.py"
NOT_COVERED = 5
# Added stock runs for a scenario whose writes or picture still differ after the first calibration (gate_run.SKEWS).
MORE_SKEWS = (-29, -23, -17, -11, -7, -5, 5, 7, 11, 17, 23, 29)


def from_toml(path: Path) -> tuple[dict, dict]:
    """Build with patchkit (vectors on, its menu walk off: the gate walks), then the recipe: the sibling recipe.json if there is
    one, plus the description's own `[gate] may_differ / differ`."""
    desc = tomllib.loads(path.read_text())
    name = desc.get("name") or path.stem
    out = WORK / "build" / name
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").unlink(missing_ok=True)
    r = subprocess.run([sys.executable, "-I", str(PATCH_PY), str(path), "--skip-walk", "--skip-flash", "--out", str(out)],
                       cwd=ROOT, capture_output=True, text=True, check=False)
    if not (out / "report.json").is_file():
        raise compare.RecipeError(f"patch.py failed (exit {r.returncode}): {(r.stderr or r.stdout).strip()[-1500:]}")
    built = json.loads((out / "report.json").read_text())
    sibling = path.parent / "recipe.json"
    recipe = json.loads(sibling.read_text()) if sibling.is_file() else {"schema": "emu.recipe/1", "scenarios": [], "expect": {}}
    recipe.update(name=name, pokes_file=str((out / "pokes.json").relative_to(ROOT)))
    gate = desc.get("gate", {})
    for k in ("may_differ", "differ", "require"):
        if k in gate:
            entries = [{"key": e} if k == "differ" and isinstance(e, str) else e for e in gate[k]]
            recipe.setdefault("expect", {}).setdefault(k, []).extend(entries)
    return recipe, {"patchkit_vectors": built["vectors"], "cave_bytes": built["size"]["cave_bytes"]}


def build_image(recipe: dict, out: Path, bin_dir: Path) -> tuple[Path, list]:
    """compare.build, cached by the edits (the re-encode takes a while). Returns the image and the edits."""
    edits = compare.edit_list(recipe)
    if not edits:
        raise compare.RecipeError("the recipe changes nothing")
    key = hashlib.sha256(repr([(o, a, b) for o, a, b, _ in edits]).encode() + compare.STOCK.read_bytes()).hexdigest()[:20]
    cached = WORK / "images" / f"{key}.bin"
    if not cached.is_file():
        image, _info = compare.build(recipe, out, bin_dir)
        cached.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(image, cached)
    return cached, edits


def suite(recipe: dict, tier: str, only: list[str] | None) -> list[dict]:
    """The recipe's own scenarios, then the tier's, without running the same scenario file twice."""
    own = recipe.get("scenarios", [])
    files = {s["file"] for s in own if s.get("kind") == "serve" and "file" in s}
    names = {s["name"] for s in own}
    modules = {s["module"] for s in own if s.get("kind") == "python"}  # its expectations are written under its own names
    all_ = own + [s for s in gate_suite.scenarios(tier)
                  if s.get("file") not in files and s.get("module") not in modules and s["name"] not in names]
    return [s for s in all_ if not only or s["name"] in only]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("patch", type=Path, help="patchkit description (.toml) or recipe (.json)")
    ap.add_argument("--tier", choices=("quick", "full"), default="quick")
    ap.add_argument("--control", action="store_true", help="stock in place of the patched image, same counters: must be all equal")
    ap.add_argument("--only", nargs="+", help="these scenarios only")
    ap.add_argument("--jobs", type=int, default=max(1, min(8, (os.cpu_count() or 4) - 2)))
    ap.add_argument("--no-cache", action="store_true", help="run stock again")
    ap.add_argument("--setup", action="store_true", help="copy the emulator binaries again (after a rebuild)")
    ap.add_argument("--bin-source", type=Path, default=compare.RELEASE, metavar="DIR", help="with --setup: the emulator build to copy")
    ap.add_argument("--extra", type=Path, nargs="+", default=[], help="JSON files of other tools to include in the report")
    ap.add_argument("--trust", action="store_true", help="patched serve sessions also collect emu's trust report (slower)")
    ap.add_argument("--control-skew", type=int, metavar="N",
                    help="a control whose 'patched' side is stock with the tick period changed by N instructions (must pass)")
    a = ap.parse_args(argv)
    a.control = a.control or a.control_skew is not None
    start = time.time()
    try:
        bin_dir = compare.BIN
        compare.prepare()
        if a.setup or not (bin_dir / "emu").is_file():
            compare.setup(a.bin_source)
        if a.patch.suffix == ".toml":
            recipe, build_info = from_toml(a.patch.resolve())
        else:
            recipe, build_info = json.loads(a.patch.read_text()), {}
            if recipe.get("schema") != "emu.recipe/1":
                raise compare.RecipeError("schema is not emu.recipe/1")
        recipe["name"] = recipe["name"].lower()
        out = compare.out_dir("gate-" + recipe["name"]) / ("control" if a.control else a.tier)
        if a.control_skew:
            out = out.with_name(f"control-skew{a.control_skew}")
        out.mkdir(exist_ok=True)
        image, edits = build_image(recipe, out.parent, bin_dir)
        table = compare.register_table(out)
        scenarios = suite(recipe, a.tier, a.only)
        if not scenarios:
            raise compare.RecipeError("no scenario selected")
        ranges = [(o + compare.APP_BASE, len(n)) for o, _, n, _ in edits]
        print(f"gate: {recipe['name']}, {len(ranges)} changed ranges, {len(scenarios)} scenarios ({a.tier}), {a.jobs} jobs", flush=True)
        results = run_all(scenarios, compare.STOCK if a.control else image, out, bin_dir, table, ranges, a)
    except (compare.RecipeError, KeyError, OSError, json.JSONDecodeError, tomllib.TOMLDecodeError) as e:
        print(f"error: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    expect = recipe.get("expect", {})
    if a.control:
        expect = {}
    elif a.only:
        ran = {s["name"] for s in scenarios}
        expect = {k: [e for e in v if k == "may_differ" or e["key"].split("/")[0] in ran] for k, v in expect.items()}
    extra = gate_report.extra_sections(a.extra, out)
    report = gate_report.build(recipe["name"], a, scenarios, ranges, edits, results, expect, build_info, extra)
    again = [s for s in scenarios if any(d["key"].split("/")[0] == s["name"] and d["verdict"] == "unexpected"
                                          for d in report["differences"])]
    if again:
        print(f"gate: {len(again)} scenarios differ: more stock runs to see what of it is timing", flush=True)
        calibrate(results, again, out, bin_dir, table, a)
        report = gate_report.build(recipe["name"], a, scenarios, ranges, edits, results, expect, build_info, extra)
    report["recalibrated"] = [s["name"] for s in again]
    report["seconds"] = round(time.time() - start)
    gate_flash.apply(report, results)
    gate_persist.apply(report, results, recipe["name"])
    path = out / "gate.json"
    path.write_text(json.dumps(report, indent=1))
    gate_report.show(report, str(path.relative_to(ROOT)))
    gate_flash.show(report)
    gate_persist.show(report)
    return report["exit"]


def run_all(scenarios: list, image: Path, out: Path, bin_dir: Path, table: Path | None, ranges: list, a) -> dict:
    """{scenario name: {side: result}}: stock, stock with each skew (the noise calibration) and patched, as separate jobs.
    A scenario with `writes_as` also runs that file on stock (sides `reference*`), for the persistent-write guard only.
    The scenarios that took longest last time start first, so that none of them runs alone at the end; the order changes
    no result."""
    done: dict = {s["name"]: {} for s in scenarios}
    times = WORK / "times.json"
    try:
        known = json.loads(times.read_text())
    except (OSError, json.JSONDecodeError):
        known = {}

    def timed(s: dict) -> dict:
        t = time.time()
        res = gate_run.run_one("patched", image, s, out, bin_dir, table, ranges, a.trust, a.control_skew or 0)
        known[s["name"]] = round(time.time() - t, 1)
        return res

    with ThreadPoolExecutor(a.jobs) as pool:
        jobs = {}
        for s in sorted(scenarios, key=lambda s: -known.get(s["name"], float("inf"))):
            for skew in (0, *gate_run.SKEWS):
                side = f"stock{skew}" if skew else "stock"
                jobs[pool.submit(gate_run.cached_stock, WORK / "stock", s, out, bin_dir, table, not a.no_cache, skew)] = (s["name"], side)
            jobs[pool.submit(timed, s)] = (s["name"], "patched")
            if "writes_as" in s and not a.control:
                ref = {**{k: v for k, v in s.items() if k != "writes_as"}, "file": s["writes_as"]}
                for skew in (0, *gate_run.SKEWS):
                    jobs[pool.submit(gate_run.cached_stock, WORK / "stock", ref, out / "reference", bin_dir, table,
                                     not a.no_cache, skew)] = (s["name"], f"reference{skew or ''}")
        for job in as_completed(jobs):
            name, side = jobs[job]
            done[name][side] = job.result()
    times.parent.mkdir(parents=True, exist_ok=True)
    times.write_text(json.dumps(known, sort_keys=True))
    return done


def calibrate(results: dict, scenarios: list, out: Path, bin_dir: Path, table: Path | None, a) -> None:
    with ThreadPoolExecutor(a.jobs) as pool:
        jobs = {pool.submit(gate_run.cached_stock, WORK / "stock", s, out, bin_dir, table, not a.no_cache, skew): (s["name"], skew)
                for s in scenarios for skew in MORE_SKEWS}
        for job in as_completed(jobs):
            name, skew = jobs[job]
            results[name][f"stock{skew}"] = job.result()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
