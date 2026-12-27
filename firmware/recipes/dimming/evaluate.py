#!/usr/bin/env python3
"""Run the patched dimming path of the real firmware in the Rust core, against stock and against a model of it.

    poetry run python firmware/recipes/dimming/evaluate.py BUILD_DIR [--out FILE.json]

BUILD_DIR holds pokes.json from build_dimming.py (.mstarfw/patchkit/out/dimming). The Dell dump is booted, the pokes are written to the RAM copy, HDR
backlight mode is set as `fald_sim.firmware_runner` does, and every update is one call of the stock dimming routine, so the
four patched calls run where they really are. Picture statistics come from the `fald_sim.video` scenes; the result is
read from the LED packet. Needs the Dell dump. Nothing here talks to a monitor.
"""

import argparse
import dataclasses
import json
import os
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "simulators"), str(ROOT / "firmware/recipes")]
import compare  # noqa: E402

from fald_sim import algorithm as alg  # noqa: E402
from fald_sim import algorithms as a  # noqa: E402
from fald_sim import firmware, patterns, video  # noqa: E402
from fald_sim import firmware_runner as fr  # noqa: E402

MODE_WORD = 0x533550
SETTINGS_PTR = 0x3BFD70
MODES = {"stock": 0, "fast": 0x44494D01, "boost": 0x44494D02}
JUNK = (0xFFFFFFFF, 0x44494D00, 0x44494D03, 0x014D4944, 0x12345678)
HEAP_WORD = 0x469CD4  # reserve_heap: it only acts at start-up, and these changes go into a started machine
CUT_LOW, CUT_SHIFT = 24 << 8, 13
ZONES = 384
BUDGET, FULL = 190080, 1600


