"""gate.py: the verdict and the report. The comparison itself is compare.judge."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import compare
import gate_noise
import gate_unrun

NOT_COVERED = 5


def extra_sections(files: list[Path], out: Path) -> dict:
    """The hook for other per-run reports: the JSON of every
    `--extra FILE`, and of every `*.json` a tool left in `<run folder>/extra/`, under its file stem. Nothing is interpreted here."""
    found = [*files, *sorted((out / "extra").glob("*.json"))]
    return {p.stem: json.loads(p.read_text()) for p in found}


def coverage(res: dict, ranges: list) -> tuple[str, list]:
    """('yes' executed | 'read' read only | 'no' | 'unknown', indices of the ranges this scenario executed or read)."""
    hits = res.get("hits")
    if hits is None:
        return "unknown", []
    reached = [i for i, h in enumerate(hits) if h["insns"] or h["reads"]]
    if any(h["insns"] for h in hits):
        return "yes", reached
    return ("read" if reached else "no"), reached


def drop_timing(stock: dict, patched: dict) -> list[str]:
    """The number of draw records at the end of a fixed number of ticks depends on where in a redraw the run stops, so a patch
    that only costs instructions can move it by one. It is taken out of the state observations and listed, not judged."""
    notes = []
    for key in sorted(k for k in stock.keys() & patched.keys() if k.endswith(":state")):
        a, b = dict(stock[key]), dict(patched[key])
        x, y = a.pop("osd_records", None), b.pop("osd_records", None)
        stock[key], patched[key] = a, b
        if x != y:
            notes.append(f"{key}: draw records {x} -> {y}")
    return notes


def build(name: str,args, scenarios: list, ranges: list, edits: list, results: dict, expect: dict, info: dict, extra: dict) -> dict:
    stock = SimpleNamespace(obs={}, errors={})
    patched = SimpleNamespace(obs={}, errors={})
    noise: dict = {"not_judged": [], "partly_judged": [], "strict_unstable_on_stock": [], "strict_as_shifted_stock": [],
                   "failed_calibration_runs": []}
    for n, sides in results.items():
        shifted = [k for k in sorted(sides) if k.startswith("stock") and k != "stock"]
        good = [sides["stock"], *(sides[k] for k in shifted if not sides[k]["errors"])]
        noise["failed_calibration_runs"] += [f"{n} {k}: {e}" for k in shifted for e in sides[k]["errors"].values()]
        a, b, notes = gate_noise.denoise([v["obs"] for v in good], sides["patched"]["obs"])
        for key in ("not_judged", "partly_judged", "strict_unstable_on_stock", "strict_as_shifted_stock"):
            noise[key] += notes[key]
        stock.obs.update(a)
        patched.obs.update(b)
        stock.errors.update(sides["stock"]["errors"])
        patched.errors.update(sides["patched"]["errors"])
    timing = drop_timing(stock.obs, patched.obs)
    verdict = compare.judge(expect, stock, patched)
    rows, ever, ran = [], set(), set()
    for s in scenarios:
        n = s["name"]
        p = results[n]["patched"]
        cov, reached = coverage(p, ranges)
        ever |= set(reached)
        hits = p["hits"] or []
        ran |= {i for i, h in enumerate(hits) if h["insns"]}
        diffs = [d for d in verdict["differences"] if d["key"].split("/")[0] == n]
        bad = [d for d in diffs if d["verdict"] in ("unexpected", "wrong value")]
        state = "ERROR" if p["errors"] or results[n]["stock"]["errors"] else "DIFFERS" if bad else "expected" if diffs else "same"
        rows.append({"scenario": n, "state": state, "differences": len(diffs), "unexpected": len(bad), "executed": cov,
                     "ranges_reached": len(reached), "executions": sum(h["calls"] for h in hits),
                     "instructions": sum(h["insns"] for h in hits), "reads": sum(h["reads"] for h in hits),
                     "stock_cached": bool(results[n]["stock"].get("cached")), "trust": p.get("trust", [])})
    never = [{"addr": hex(a), "length": length, "source": edits[i][3]} for i, (a, length) in enumerate(ranges) if i not in ever]
    only_read = []
    for i in sorted(ever - ran):
        hits = [results[s["name"]]["patched"]["hits"][i] for s in scenarios if results[s["name"]]["patched"]["hits"]]
        only_read.append({"addr": hex(ranges[i][0]), "length": ranges[i][1], "source": edits[i][3],
                          "reads": sum(h["reads"] for h in hits), "most_bytes_read": max(h["bytes_read"] for h in hits),
                          "first_reader": next((hex(h["reader"]) for h in hits if h["reader"] is not None), None)})
    result = verdict["result"]
    vectors = info.get("patchkit_vectors", {}).get("status")
    exit_code = 0 if result == "no_difference" and not verdict["expected_any"] else compare.EXIT[result]
    if vectors == "FAIL" and exit_code == 0 and not args.control:
        result, exit_code = "vector_check_failed", 1
    if exit_code == 0 and not ever and not args.control:
        result, exit_code = "not_covered", NOT_COVERED
    return {"schema": "patch_gate/1", "name": name, "tier": args.tier, "control": args.control, "result": result, "exit": exit_code,
            "scenarios": rows, "scenarios_reaching_patch": sum(r["executed"] in ("yes", "read") for r in rows), "ranges": len(ranges),
            "ranges_only_read": only_read, "noise": noise,
            "ranges_never_executed": never, "stock_unrun": gate_unrun.check(edits), "compared": verdict["compared"], "differences": verdict["differences"],
            "problems": verdict["problems"], "timing_notes": timing, "expected_but_equal": verdict["expected_but_equal"], "build": info, "extra": extra,
            "limits": ["emulator behaviour only: no timing, registers are a latch model; not an approval to flash",
                       "reads by DMA engines and by the emulator's own hooks are not seen; a read is not proof of an effect",
                       "the last value of the bridge address register 0xa0007804 is not judged (it is where the run stopped)",
                       "RAM is not compared; a write that the stock runs show to vary with timing is not judged (noise)"]}


def show(report: dict, path: str) -> None:
    print(f"\n{'scenario':34} {'compare':9} {'patched code':30}")
    for r in report["scenarios"]:
        ran = {"yes": f"ran ({r['executions']} calls, {r['ranges_reached']}/{report['ranges']} ranges)", "no": "NEVER RAN",
               "read": f"read only ({r['reads']} loads, {r['ranges_reached']}/{report['ranges']} ranges)",
               "unknown": "not counted"}[r["executed"]]
        verdicts = sorted({t.get("verdict") or "?" for t in r["trust"]})
        ran += f"; trust: {', '.join(verdicts)}" if verdicts else ""
        print(f"{r['scenario'][:34]:34} {r['state']:9} {ran}")
    reached, total = report["scenarios_reaching_patch"], len(report["scenarios"])
    print(f"\n{reached} of {total} scenarios executed or read changed bytes; the others show only that the patch disturbs nothing they see.")
    for r in report["ranges_never_executed"]:
        print(f"  never executed or read in any scenario: {r['addr']} +{r['length']} ({r['source']})")
    gate_unrun.show(report["stock_unrun"])
    for r in report["ranges_only_read"]:
        print(f"  read, never executed: {r['addr']} +{r['length']} ({r['source']}): {r['reads']} loads, "
              f"{r['most_bytes_read']} of its bytes in one scenario, first by {r['first_reader']}")
    noise = report["noise"]
    print(f"noise: {len(noise['not_judged'])} write observations not judged, {len(noise['partly_judged'])} judged in part, "
          f"{len(noise['strict_unstable_on_stock'])} strict observations also vary on stock")
    for k in noise["strict_as_shifted_stock"]:
        print(f"  note (timing, not judged): {k}: the patched value is that of a shifted stock run")
    for e in noise["failed_calibration_runs"]:
        print(f"  calibration run failed: {e}")
    bad = [d for d in report["differences"] if d["verdict"] != "allowed" and d["verdict"] != "expected"]
    for d in bad[:30]:
        print(f"  [{d['verdict']}] {d['key']}: {compare.short(d['stock'])} -> {compare.short(d['patched'])}")
    if len(bad) > 30:
        print(f"  ... {len(bad) - 30} more in the report")
    for p in [p for p in report["problems"] if not any(p.startswith(d["key"] + ":") for d in bad)][:10]:
        print(f"  problem: {p}")
    for k in report["expected_but_equal"]:
        print(f"  expected to differ but equal or absent: {k}")
    for n in report["timing_notes"]:
        print(f"  note (timing, not judged): {n}")
    unexpected = [d for d in report["differences"] if d["verdict"] in ("unexpected", "wrong value")]
    if unexpected and all(":mmio/" in d["key"] for d in unexpected):
        print(f"only register writes differ ({len(unexpected)}): state, picture, replies, LED frames, EEPROM and flash are equal "
              "or declared")
    vectors = report["build"].get("patchkit_vectors")
    if vectors:
        print(f"patchkit vector check: {vectors['status']}" + (f" {vectors.get('problems')}" if vectors.get("problems") else ""))
    print(f"\n{report['result'].upper()} ({report['tier']}{', control' if report['control'] else ''}, {report.get('seconds')} s); report: {path}")
