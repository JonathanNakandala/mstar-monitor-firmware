"""Runs the Dell firmware's own six dimming stages in the emulator, on given zone statistics, one frame at a time.

Reads a TSV of per-frame zone statistics (`scene<TAB>index<TAB>avg x384<TAB>peak x384`, written by the Rust
`fald-sim` tests), boots the Dell dump in the emulator, and for each frame writes the statistics where the hardware
would and calls the stages in the firmware's order:

    blend (read the statistics, one level per zone), spatial blur, temporal filter, strength, output curve,
    LED copy with the global strength, and the routine that builds the message to the LED drivers.

Writes a TSV of the stage results (`frame` rows) with the settings read back from the machine (`params` row), so the
Rust port runs with exactly what the firmware holds.  The temporal state is reset per scene by restoring a snapshot.

`--patch FILE.toml` applies the `app` edits of a mstarfw patch (offset of the decompressed application) in memory to
the booted machine's RAM copy (RAM = offset + 0x203800) and lets the firmware load its settings again; the file on disk is
never touched.

Exit codes: 0 done, 3 unavailable (reason on stderr).  Offline; nothing here talks to a monitor.
"""

from __future__ import annotations

import argparse
import json
import os
import struct
import sys
import tempfile
import time
import tomllib
from pathlib import Path

import numpy as np

from .emulator import ROOT, Core, read_dump, unavailable

TABLE = ROOT / "emulator-rs" / "data" / "boards" / "dell-up2718q" / "registers.json"
# Two registers of the LED message hardware that the emulator's table does not list; they read as zero.
EXTRA_REGISTERS = {key: {"access": "rw", "phase": "app", "assumed_zero": True} for key in ("0xa0202010", "0xa020237c")}

B = 0x3800  # label -> run-time address
BOOT_PC, BOOT_LIMIT, CALL_LIMIT = 0x264BC1, 600_000_000, 50_000_000
APP_TO_RAM = 0x203800  # decompressed-application offset -> RAM address
ZX, ZY, N = 24, 16, 24 * 16

# Label addresses.
READ_STATS, DOWNSCALE, BLUR, TEMPORAL, STRENGTH_STAGE = 0x2D8C12, 0x2D9842, 0x2D8E63, 0x2D9670, 0x2D9DF4
CURVE, SPLIT, GLOBAL_STRENGTH, LED_SEND, LED_TICK = 0x2D8401, 0x2D9E7A, 0x2D9D6C, 0x2395BF, 0x23A896
RIU_WRITE, CONFIG_TO_REGISTERS = 0x23EC77, 0x2DA300
SET_STRENGTH, GET_STRENGTH, GET_MIN_CLAMP, GET_GLOBAL = 0x23A31A, 0x2382EF, 0x2381D4, 0x2382D7

# RAM and register places.
DRAM_ALIAS, DRAM_STATS = 0x80000000, 0x0CFC2000
PACK, ZONES_A, ZONES_B, ZONES_C, ZONES_D, U8_BUF = 0x47B000, 0x47B5F8, 0x47A3F8, 0x4791F8, 0x47D000, 0x47C000
LED_BUF, PACKET, PACKET_MAP, PACKET_LEN = 0x4776F6, 0x3BE35A, 0x3BE6EE, 800
TICK_FLAG, LEVEL_WORD, BUDGET_WORD = 0x46BA06, 0x3BEA76, 0x3BEA78
CONFIG, CURVE_TABLE, OUTPUT_CURVE_INDEX = 0x3BDF6C, 0x3BDF2C, 2
REG_BLEND = 0x2E902F3E
STRENGTH_SETTING, LEVEL_HDR, STARTUP_TICKS = 255, 0xFFFF, 24


