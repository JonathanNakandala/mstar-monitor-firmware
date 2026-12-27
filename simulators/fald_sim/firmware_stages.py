"""Run the Dell firmware's own dimming stages in the emulator and compare them with the Python model.

The booted UP2718Q machine (loader main loop reached at 0x264BC1) is asked to run, one at a time, the
four zone-map stages that `algorithm.py` models: the output curve (0x2d8401), the 5-tap spatial blur
(0x2d8e63), the strength stage (0x2d9df4) and the temporal filter (0x2d9670).  A disassembler
shows the functions 0x3800 (LABEL_BASE) below the address they run at.

Needs a dump of your own Dell and the emulator's library; `unavailable()` says why when either is
missing.  Only reads the dump; nothing here touches a monitor.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

import numpy as np

from . import firmware
from .algorithm import Params, TemporalFilter, apply_curve, apply_strength, spatial_blur
from .emulator import Core, read_dump, unavailable

__all__ = ["run_stage_checks", "unavailable"]

LABEL_BASE = 0x3800
BOOT_PC = 0x264BC1
BOOT_LIMIT = 600_000_000
CALL_LIMIT = 50_000_000
GRID = (16, 24)  # rows, columns of zones
ZONE_BYTES = GRID[0] * GRID[1] * 2

# Function addresses (add LABEL_BASE to call).
CONFIG_TO_REGISTERS = 0x2DA300
OUTPUT_CURVE = 0x2D8401
SPATIAL_BLUR = 0x2D8E63
STRENGTH_STAGE = 0x2D9DF4
TEMPORAL = 0x2D9670
SET_STRENGTH = 0x23A31A
GET_STRENGTH = 0x2382EF
GET_MIN_CLAMP = 0x2381D4

# Zone buffers in the loaded image's RAM, and the table of output-curve pointers.
ZONES_A = 0x47B5F8
ZONES_B = 0x47A3F8
ZONES_C = 0x4791F8
CURVE_TABLE = 0x3BDF2C
CURVE_INDEX = 2
BLUR_TAPS = (92, 48, 34, 0, 0)
STRENGTHS = (255, 128, 100)


@dataclass
class StageResult:
    stage: str
    case: str
    equal: bool
    instructions: int
    detail: str = ""


@dataclass
class Report:
    results: list[StageResult] = field(default_factory=list)
    temporal_frames: int = 0
    temporal_mismatches: int = 0
    temporal_insns: tuple[int, int] = (0, 0)

    def failures(self) -> list[StageResult]:
        return [r for r in self.results if not r.equal]

    def instructions_per_stage(self) -> dict[str, tuple[int, int]]:
        """stage -> (min, max) instructions over every call of that stage."""
        out: dict[str, list[int]] = {}
        for r in self.results:
            out.setdefault(r.stage, []).append(r.instructions)
        out["temporal"] = list(self.temporal_insns)
        return {k: (min(v), max(v)) for k, v in out.items()}

    def lines(self) -> list[str]:
        rows = [f"{r.stage:9s} {r.case:14s} {'equal' if r.equal else 'DIFFERS':7s} {r.instructions:>8d} insns {r.detail}" for r in self.results]
        rows.append(
            f"temporal  {self.temporal_frames} frames, {self.temporal_mismatches} mismatching, "
            f"insns {self.temporal_insns[0]}..{self.temporal_insns[1]}"
        )
        return rows


class Stages:
    """The booted Dell machine plus helpers to run one stage on a zone map."""

    def __init__(self) -> None:
        self.core = Core(read_dump())
        self.core.run_until([BOOT_PC], BOOT_LIMIT)
        self.fw = firmware.load()

    def call(self, label: int, *args: int) -> tuple[int, int]:
        c = self.core
        n0 = c.instructions
        c.call(label + LABEL_BASE, args, CALL_LIMIT)
        return c.result, c.instructions - n0

    def u32(self, addr: int) -> int:
        return struct.unpack("<I", self.core.read(addr, 4))[0]

    def put(self, addr: int, zones) -> None:
        self.core.write(addr, np.asarray(zones, "<u2").tobytes())

    def get(self, addr: int) -> np.ndarray:
        return np.frombuffer(self.core.read(addr, ZONE_BYTES), "<u2").astype(np.int64).reshape(GRID)


def scenes() -> dict[str, np.ndarray]:
    cube = np.zeros(GRID, np.int64)
    cube[7:10, 11:14] = 0xFF00
    cube[2, 3] = 0x4000
    cube[12:15, 18:21] = 0x8000
    rnd = np.random.default_rng(1).integers(0, 0xFF01, GRID)
    return {"cube": cube, "random": rnd}


def run_stage_checks() -> Report:
    """Every stage against the Python model; the report lists each comparison."""
    s = Stages()
    rep = Report()
    s.call(CONFIG_TO_REGISTERS)  # programs thresholds, rise/fall and curve pointers from the image's config
    curve_ptr = s.u32(CURVE_TABLE + 4 * CURVE_INDEX)
    scn = scenes()
    for name, z in scn.items():
        s.put(ZONES_A, z)
        n = s.call(OUTPUT_CURVE, ZONES_A, curve_ptr)[1]
        rep.results.append(StageResult("curve", name, np.array_equal(s.get(ZONES_A), apply_curve(z, s.fw.output_curves[CURVE_INDEX])), n))

        s.put(ZONES_A, z)
        s.put(ZONES_B, z * 0)
        n = s.call(SPATIAL_BLUR, ZONES_A, ZONES_B)[1]
        want = spatial_blur(z, BLUR_TAPS)
        got = s.get(ZONES_B)
        rep.results.append(StageResult("blur", name, np.array_equal(got, want), n, f"maxdiff {np.abs(got - want).max()}"))

        for strength in STRENGTHS:
            s.call(SET_STRENGTH, strength)
            effective = s.call(GET_STRENGTH)[0]
            min_clamp = s.call(GET_MIN_CLAMP)[0]
            s.put(ZONES_A, z)
            n = s.call(STRENGTH_STAGE, ZONES_A)[1]
            want = apply_strength(z, effective, min_clamp)
            rep.results.append(
                StageResult("strength", f"{name} s={strength}", np.array_equal(s.get(ZONES_A), want), n, f"effective {effective} min_clamp {min_clamp}")
            )

    # Temporal filter: settle on zeros, then a step up, a step down and a mid-level hold.
    zero = np.zeros(GRID, np.int64)
    for _ in range(3):
        s.put(ZONES_B, zero)
        s.put(ZONES_C, zero)
        s.call(TEMPORAL, ZONES_B, ZONES_C)
    cube = scn["cube"]
    seq = [cube] * 40 + [zero] * 40 + [zero + 0x8000] * 10
    tf, params = TemporalFilter(), Params()
    counts: list[int] = []
    bad = 0
    for frame in seq:
        s.put(ZONES_B, frame)
        counts.append(s.call(TEMPORAL, ZONES_B, ZONES_C)[1])
        if not np.array_equal(s.get(ZONES_C), tf.step(frame, params)):
            bad += 1
    rep.temporal_frames, rep.temporal_mismatches, rep.temporal_insns = len(seq), bad, (min(counts), max(counts))
    return rep
