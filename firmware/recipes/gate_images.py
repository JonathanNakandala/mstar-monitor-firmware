#!/usr/bin/env python3
"""The gate's comparison on finished flash images (made by the flash tool, fwtool), with the loader and the menu in them.

    poetry run python -I firmware/recipes/gate_images.py NAME=IMAGE:PATCH.json[,PATCH.json] ...

Every image starts from the reset address in the emulator, so the loader runs too. The PATCH.json files are the ones that the
image was made from (fwtool/patches); they give the changed ranges for the execution counts. NAME selects the lines of
`persist_allow.json`. The result is `.mstarfw/patch-gate/images-<NAME>/report.json`: what ran, every difference in the writes that
is left after the gate's timing calibration, grouped by device, and the guards for flash and lasting memory. Exit 1 if a guard has
a finding. The other differences are listed and not judged: the menu is meant to make some. Emulator only.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import compare  # noqa: E402
import gate  # noqa: E402
import gate_flash  # noqa: E402
import gate_noise  # noqa: E402
import gate_persist  # noqa: E402
import gate_run  # noqa: E402
import gate_suite  # noqa: E402

PREFIX_BASE = 0x200000
# Stored table byte (+1 of a picture record) of all 16 records, set to a value stock still boots with.
RECORDS = [0x1CEC + i * 0x8C + w * 0x23 + 1 for i in range(4) for w in range(4)]
BAD_VALUE = 5


def key_taps(*keys: str) -> list[dict]:
    return [{"op": "key", "key": k, "action": "tap", "hold": 300, "gap": 4000} for k in keys]


def ddc(payload: str) -> dict:
    return {"op": "ddc", "payload": payload, "allow_writes": True}


def scenarios(eeprom: Path) -> list[dict]:
    """The gate's full tier, the DDC and reset scenarios of the fixes recipe, and four for what the loader and the menu add."""
    load = {"op": "load", "image": "", "board": "dell-up2718q"}
    plug = {"op": "event", "name": "source_plug_dp1"}
    long = [load, plug, {"op": "run", "ticks": 40000}, *key_taps("ok", "ok", "down", "back"), ddc("03100032"),
            {"op": "run", "ticks": 50000}, ddc("0312002d"), {"op": "run", "ticks": 20000}, ddc("03d60005"),
            {"op": "run", "ticks": 40000}]
    keep = [load, {"op": "run", "ticks": 10000}, ddc("03100014"), {"op": "run", "ticks": 40000},
            {**load, "keep_eeprom": True}, plug, {"op": "run", "ticks": 40000}, {"op": "ddc", "payload": "0110"}]
    bad = [{**load, "eeprom": str(eeprom)}, plug, {"op": "run", "ticks": 40000}, *key_taps("ok", "ok", "back"),
           ddc("03100028"), {"op": "run", "ticks": 40000}]
    # The Custom menu: its row and the first screens. On stock the same keys walk the stock menu.
    page = [load, plug, {"op": "run", "ticks": 95000}, *key_taps("ok", "ok", "up", "ok", "ok", "back", "down", "ok", "back",
            "down", "ok", "back", "down", "ok"), {"op": "run", "ticks": 40000}]
    own = [{"name": f"ws_{n}", "kind": "serve", "requests": r}
           for n, r in (("long", long), ("reboot", keep), ("table5", bad), ("custom", page))]
    fixes = json.loads((HERE / "fixes" / "recipe.json").read_text())["scenarios"]
    have = {s.get("file") for s in gate_suite.scenarios("full")}
    quick = gate_suite.fald("gate_fald_quick", ["normal"], ["window"])  # a shorter dimming run than gate_fald_full
    return [*own, quick, *gate_suite.scenarios("full"), *(s for s in fixes if s.get("file") not in have)]