def merged_table(directory: Path) -> Path:
    """The emulator's register table plus `EXTRA_REGISTERS`, in `directory` (EMU_REGISTERS_JSON points at it)."""
    # Text merge in the table's own one-row-per-line layout (the Rust loader's reader is strict about the format).
    rows = [f'  "{k}": {json.dumps(v, separators=(",", ":"))}' for k, v in EXTRA_REGISTERS.items()]
    path = directory / "registers.json"
    path.write_text(TABLE.read_text().rstrip().removesuffix("}").rstrip() + ",\n" + ",\n".join(rows) + "\n}\n")
    return path


class Machine:
    """The booted Dell with the LED start-up state reached; `call` takes label addresses."""

    def __init__(self, patch: Path | None = None, strength: int = STRENGTH_SETTING) -> None:
        self.core = Core(read_dump())
        self.core.run_until([BOOT_PC], BOOT_LIMIT)
        self.curve_ptr = self.u32(CURVE_TABLE + 4 * OUTPUT_CURVE_INDEX)
        if patch is not None:
            self.apply_patch(patch)
        self.call(CONFIG_TO_REGISTERS)
        self.call(SET_STRENGTH, 1, strength)  # (1, level), as the firmware calls it
        self.ticks()
        self.core.write(LEVEL_WORD, struct.pack("<H", LEVEL_HDR))
        self.snapshot = self.core.snapshot()

    def call(self, label: int, *args: int) -> int:
        """Run one firmware function; its return value (r3) is read back only when asked for with `value`."""
        self.core.call(label + B, args, CALL_LIMIT)
        return 0

    def value(self, label: int, *args: int) -> int:
        self.call(label, *args)
        return self.core.result

    def ticks(self) -> None:
        """The LED routine until the start-up state machine reaches the duty state (the timer interrupt sets the flag)."""
        for _ in range(STARTUP_TICKS):
            self.core.write(TICK_FLAG, b"\x01")
            self.call(LED_TICK)

    def settle(self) -> None:
        """The filter boots with a full-white previous output; start from rest (zeros), as the model does."""
        for _ in range(3):
            self.core.write(ZONES_B, bytes(N * 2))
            self.core.write(ZONES_C, bytes(N * 2))
            self.call(TEMPORAL, ZONES_B, ZONES_C)

    def u32(self, addr: int) -> int:
        return struct.unpack("<I", self.core.read(addr, 4))[0]

    def apply_patch(self, path: Path) -> None:
        for edit in tomllib.loads(path.read_text()).get("edit", []):
            if edit.get("target") != "app":
                raise ValueError(f"{path.name}: only target 'app' edits apply to the running RAM copy")
            old, new = bytes.fromhex(edit["old"]), bytes.fromhex(edit["new"])
            addr = int(edit["offset"]) + APP_TO_RAM
            if self.core.read(addr, len(old)) != old:
                raise ValueError(f"{path.name}: bytes at {addr:#x} are not the expected old value")
            self.core.write(addr, new)

    def restore(self) -> None:
        self.core.restore(self.snapshot)

    def zones(self, addr: int) -> list[int]:
        return list(np.frombuffer(self.core.read(addr, N * 2), "<u2").astype(np.int64))

    def settings(self) -> dict[str, int]:
        cfg = self.core.read(CONFIG, 0x50)
        return {
            "blend": 0,
            "up": cfg[0x34], "down": cfg[0x35], "low_th": cfg[0x36], "high_th": cfg[0x37], "max_speed": cfg[0x38],
            "per_zone": (cfg[0x3C] >> 7) & 1, "blur": (cfg[0x3C] >> 6) & 1,
            "w0": cfg[0x40], "w1": cfg[0x41], "w2": cfg[0x42], "w3": cfg[0x43], "w4": cfg[0x44],
            "strength": self.value(GET_STRENGTH), "min_clamp": self.value(GET_MIN_CLAMP),
            "global_strength": self.value(GET_GLOBAL), "level16": LEVEL_HDR, "budget": self.u32(BUDGET_WORD),
        }

    def curve_table(self) -> list[int]:
        return list(self.core.read(self.curve_ptr, 256))

    def packet_map(self) -> list[int]:
        tab = struct.unpack(f"<{N}H", self.core.read(PACKET_MAP, N * 2))
        return [((((t >> 8) << 4) + (t & 0xFF) - 0x11) & 0xFFFF) * 2 + 3 for t in tab]


