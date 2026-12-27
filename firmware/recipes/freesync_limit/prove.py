#!/usr/bin/env python3
"""Run the stock and the patched frame sync routine over a list of sources and compare. Emulator only.

    poetry run python -I firmware/recipes/freesync_limit/prove.py .mstarfw/patchkit/out/freesync-limit   # what patch.py built

The routine reaches registers the strict table does not list, so a private board copy under OUTDIR adds them (as they turn
up). In both images, two hardware readings are replaced by constants (the receiver's pixel clock on HDMI, and its "figures
not valid" test) and the two delay routines return at once (no timer runs here). Everything else is the stock code. The DP
receiver's totals are not supplied, so DP cases check the choice of mode and take the routine's no-figures path for the
clock. Exit 0 when every check holds."""

from __future__ import annotations

import functools
import json
import re
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "firmware/recipes"))
import compare  # noqa: E402

BOARDS = ROOT / "emulator-rs/data/boards"
TOOLS = ROOT / ".mstarfw/patchkit/bin"
ENTRY, END = 0x2233EE, 0x22408E
CLOCK, PCLK_MEASURE, VTOTAL_CHECK = 0x22322D, 0x2117E7, 0x221CD0
DELAYS = (0x245A65, 0x245A83)
WIN, INP = 0x487D0C, 0x3BEF14  # record of window 1, signal record of input 0
CAVE = range(0x375000, 0x3772B8)
LIMIT_KHZ = 576000
BATCH = 700


def mmio(reg: int) -> int:
    return 0xA0000000 + 2 * reg - (reg & 1)


def put(addr: int, fmt: str, value: int) -> dict:
    return {"addr": addr, "hex": struct.pack("<" + fmt, value).hex()}


@functools.cache
def assemble(text: str, out: Path) -> bytes:
    src, obj, raw = out / "stub.s", out / "stub.o", out / "stub.bin"
    src.write_text(f"\t.text\n{text}\n")
    subprocess.run([TOOLS / "llvm-mc", "-triple=aeon-unknown-elf", "-aeon-board=dell-up2718q", "-filetype=obj", src, "-o", obj], check=True)
    subprocess.run([TOOLS / "lld", "-flavor", "gnu", "-m", "aeonelf", "-nostdlib", "-e", "0", "--image-base=0", "-Ttext=0", "--oformat=binary", "-o", raw, obj], check=True)
    return raw.read_bytes()


@functools.cache
def returns(value: int, out: Path) -> str:
    return assemble(f"bg.movhi r3,{value >> 16:#x}\nbg.ori r3,r3,{value & 0xFFFF:#x}\nbt.jr r9", out).hex()


class Source:
    """An input signal: horizontal total, vertical total, active height, frame rate in Hz (field rate when interlaced)."""

    def __init__(self, name, htotal, vtotal, height, rate, interlaced=False):
        self.name, self.htotal, self.vtotal, self.height, self.rate, self.i = name, htotal, vtotal, height, rate, 2 if interlaced else 1

    @property
    def line_hz(self):
        return self.rate * self.vtotal / self.i

    @property
    def clock_khz(self):  # what mode 8 asks the output clock to be
        return self.line_hz * 4000 * 2160 * self.i / self.height / 1000

    @property
    def wanted(self):
        """What the patch should do with a FreeSync source, from the timing itself and not from the patch's arithmetic."""
        return "within" if 48.9 <= self.rate <= 62.2 and self.clock_khz <= LIMIT_KHZ * 1.0005 else "outside"


SOURCES = [
    *(Source(f"2160p{r}", 4000, 2222, 2160, r) for r in (24, 30, 48, 50, 59.94, 60, 61, 62)),
    *(Source(f"2160p{r}", 4000, 2222, 2160, r) for r in (63, 64, 65, 72, 75, 86)),
    Source("2160p60-cta", 4400, 2250, 2160, 60),
    Source("2160p24-cta", 5500, 2250, 2160, 24),
    Source("1440p60", 2720, 1481, 1440, 60),
    Source("1080p60", 2200, 1125, 1080, 60),
    Source("1080p50", 2640, 1125, 1080, 50),
    Source("1080p75", 2640, 1125, 1080, 75),
    Source("1080p60-vt1250", 2200, 1250, 1080, 60),
    Source("1080i60", 2200, 1125, 1080, 60, interlaced=True),
    Source("900p60", 1800, 1000, 900, 60),
    Source("720p60", 1650, 750, 720, 60),
    Source("1024p75", 1688, 1066, 1024, 75),
    Source("480p60", 800, 525, 480, 59.94),
    # a variable source: line timing of a 75 Hz mode, running at 50 Hz because the frame is stretched
    Source("2160p-vrr75-at50", 4000, 3333, 2160, 50),
    # the floor: fixed modes (clock scaled with the rate) and stretched frames (line rate of 60 Hz)
    *(Source(f"2160p{r}-edge", 4000, 2222, 2160, r) for r in (47, 47.952, 48, 49)),
    *(Source(f"2160p-vrr60-at{r}", 4000, round(133320 / r), 2160, r) for r in (40, 47, 48, 49, 58)),
    Source("2160p30", 4000, 2222, 2160, 30),
    Source("2160p30-cta", 4400, 2250, 2160, 30),
    Source("1080p24", 2750, 1125, 1080, 24),
    Source("1080p30", 2200, 1125, 1080, 30),
    Source("1080p48", 2200, 1125, 1080, 48),
    Source("1080i50", 2640, 1125, 1080, 50, interlaced=True),
    Source("1080i48", 2640, 1125, 1080, 48, interlaced=True),
    # one that is slow now but has the line timing of the stock 60 Hz mode
    Source("2160p-vrr60-at50", 4000, 2666, 2160, 50),
]
FLAGS = {"other": 0, "hdmi": 0x408, "dp": 0x20}