def make_eeprom(bin_dir: Path, out: Path) -> Path:
    """The EEPROM a stock first boot leaves, with every record's table byte set to BAD_VALUE."""
    scratch = out / "prep"
    scratch.mkdir(parents=True, exist_ok=True)
    server = compare.Lines([str(bin_dir / "emu"), "serve", "--scratch", str(scratch), "--cache-dir", str(scratch / "cache")],
                           out / "prep.log", gate_run.gate_cache.emulator_env())
    path = scratch / "stock.eeprom.bin"
    try:
        for q in ({"op": "load", "image": str(compare.STOCK), "board": "dell-up2718q", "effects": {"devices": True}},
                  {"op": "run", "ticks": 40000}, {"op": "eeprom", "path": str(path)}):
            r = server.ask(q)
            if not r["ok"]:
                raise compare.RecipeError(f"prep: {q['op']}: {r['error']}")
    finally:
        server.close()
    data = bytearray(path.read_bytes())
    for at in RECORDS:
        data[at] = BAD_VALUE
    bad = scratch / "table5.eeprom.bin"
    bad.write_bytes(data)
    return bad


def ranges_of(manifests: list[str]) -> list[tuple[int, int]]:
    out = []
    for name in manifests:
        for p in json.loads((compare.ROOT / name).read_text())["patches"]:
            base = compare.APP_BASE if p["target"] == "app" else PREFIX_BASE
            out.append((base + p["offset"], len(p["replacement"]) // 2))
    return out


DEVICES = [(0xA0000840, 0xA000084C, "settings EEPROM pins"), (0xA0000900, 0xA0000920, "HDMI EDID EEPROM pads"),
           (0xA0000800, 0xA0000A00, "board pins (power, write protect, hub)"), (0xA0001000, 0xA0001C00, "SPI flash controllers"),
           (0xA0007800, 0xA0007A00, "8051 XDATA bridge"), (0xA0007C00, 0xA0007E00, "PWM (backlight, fan)"),
           (0xA0201200, 0xA0201400, "BDMA"), (0xA0202000, 0xA0202200, "LED data DMA"), (0xA0202200, 0xA0202400, "LED MSPI"),
           (0xA0202400, 0xA0202600, "memory protect (MIU)"), (0xA0203000, 0xA0203400, "interrupts and semaphore"),
           (0xA0203800, 0xA0203A00, "OSD engine"), (0xA0205000, 0xA0206000, "scaler and 2D engine"),
           (0xA0220C00, 0xA0228000, "panel link and DP AUX"), (0xA0226000, 0xA0227000, "panel link and DP AUX"),
           (0xA022E000, 0xA022F000, "HDMI receivers"), (0xA02C0000, 0xA02C4000, "DP receivers")]


def device(key: str) -> str:
    part = key.split(":", 1)[1] if ":" in key else key
    if part.startswith("i2c/"):
        return "I2C " + part.split("/")[1]
    if part.startswith("eeprom"):
        return "settings EEPROM content"
    if part.startswith("flash"):
        return "SPI flash"
    if part.startswith("queue/"):
        return "scaler queue in DRAM (" + part.split("/")[1] + ")"
    if "0x" in part:
        at = int(part.rsplit("/", 1)[-1].split("@")[0], 16)
        named = next((n for lo, hi, n in DEVICES if lo <= at < hi), None)
        return named or f"SoC bank 0x{(at - 0xA0000000) >> 9:04x}"
    return "not a write (state, picture, reply)"


def judge_image(name: str, image: Path, manifests: list[str], suite: list, a) -> dict:
    ranges = ranges_of(manifests)
    out = folder(name)
    table = compare.register_table(out)
    if not a.refuses_requests:
        suite = [{k: v for k, v in s.items() if k != "writes_as"} for s in suite]
    results = gate.run_all(suite, image, out, a.bin, table, ranges, a)
    missing = object()

    def differences() -> tuple[list, dict]:
        diffs, noise = [], defaultdict(int)
        for s, sides in results.items():
            shifted = [k for k in sorted(sides) if k.startswith("stock") and k != "stock"]
            good = [sides["stock"]["obs"], *(sides[k]["obs"] for k in shifted if not sides[k]["errors"])]
            stock, patched, notes = gate_noise.denoise(good, sides["patched"]["obs"])
            for k, v in notes.items():
                noise[k] += len(v)
            for key in sorted(stock.keys() | patched.keys()):
                x, y = stock.get(key, missing), patched.get(key, missing)
                if x != y:
                    diffs.append({"key": key, "stock": None if x is missing else x, "patched": None if y is missing else y})
        return diffs, noise

    diffs, _ = differences()
    again = {d["key"].split("/")[0] for d in diffs}
    if again and not a.no_calibrate:
        print(f"{name}: {len(again)} scenarios differ: more stock runs", flush=True)
        gate.calibrate(results, [s for s in suite if s["name"] in again], out, a.bin, table, a)
    diffs, noise = differences()
    by_device: dict = defaultdict(list)
    for d in diffs:
        by_device[device(d["key"])].append(d)
    hits = [0] * len(ranges)
    for sides in results.values():
        for i, h in enumerate(sides["patched"]["hits"] or []):
            hits[i] += h["insns"]
    report = {"name": name, "result": "compared", "exit": 0, "problems": [], "noise": noise,
              "errors": {f"{s} {side}": r["errors"] for s, sides in results.items() for side, r in sides.items() if r["errors"]},
              "ranges": [{"addr": hex(x), "length": n, "insns": h} for (x, n), h in zip(ranges, hits)],
              "differences_by_device": {k: len(v) for k, v in sorted(by_device.items())}, "differences": by_device}
    gate_flash.apply(report, results)
    gate_persist.apply(report, results, name)
    (out / "report.json").write_text(json.dumps(report, indent=1))
    print(f"== {name}: {report['result']}; differences {report['differences_by_device']}")
    print(f"ranges never executed: {[r['addr'] for r in report['ranges'] if not r['insns']]}")
    gate_flash.show(report)
    gate_persist.show(report)
    return report


def folder(name: str) -> Path:
    if not name or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-_" for c in name):
        raise compare.RecipeError("NAME: lower-case letters, digits, - and _ only")
    out = gate.WORK / f"images-{name}"
    compare.not_tracked(out / "x.bin")
    out.mkdir(parents=True, exist_ok=True)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("images", nargs="+", help="NAME=IMAGE:PATCH.json[,PATCH.json]")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--only", nargs="+")
    ap.add_argument("--skip", nargs="+", default=[], help="scenarios left out (the dimming ones need numpy)")
    ap.add_argument("--no-calibrate", action="store_true",
                    help="no extra stock runs for differing scenarios (hours when all differ): timing noise may remain")
    ap.add_argument("--refuses-requests", action="store_true",
                    help="the image holds ddc_checks (the fixes, or the custom menu), so it refuses some requests: judge what it "
                         "stores against the `writes_as` sessions. Without this it must store what stock stores")
    ap.add_argument("--control", action="store_true", help="run stock as the image: everything must be equal")
    a = ap.parse_args()
    a.no_cache, a.trust, a.control_skew = False, False, None
    a.bin = compare.BIN
    try:
        if not (a.bin / "emu").is_file():
            compare.setup()
        compare.prepare()
        prep = folder("prep")
        suite = [s for s in scenarios(make_eeprom(a.bin, prep)) if (not a.only or s["name"] in a.only) and s["name"] not in a.skip]
        print(f"{len(suite)} scenarios", flush=True)
        reports = []
        for text in a.images:  # one image at a time: each already runs `jobs` emulators
            name, _, rest = text.partition("=")
            image, _, manifests = rest.rpartition(":")
            if not image:
                raise compare.RecipeError(f"{text!r} is not NAME=IMAGE:PATCH.json")
            reports.append(judge_image(name, compare.STOCK if a.control else Path(image).resolve(), manifests.split(","), suite, a))
    except (compare.RecipeError, KeyError, OSError, json.JSONDecodeError) as e:
        print(f"error: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    return 1 if any(r["exit"] or (a.control and r["differences"]) for r in reports) else 0


if __name__ == "__main__":
    raise SystemExit(main())