def frame(m: Machine, offsets: list[int], avg: np.ndarray, peak: np.ndarray) -> list[list[int]]:
    """One update on the machine; the six stage results (blend, spatial, temporal, strength, curve, LED packet)."""
    c = m.core
    rows = np.zeros((ZY, 64), np.uint8)
    rows[:, :48] = np.stack([avg, peak], -1).reshape(ZY, 48)
    c.write(DRAM_ALIAS + DRAM_STATS, rows.tobytes())
    m.call(READ_STATS, PACK)
    m.call(DOWNSCALE, PACK, ZONES_A)
    out = [m.zones(ZONES_A)]
    m.call(BLUR, ZONES_A, ZONES_B)
    out.append(m.zones(ZONES_B))
    m.call(TEMPORAL, ZONES_B, ZONES_C)  # ZONES_C is the filter's previous output: later stages work on a copy
    out.append(m.zones(ZONES_C))
    c.write(ZONES_D, c.read(ZONES_C, N * 2))
    m.call(STRENGTH_STAGE, ZONES_D)
    out.append(m.zones(ZONES_D))
    m.call(CURVE, ZONES_D, m.curve_ptr)
    out.append(m.zones(ZONES_D))
    m.call(SPLIT, ZONES_D, LED_BUF, U8_BUF)
    m.call(GLOBAL_STRENGTH, LED_BUF)
    m.call(LED_SEND, LED_BUF)
    pk = c.read(PACKET, PACKET_LEN)
    out.append([pk[o] | (pk[o + 1] << 8) for o in offsets])
    return out


def run(inputs: Path, output: Path, blend: int, patch: Path | None, strength: int) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["EMU_REGISTERS_JSON"] = str(merged_table(Path(tmp)))
        m = Machine(patch, strength)
    settings = m.settings() | {"blend": blend}
    m.call(RIU_WRITE, REG_BLEND, blend)
    m.settle()
    m.snapshot = m.core.snapshot()
    offsets = m.packet_map()
    lines = ["params\t" + " ".join(f"{k}={v}" for k, v in settings.items()), "curve\t" + " ".join(map(str, m.curve_table()))]
    scene, count, spent, insns = None, 0, 0.0, 0
    for raw in inputs.read_text().splitlines():
        name, index, avg_text, peak_text = raw.split("\t")
        if name != scene:
            m.restore()
            scene = name
        avg, peak = (np.array(t.split(), np.uint8) for t in (avg_text, peak_text))
        t0, n0 = time.perf_counter(), m.core.instructions
        stages = frame(m, offsets, avg, peak)
        spent += time.perf_counter() - t0
        insns += m.core.instructions - n0
        count += 1
        lines.append(f"frame\t{name}\t{index}\t" + "\t".join(" ".join(map(str, s)) for s in stages))
    lines.append(f"summary\tupdates={count} seconds={spent:.3f} per_second={count / max(spent, 1e-9):.1f} instructions_per_update={insns // max(count, 1)}")
    output.write_text("\n".join(lines) + "\n")
    return lines[-1]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--inputs", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--strength", type=int, default=STRENGTH_SETTING, help="level given to the firmware's strength setter")
    ap.add_argument("--blend", type=int, default=0, help="2E:3E, 0 average .. 8 maximum")
    ap.add_argument("--patch", type=Path, help="mstarfw patch .toml applied in memory to the booted copy")
    ap.add_argument("--check", action="store_true", help="only report whether the runner can run")
    args = ap.parse_args(argv)
    reason = unavailable()
    if reason:
        print(f"UNAVAILABLE: {reason}", file=sys.stderr)
        return 3
    if args.check:
        return 0
    if not (args.inputs and args.out):
        ap.error("--inputs and --out are required")
    print(run(args.inputs, args.out, args.blend, args.patch, args.strength))
    return 0


if __name__ == "__main__":
    sys.exit(main())
