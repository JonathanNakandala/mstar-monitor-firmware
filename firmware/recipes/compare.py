#!/usr/bin/env python3
"""Run the same scenarios on stock and on patched firmware in the emulator, and report every difference.

    poetry run python -I firmware/recipes/compare.py RECIPE.json [--only NAME ...] [--control] [--build-only]

This is the short check, with the recipe's own scenarios only; gate.py runs many more and also guards what is stored. The recipe
format, the results and the exit codes are in README.md. Emulator only: the image goes into the git-ignored `.mstarfw/recipes/<name>/`.
"""
from __future__ import annotations

import argparse
import fnmatch
import importlib.util
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from image import (  # noqa: E402, F401  (the other modules and the checks of the recipes use these names from here)
    APP, APP_BASE, BIN, DUMP, RELEASE, ROOT, STOCK, WORK, ImageError, RecipeError, build, edit_list, not_tracked, out_dir, prepare, register_table, repo, setup)

DROP = ("tick", "icount", "range_calls")  # never observed: a patched image unpacks at another speed; only the patched side counts ranges
EXIT = {"expected_difference": 0, "unexpected_difference": 1, "invalid_run": 2, "no_difference": 3, "missing_expected_difference": 4}


# --- the runners ---------------------------------------------------------------------------------------------------------------

class Lines:
    """A JSON-lines subprocess."""

    def __init__(self, argv: list[str], log: Path, env: dict | None = None) -> None:
        self.log = log.open("w")
        self.p = subprocess.Popen(argv, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, text=True, env=env)

    def ask(self, request: dict) -> dict:
        try:
            self.p.stdin.write(json.dumps(request) + "\n")
            self.p.stdin.flush()
            line = self.p.stdout.readline()
        except BrokenPipeError:
            line = ""
        if not line:
            raise RecipeError(f"{Path(self.p.args[0]).name} ended (see {self.log.name})")
        return json.loads(line)

    def close(self) -> None:
        self.p.stdin.close()
        self.p.wait(timeout=60)
        self.log.close()


class Probe(Lines):
    """One `recipe_probe` machine of one image; `op` raises on an error reply."""

    def __init__(self, bin_dir: Path, image: Path, log: Path, registers: Path | None = None) -> None:
        env = {**os.environ, "EMU_REGISTERS_JSON": str(registers)} if registers else None
        super().__init__([str(bin_dir / "examples" / "recipe_probe"), str(image)], log, env)

    def op(self, what: str, /, **fields):
        r = self.ask({"op": what, **fields})
        if "error" in r:
            raise RecipeError(f"probe {what}: {r['error']}")
        return r["ok"]


def strip(v):
    if isinstance(v, dict):
        return {k: strip(x) for k, x in v.items() if k not in DROP}
    return [strip(x) for x in v] if isinstance(v, list) else v