def vector(src: Source, mode: int, prior: int, link: str, out: Path, *, pclk_khz=None, name="") -> dict:
    period = round(12e6 / src.line_hz)
    mem = [put(WIN + 8, "I", 2), put(WIN + 0xC, "B", 1), put(WIN + 0xD, "B", prior), put(WIN + 0x1D, "B", 0), put(WIN + 0x26, "H", src.height),
           put(INP + 4, "I", FLAGS[link]), put(INP + 0x1C, "B", 0x10 if src.i == 2 else 0), put(INP + 0x1E, "H", period),
           put(INP + 0x20, "H", src.vtotal), put(INP + 0x44, "B", 0), put(INP + 0x5C, "B", 0), put(INP + 0x5D, "B", 1)]
    ticks = round(12e6 / src.rate)
    mem += [put(mmio(0x111542 + i), "B", ticks >> (8 * i) & 0xFF) for i in range(3)]
    for reg, value in ((0x130250, src.htotal), (0x13023E, src.vtotal // src.i)):  # input totals as the routine reads them
        mem += [put(mmio(reg), "B", value & 0xFF), put(mmio(reg + 1), "B", value >> 8)]
    mem += [{"addr": a, "hex": assemble("bt.jr r9", out).hex()} for a in DELAYS]
    if link != "other":
        pclk = src.clock_khz * src.htotal * src.height / src.i / (4000 * 2160) if pclk_khz is None else pclk_khz
        mem += [{"addr": PCLK_MEASURE, "hex": returns(round(pclk / 10), out)}, {"addr": VTOTAL_CHECK, "hex": returns(0, out)}]
    return {"name": name or f"{src.name} {link} mode {mode} after {prior}", "entry": ENTRY, "args": [mode, 1], "mem": mem,
            "limit": 3_000_000, "callees": {str(CLOCK): {"nargs": 1}}}


def table(rows: dict) -> str:
    return "{\n" + ",\n".join(f"  {json.dumps(k)}: {json.dumps(v, separators=(',', ':'))}" for k, v in rows.items()) + "\n}\n"


def run(vectors: list, pokes: list, tag: str, out: Path) -> list[dict]:
    """Run in batches. RAM loads are dropped as the rows arrive: kept, the traces do not fit in memory."""
    cave = [[CAVE.start, CAVE.stop]] if pokes else []
    path, gaps_file, board_file = out / f"prove_{tag}.json", out / "prove_gaps.json", out / "prove_board.json"
    plain = {"access": "rw", "phase": "app", "assumed_zero": True}
    if not gaps_file.exists():
        seen = [mmio(r) for r in (0x111542, 0x111543, 0x111544, 0x13023E, 0x13023F, 0x130250, 0x130251)]
        gaps_file.write_text(table({f"{a:#x}": plain for a in seen}))
    board = json.loads((BOARDS / "dell-up2718q.json").read_text())
    board["registers"]["table"] = str(ROOT / board["registers"]["table"])
    board["registers"]["extra"] = [str(BOARDS / e) for e in board["registers"]["extra"]] + [str(gaps_file.resolve())]
    board_file.write_text(json.dumps(board))
    rows, at = [], 0
    while at < len(vectors):
        batch = vectors[at : at + BATCH]
        path.write_text(json.dumps([{**v, "pokes": pokes, "ranges": [[ENTRY, END], *cave]} for v in batch]))
        cmd = [TOOLS / "function_trace", "run", compare.STOCK, path, "--board", board_file]
        got, new = [], set()
        with (out / f"prove_{tag}_stderr.txt").open("w+") as err, subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, text=True) as proc:
            for line in proc.stdout:
                row = json.loads(line)
                row["events"] = [e for e in row["events"] if e[0] != "R" and not (e[0] == "W" and e[1] in CAVE)]
                new.update(re.findall(r"unknown register (0x[0-9a-f]+)", row["fault"] or ""))
                got.append(row)
                if len(got) % 50 == 0:
                    print(f"{tag}: {len(got)} rows", file=sys.stderr, flush=True)
            code = proc.wait()
            err.seek(0)
            tail = err.read()[-1500:]
        new.update(re.findall(r"unknown register (0x[0-9a-f]+)", tail) if code else [])
        if new:
            gaps = json.loads(gaps_file.read_text())
            if new <= gaps.keys():
                raise SystemExit(f"register gaps not taken: {new}")
            gaps_file.write_text(table(gaps | dict.fromkeys(sorted(new), plain)))
            continue
        if code:
            raise SystemExit(tail)
        rows += got
        at += BATCH
        print(f"{tag}: {len(rows)} of {len(vectors)}", file=sys.stderr, flush=True)
    return rows


def registers(row):
    return [e for e in row["events"] if e[0] in ("MR", "MW")]


def stores(row):
    return [e for e in row["events"] if e[0] == "W"]


def writes(row):
    return [e for e in row["events"] if e[0] == "MW"]


def all_seen(row):
    return row["events"]


def clock_asked(row):
    got = [e[2][0] for e in row["events"] if e[0] == "C" and e[1] == CLOCK]
    return got[-1] if got else None


def main() -> int:
    compare.prepare()
    out = Path(sys.argv[1]).resolve()
    pokes = [{"addr": p["addr"], "old": p["old"], "hex": p["new"]} for p in json.loads((out / "pokes.json").read_text())]
    cases, kinds = [], []
    for src in SOURCES:
        for link in FLAGS:
            for prior in (0, 5, 8) if link == "hdmi" else (0,):
                cases.append(vector(src, 8, prior, link, out))
                kinds.append((src.wanted, src, link, prior, len(cases) - 1, None))
    for src in SOURCES:
        for link in ("hdmi",) if src.name not in ("2160p24", "2160p60", "2160p75") else tuple(FLAGS):
            for mode in (0, 5, 6, 9):
                for prior in (0, 8) if (link, mode) == ("hdmi", 0) else (0,):
                    cases.append(vector(src, mode, prior, link, out))
                    kinds.append(("not-freesync", src, link, prior, len(cases) - 1, None))
    # stock mode 0 for every over-limit mode 8 case: what a non-FreeSync source gets
    for k, (kind, src, link, prior, i, _) in enumerate(kinds):
        if kind == "outside":
            cases.append(vector(src, 0, prior, link, out, name=f"ref {cases[i]['name']}"))
            kinds[k] = (kind, src, link, prior, i, len(cases) - 1)
    # the measured pixel clock disagrees with the signal record: only the clock limit can act
    base = Source("2160p60", 4000, 2222, 2160, 60)
    clamp = [vector(base, 8, 0, "hdmi", out, pclk_khz=p, name=f"clamp {p}") for p in (533280, 575990, 576010, 594000, 666650)]
    first_clamp = len(cases)
    cases += clamp

    with ThreadPoolExecutor(2) as pool:  # two emulator processes
        jobs = [pool.submit(run, cases, hooks, tag, out) for hooks, tag in (([], "stock"), (pokes, "patched"))]
        stock, new = (j.result() for j in jobs)
    problems, counts, shown = [], {}, []
    for row, y in zip(stock, new):
        if y["abi"] and not row["abi"] or row["fault"] or y["fault"] or {s["kind"] for s in y["stack"]} - {s["kind"] for s in row["stack"]}:
            problems.append(f"{y['name']}: stock fault {row['fault']}, patched fault {y['fault']}, abi {y['abi']}")
    for kind, src, link, prior, i, ref in kinds:
        x, y = stock[i], new[i]
        counts[kind] = counts.get(kind, 0) + 1
        if kind in ("within", "not-freesync"):
            if all_seen(x) != all_seen(y):
                problems.append(f"{x['name']}: differs from stock")
        else:
            r = stock[ref]
            if prior == 8 and not writes(y):
                problems.append(f"{x['name']}: outside the limits after mode 8 and nothing reprogrammed")
            if registers(y) != registers(r):
                problems.append(f"{x['name']}: register accesses differ from stock mode 0")
            if stores(y) != stores(r):
                problems.append(f"{x['name']}: RAM stores differ from stock mode 0")
            if link != "dp" and prior == 0 and (clock_asked(x) is None or abs(clock_asked(x) - src.clock_khz) > src.clock_khz * 0.02):
                problems.append(f"{x['name']}: stock asks {clock_asked(x)}, the timing needs {src.clock_khz:.0f}")
            if (clock_asked(y) or 0) > LIMIT_KHZ:
                problems.append(f"{x['name']}: clock {clock_asked(y)}")
        if kind != "not-freesync" and prior == 0:
            shown.append((src.name, link, src.rate, round(src.clock_khz), kind, clock_asked(x), clock_asked(y)))
    for k, v in enumerate(clamp):
        x, y = stock[first_clamp + k], new[first_clamp + k]
        a, b = clock_asked(x), clock_asked(y)
        if a is None or b != min(a, LIMIT_KHZ):
            problems.append(f"{v['name']}: stock asks {a}, patched {b}")
        if a is not None and a <= LIMIT_KHZ and all_seen(x) != all_seen(y):
            problems.append(f"{v['name']}: differs below the limit")
        shown.append((v["name"], "hdmi", 60, None, "clamp", a, b))
    print("source | link | rate, Hz | clock of the timing, kHz | class | stock asks | patched asks")
    for row in shown:
        print(*row, sep=" | ")
    print(f"{len(cases)} cases, {counts}, clamp {len(clamp)}; problems: {len(problems)}")
    print(*problems[:20], sep="\n")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