class Fast(a.Algorithm):
    """dimming.c in the model."""

    params = alg.Params(up=192, down=240)

    def temporal(self, z):
        prev = self.filter.previous
        over = min(max(int(np.abs(z - prev).sum()) // ZONES - CUT_LOW, 0), 1 << CUT_SHIFT)
        if over:
            self.filter.previous = prev + (((z - prev) * over) >> CUT_SHIFT)
        return self.filter.step(z, self.p)


class Boost(Fast):
    def target(self, stats):
        z = alg.blend(stats.avg, stats.max, self.p.blend)
        z = np.maximum(z, np.minimum(stats.max << 8, stats.avg << 9))
        return alg.spatial_blur(z, self.p.weights)


def model_class(mode: str, vivid: bool):
    base = {"stock": a.Algorithm, "fast": Fast, "boost": Boost}[mode]
    if not vivid:
        return base
    fade = base.params
    return type(
        "Vivid" + mode,
        (base,),
        {"params": alg.Params(blend=8, output_curve=1, up=fade.up, down=fade.down)},
    )


class Bench:
    """One booted machine, patched or not; `frame` is one update."""

    def __init__(self, pokes: list, vivid: bool = False) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["EMU_REGISTERS_JSON"] = str(fr.merged_table(Path(tmp)))
            self.m = fr.Machine()
        for p in pokes:
            old = bytes.fromhex(p["old"])
            if self.m.core.read(p["addr"], len(old)) != old:
                raise SystemExit(f"stock bytes differ at {p['addr']:#x}")
            self.m.core.write(p["addr"], bytes.fromhex(p["new"]))
        at = (
            self.m.u32(SETTINGS_PTR) + 0xC3C
        )  # bit 7 Smart HDR, bit 4 Vivid (as vpanel sets it); the dump has its own
        flags = self.m.core.read(at, 1)[0] & ~0x10
        self.m.core.write(at, bytes([flags | 0x80 | (0x10 if vivid else 0)]))
        self.offsets = self.m.packet_map()
        self.black = np.zeros(ZONES, np.uint8)
        for _ in range(8):
            self.frame(self.black, self.black)
        self.rest = self.m.core.snapshot()

    def set_mode(self, word: int) -> None:
        self.m.core.write(MODE_WORD, struct.pack("<I", word))

    def reset(self) -> None:
        self.m.core.restore(self.rest)

    def frame(self, avg, peak) -> tuple:
        """(duty bytes on the wire, instructions of the whole tick)."""
        c = self.m.core
        rows = np.zeros((16, 64), np.uint8)
        rows[:, :48] = np.stack(
            [np.asarray(avg, np.uint8).ravel(), np.asarray(peak, np.uint8).ravel()], -1
        ).reshape(16, 48)
        c.write(fr.DRAM_ALIAS + fr.DRAM_STATS, rows.tobytes())
        c.write(fr.TICK_FLAG, b"\x01")
        before = c.instructions
        self.m.call(fr.LED_TICK)
        packet = c.read(fr.PACKET, fr.PACKET_LEN)
        duty = np.array([packet[o] | (packet[o + 1] << 8) for o in self.offsets], np.int64)
        return duty, c.instructions - before

    def run(self, stats: list, word: int) -> tuple:
        self.reset()
        self.set_mode(word)
        out = [self.frame(s.avg, s.max) for s in stats]
        return np.array([d for d, _ in out]), np.array([n for _, n in out])


def model_duty(fw, mode: str, vivid: bool, stats: list) -> np.ndarray:
    """The model's duty bytes for the same sequence, from the same rest state as `Bench` (black pictures)."""
    algo = model_class(mode, vivid)(fw)
    black = video.VFrame(patterns.blank())
    for _ in range(8):
        algo.step(black)
    return np.array([algo.step(s).ravel() >> 4 for s in stats])


def adversarial() -> list:
    """Statistics no picture need produce: full, empty, checkerboards, peak without average, random, and jumps."""
    rng = np.random.default_rng(5)
    full, none = np.full(ZONES, 255), np.zeros(ZONES, np.int64)
    check = np.indices((16, 24)).sum(0).ravel() % 2 * 255
    sets = [
        (full, full),
        (none, full),
        (full, none),
        (check, check),
        (255 - check, 255 - check),
        (none, none),
        (np.full(ZONES, 128), full),
        (np.full(ZONES, 82), full),
    ]
    sets += [(rng.integers(0, 256, ZONES), rng.integers(0, 256, ZONES)) for _ in range(40)]
    out = []
    for i, (avg, peak) in enumerate(sets):
        hold = 90 if i < 8 else 3
        out += [
            argparse.Namespace(
                avg=np.asarray(avg).reshape(16, 24), max=np.asarray(peak).reshape(16, 24)
            )
        ] * hold
    return out


def step_times(bench: Bench, word: int) -> dict:
    """Black, a 4 x 4 zone white square for 180 updates, black: updates to 90 % up and to 10 % down."""
    on = video.VFrame(patterns.box(1920, 1080, 640, 540))
    off = video.VFrame(patterns.blank())
    duty, _ = bench.run([off] * 3 + [on] * 180 + [off] * 180, word)
    centre = duty[:, 7 * 24 + 11]
    rise, fall = centre[3:183], centre[183:]
    first = lambda c: int(np.flatnonzero(c)[0]) if c.any() else None  # noqa: E731
    top = int(rise[-1])
    return {
        "final": top,
        "rise_90_updates": first(rise >= 0.9 * top),
        "fall_90_updates": first(fall <= 0.1 * top),
    }


def settled(stock: Bench, patched: Bench, vivid_stock: Bench) -> dict:
    """Still pictures held 500 updates: Fast against stock, and Boost against the same machine's stock Vivid."""
    rng = np.random.default_rng(11)
    pictures = [video.VFrame(patterns.window(n)) for n in (1, 4, 10, 25, 50, 100)]
    pictures += [video.VFrame(f()) for f in (patterns.STILLS["dot100"], patterns.subtitle)]
    for _ in range(6):
        peak = rng.integers(0, 256, ZONES) * (rng.random(ZONES) < 0.15)
        avg = (peak * rng.random(ZONES)).astype(np.int64)
        pictures.append(argparse.Namespace(avg=avg.reshape(16, 24), max=peak.reshape(16, 24)))
    out = {
        "pictures": len(pictures),
        "fast_differs_from_stock": 0,
        "boost_zones_above_vivid": 0,
        "boost_above_vivid_by": 0,
    }
    for f in pictures:
        seq = [f] * 500
        base, fast, boost, vivid = (
            b.run(seq, w)[0][-1]
            for b, w in (
                (stock, 0),
                (patched, MODES["fast"]),
                (patched, MODES["boost"]),
                (vivid_stock, 0),
            )
        )
        out["fast_differs_from_stock"] += int((fast != base).any())
        if (
            max(boost.sum(), vivid.sum()) < BUDGET // 16 - ZONES
        ):  # neither picture at the power limit
            out["boost_zones_above_vivid"] += int((boost > vivid).sum())
            out["boost_above_vivid_by"] = max(
                out["boost_above_vivid_by"], int((boost - vivid).max())
            )
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("build", type=Path)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    compare.prepare()
    pokes = [p for p in json.loads((args.build / "pokes.json").read_text()) if p["addr"] != HEAP_WORD]
    fw = firmware.load(compare.APP)
    scenes = {name: video.build(name) for name in video.SCENES}
    scenes["adversarial"] = adversarial()
    result: dict = {}
    for vivid in (False, True):
        look = "vivid" if vivid else "normal"
        stock, patched = Bench([], vivid), Bench(pokes, vivid)
        # The output curves as the machine holds them: curve 2 is loaded from EEPROM, which the emulator has not.
        tables = list(fw.output_curves)
        for i in (1, 2):
            at = stock.m.u32(fr.CURVE_TABLE + 4 * i)
            tables[i] = np.frombuffer(stock.m.core.read(at, 256), np.uint8).astype(np.int64)
        held = dataclasses.replace(fw, output_curves=tuple(tables))
        rows: dict = {"steps": {m: step_times(patched, w) for m, w in MODES.items()}, "scenes": {}}
        for name, seq in scenes.items():
            base, base_insns = stock.run(seq, 0)
            row: dict = {}
            # Stock mode, and junk in the mode word, against the unpatched image.
            for word in (0, *(JUNK if name in ("cuts", "adversarial") else ())):
                got, insns = patched.run(seq, word)
                row.setdefault("stock_mode_updates_differing", 0)
                row["stock_mode_updates_differing"] += int((got != base).any(1).sum())
                if word == 0:
                    row["stock_mode_extra_instructions"] = int((insns - base_insns).max())
            for mode, word in MODES.items():
                duty, insns = (base, base_insns) if mode == "stock" else patched.run(seq, word)
                # The wire carries duty >> 4; the model is compared on that.
                want = model_duty(held, mode, vivid, seq)
                row[mode] = {
                    "differs_from_model": int((duty != want).any(1).sum()),
                    "max_byte": int(duty.max()),
                    "max_byte_sum": int(duty.sum(1).max()),
                    "mean_byte": round(float(duty.mean()), 3),
                    "zone_updates_above_90": int((duty >= 90).any(1).sum()),
                    "instructions_mean": int(insns.mean()),
                    "instructions_max": int(insns.max()),
                }
            row["updates"] = len(seq)
            rows["scenes"][name] = row
            print(look, name, json.dumps(row), flush=True)
        print(look, json.dumps(rows["steps"]), flush=True)
        if not vivid:
            rows["settled"] = settled(stock, patched, Bench([], True))
            print("settled", json.dumps(rows["settled"]), flush=True)
        result[look] = rows
    if args.out:
        args.out.write_text(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