class Run:
    """All scenarios of one image: observations and the errors that stopped a scenario."""

    server_class, probe_class = Lines, Probe  # gate.py adds execution counters through these

    def __init__(self, tag: str, image: Path, out: Path, bin_dir: Path, registers: Path | None = None) -> None:
        self.tag, self.image, self.out, self.bin_dir, self.registers = tag, image, out, bin_dir, registers
        self.obs: dict = {}
        self.errors: dict = {}
        self.probes = 0

    def probe(self, name: str) -> Probe:
        self.probes += 1
        return self.probe_class(self.bin_dir, self.image, self.out / f"probe_{self.tag}_{name}_{self.probes}.log", self.registers)

    def serve(self, s: dict) -> None:
        name, scratch = s["name"], self.out / f"serve_{self.tag}"
        if "requests" in s:
            lines = s["requests"]
        else:
            text = repo(s["file"]).read_text().splitlines()
            lines = [json.loads(t.replace("{SCRATCH}", str(scratch))) for t in map(str.strip, text) if t and not t.startswith("#")]
        scratch.mkdir(parents=True, exist_ok=True)
        server = self.server_class([str(self.bin_dir / "emu"), "serve", "--scratch", str(scratch), "--cache-dir", str(WORK / "boot-cache")],
                       self.out / f"serve_{self.tag}_{name}.log")
        try:
            for n, line in enumerate(lines, 1):
                line = dict(line)
                if "scenario" in line:
                    continue
                if "expect" in line and "op" not in line:  # an op line may carry its own expectations
                    kind = line.pop("expect")
                    if kind in ("result", "var"):
                        continue  # instruction counts and saved values of the file's own run
                    label = line.get("name", kind)
                    line = {"op": "expect", "kind": kind, **{k: v for k, v in line.items() if not k.endswith(("_var", "_scale"))}}
                    r = server.ask(line)
                    if not r["ok"]:
                        raise RecipeError(f"line {n}: expect: {r['error']['message']}")
                    self.obs[f"{name}/{n:03d}:{label}"] = strip(r["result"]["actual"])
                    continue
                line.pop("save", None)
                wanted = line.pop("expect_error", None)
                if line.get("op") == "load":
                    line["image"] = str(self.image)
                r = server.ask(line)
                if wanted is not None:
                    self.obs[f"{name}/{n:03d}:error"] = None if r["ok"] else r["error"]["code"]
                elif not r["ok"]:
                    raise RecipeError(f"line {n}: {line.get('op')}: {r['error']['code']}: {r['error']['message']}")
                elif line.get("op") in ("state", "osd", "mem", "ddc", "host_read"):
                    res = strip(r["result"])
                    if line["op"] == "osd":
                        res = {k: res[k] for k in ("digest", "width", "height")}
                    self.obs[f"{name}/{n:03d}:{line['op']}"] = res
        finally:
            server.close()

    def steps(self, s: dict) -> None:
        name = s["name"]
        p = self.probe(name)
        try:
            for n, step in enumerate(s["steps"], 1):
                q = dict(step)
                op, label = q.pop("op"), q.pop("as", None)
                value = p.op(op, **q)
                if label is None:
                    continue
                if op == "regs_report":
                    for addr, rec in value.items():
                        self.obs[f"{name}/{label}/{addr}"] = rec
                    self.obs[f"{name}/{label}/addresses"] = len(value)
                else:
                    self.obs[f"{name}/{label}"] = value
        finally:
            p.close()

    def python(self, s: dict) -> None:
        name = s["name"]
        path = HERE / s["module"]
        spec = importlib.util.spec_from_file_location(f"recipe_{path.stem}_{self.tag}", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        opened: list[Probe] = []

        def open_probe() -> Probe:
            opened.append(self.probe(name))
            return opened[-1]

        try:
            for key, value in module.run(open_probe, {**s.get("args", {}), "tag": self.tag, "work": str(self.out), "app": str(APP)}).items():
                self.obs[f"{name}/{key}"] = value
        finally:
            for p in opened:
                p.close()

    def all(self, scenarios: list[dict]) -> "Run":
        for s in scenarios:
            try:
                {"serve": self.serve, "probe": self.steps, "python": self.python}[s["kind"]](s)
            except Exception as e:  # noqa: BLE001  a scenario that stops is a result, reported for this image
                self.errors[s["name"]] = f"{type(e).__name__}: {e}"
            print(f"  {self.tag}: {s['name']} done" + (" (error)" if s["name"] in self.errors else ""), file=sys.stderr)
        return self


# --- the comparison ------------------------------------------------------------------------------------------------------------

def judge(expect: dict, stock: Run, patched: Run) -> dict:
    missing = object()

    def part(value, entry: dict):
        """`field` selects one member of a record (for example the last value written to a register)."""
        if "field" not in entry:
            return value
        return value.get(entry["field"], missing) if isinstance(value, dict) else missing

    differences = []
    for key in sorted(set(stock.obs) | set(patched.obs)):
        a, b = stock.obs.get(key, missing), patched.obs.get(key, missing)
        if a != b:
            differences.append({"key": key, "stock": None if a is missing else a, "patched": None if b is missing else b})
    def timing_only(d: dict, entry: dict) -> bool:
        """`{"key", "only", "among"}`: two records that differ in that one member alone, both sides having one of the listed
        values (measured on stock under shifted timing)."""
        a, b, name = d["stock"], d["patched"], entry["only"]
        return (fnmatch.fnmatchcase(d["key"], entry["key"]) and isinstance(a, dict) and isinstance(b, dict)
                and all(x.get(name, missing) in entry["among"] for x in (a, b)) and {**a, name: 0} == {**b, name: 0})

    want = expect.get("differ", [])
    allowed = expect.get("may_differ", [])
    matched = [0] * len(want)
    problems: list[str] = []
    for d in differences:
        hits = [i for i, w in enumerate(want) if fnmatch.fnmatchcase(d["key"], w["key"])]
        wrong = []
        for i in hits:
            matched[i] += 1
            wrong += [f"{side} is {part(d[side], want[i])!r}, expected {want[i][side]!r}" for side in ("stock", "patched")
                      if side in want[i] and part(d[side], want[i]) != want[i][side]]
        d["verdict"] = "wrong value" if wrong else "expected" if hits else (
            "allowed" if any(fnmatch.fnmatchcase(d["key"], g) if isinstance(g, str) else timing_only(d, g) for g in allowed)
            else "unexpected")
        if d["verdict"] in ("unexpected", "wrong value"):
            problems.append(f"{d['key']}: {d['verdict']}" + (f" ({'; '.join(wrong)})" if wrong else ""))
    invalid: list[str] = [f"stock scenario {n}: {e}" for n, e in stock.errors.items()]
    problems += [f"patched scenario {n}: {e}" for n, e in patched.errors.items() if n not in stock.errors]
    for r in expect.get("require", []):
        for side, run, bad in (("stock", stock, invalid), ("patched", patched, problems)):
            value = r.get(side, r.get("equals", missing))
            if value is not missing and part(run.obs.get(r["key"], missing), r) != value:
                got = run.obs.get(r["key"], "<not observed>")
                bad.append(f"require {r['key']}: {side} is {got!r}, needs {value!r}")
    unmet = [w["key"] for w, n in zip(want, matched) if n == 0]
    if invalid:
        result = "invalid_run"
    elif problems:
        result = "unexpected_difference"
    elif not differences:
        result = "no_difference"
    elif unmet:
        result = "missing_expected_difference"
    else:
        result = "expected_difference"
    return {"result": result, "expected_any": bool(want), "compared": len(set(stock.obs) | set(patched.obs)),
            "differences": differences, "problems": invalid + problems, "expected_but_equal": unmet}


def short(v) -> str:
    text = json.dumps(v)
    return text if len(text) <= 60 else text[:57] + "..."


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("recipe", type=Path)
    ap.add_argument("--only", nargs="+", help="run these scenarios only (the expectations of the others will be unmet)")
    ap.add_argument("--control", action="store_true", help="stock against stock: must give no_difference")
    ap.add_argument("--build-only", action="store_true")
    ap.add_argument("--setup", action="store_true", help="copy the emulator programs again (after a rebuild)")
    a = ap.parse_args(argv)
    try:
        prepare()
        if a.setup or not (BIN / "emu").is_file():
            setup()
        recipe = json.loads(a.recipe.read_text())
        if recipe.get("schema") != "emu.recipe/1":
            raise RecipeError("schema is not emu.recipe/1")
        out = out_dir(recipe["name"])
        image, info = build(recipe, out)
        print(f"built {info['image']}: {info['app_bytes_changed']} application bytes changed, {info['encoder']}")
        if a.build_only:
            return 0
        scenarios = [s for s in recipe.get("scenarios", []) if not a.only or s["name"] in a.only]
        names = [s["name"] for s in scenarios]
        if not scenarios or len(set(names)) != len(names):
            raise RecipeError("scenarios: at least one, each with its own name")
        table = register_table(out)
        runs = [Run("stock", STOCK, out, BIN, table), Run("patched", STOCK if a.control else image, out, BIN, table)]
        with ThreadPoolExecutor(2) as pool:
            stock, patched = pool.map(lambda r: r.all(scenarios), runs)
        expect = {"require": [{k: v for k, v in r.items() if k != "patched"} for r in recipe.get("expect", {}).get("require", [])]} \
            if a.control else recipe.get("expect", {})
        verdict = judge(expect, stock, patched)
    except (RecipeError, KeyError, OSError, json.JSONDecodeError) as e:
        print(f"error: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    suffix = "_control" if a.control else ""
    report = out / f"report{suffix}.json"
    report.write_text(json.dumps({"recipe": recipe["name"], "control": a.control, "image": info, "scenarios": names, **verdict,
                                  "stock": stock.obs, "patched": patched.obs}, indent=1))
    print(f"result: {verdict['result']}: {len(verdict['differences'])} of {verdict['compared']} observations differ")
    for d in verdict["differences"][:80]:
        print(f"  [{d['verdict']}] {d['key']}: {short(d['stock'])} -> {short(d['patched'])}")
    if len(verdict["differences"]) > 80:
        print(f"  ... {len(verdict['differences']) - 80} more in the report")
    for p in verdict["problems"][:40]:
        print(f"  problem: {p}")
    for k in verdict["expected_but_equal"]:
        print(f"  expected to differ but equal or absent: {k}")
    print(f"report: {report.relative_to(ROOT)}")
    if verdict["result"] == "no_difference" and not verdict["expected_any"]:
        return 0
    return EXIT[verdict["result"]]


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
