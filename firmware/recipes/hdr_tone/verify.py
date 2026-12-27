#!/usr/bin/env python3
"""The tables the patched firmware programs, stock against patched in `emu serve`. Emulator only.

    poetry run python -I compiler/patchkit/patch.py firmware/recipes/hdr_tone/patch.toml
    poetry run python -I firmware/recipes/hdr_tone/verify.py

LUT 0 is read from the download records the firmware leaves at 0x80ca5000, not from the patch's buffers. The source sends
the static metadata each case names. Exit 1 if a check fails."""

import hashlib
import importlib.util
import json
import math
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "firmware/recipes"))
import compare  # noqa: E402

HERE = Path(__file__).resolve().parent
BIN = compare.BIN
POKES = ROOT / ".mstarfw/patchkit/out/hdr-tone/pokes.json"
OUT = compare.out_dir("hdr-tone-verify")
FULL, CHOICE, REAPPLY, BUILDER, BUILDER_RET = 0xFFF00000, 0x533544, 0x4735E4, 0x2B733A, 0x2B54D3
BASE = 0xA02C5040  # DisplayPort DRM packet page of receiver 1
NITS = (1, 10, 100, 200, 400, 600, 800, 1000, 1174, 1500, 2000, 4000, 10000)
FAILED: list = []


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


check = load("tone_check", HERE / "check.py")
tables, hlg = check.tables, check.hlg


def expect(ok, what):
    if not ok:
        FAILED.append(what)
        print("FAILED:", what)


def events(hdr, master, cll):
    """The lowered events of a DisplayPort HDR source, with its DRM InfoFrame bytes replaced."""
    doc = {"schema": "emu.source/1", "board": "dell-up2718q", "devices": {"d": {"kind": "pc", "link": "dp"}},
           "ports": {"dp1": "d"}, "signals": {"s": {"timing": "cta:97", "hdr": hdr, "colorimetry": "bt2020"}},
           "timeline": [{"at": {"ticks": 0}, "do": "plug", "port": "dp1", "signal": "s"}]}
    path = OUT / "source.json"
    path.write_text(json.dumps(doc))
    run = subprocess.run([str(BIN / "emu"), "source", "lower", str(path)], capture_output=True, text=True, check=True)
    low = json.loads(run.stdout)
    words = [35400, 14600, 8500, 39850, 6550, 2300, 15635, 16450, master, 50, cll, 400 if cll >= 400 else cll]
    data = bytes([0, 1, 2 if hdr == "hdr10" else 3, 0]) + struct.pack("<12H", *words)
    new = {BASE + 2 * k - (k & 1): v for k, v in enumerate(data)}
    for e in low["events"]:
        e["rows"] = [r for r in e["rows"] if r[0] not in new] + [[a, v] for a, v in new.items()]
    return low


class Serve:
    def __init__(self, image, tag, mode="vivid", hdr="hdr10", master=1000, cll=1000):
        scratch = OUT / f"serve_{tag}"
        scratch.mkdir(exist_ok=True)
        self.s = compare.Lines([str(BIN / "emu"), "serve", "--scratch", str(scratch), "--cache-dir", str(compare.WORK / "boot-cache")],
                               OUT / f"{tag}.log")
        self.ask("load", image=str(image), board="dell-up2718q", settings=f"emulator-rs/data/settings/dell-hdr-{mode}.json")
        self.ask("events", schedule=events(hdr, master, cll))
        self.ask("run", ticks=30000)

    def ask(self, op, **fields):
        r = self.s.ask({"op": op, **fields})
        if not r.get("ok"):
            raise compare.RecipeError(f"{op}: {r.get('error')}")
        return r.get("result")

    def mem(self, addr, n):
        return bytes.fromhex("".join(self.ask("mem", address=addr + i, length=min(1024, n - i))["hex"] for i in range(0, n, 1024)))

    def lut(self):
        return tables.lut0(self.mem(tables.RECORDS, tables.RECORD_BYTES))

    def set(self, value):
        """VCP EF over DDC/CI, then time for the periodic HDR task to rebuild."""
        self.ask("ddc", payload=f"03ef00{value:02x}", allow_writes=True)
        self.ask("run", ticks=8000)
        expect(self.mem(CHOICE, 1)[0] == value, f"VCP EF = {value:#x} not stored")

    def calls(self):
        return self.ask("counter", action="read")["counters"][0]["calls"]

    def builder_instructions(self, value):
        """Instructions of one LUT 0 build with the setting at `value` (rebuild asked as a Set does)."""
        for pc in (BUILDER, BUILDER_RET):
            self.ask("break", action="set", pc=pc, stop=True)
        self.ask("write_mem", address=CHOICE, hex=f"{value:02x}")
        self.ask("write_mem", address=REAPPLY, hex="01")
        marks = []
        for _ in range(2):
            r = self.ask("run_until", ticks=100000, until=[{"kind": "halt"}])
            expect(r["reason"] == "break", f"builder not reached ({r['reason']})")
            marks.append(int(self.ask("regs")["icount"]))
        self.ask("break", action="clear_all")
        self.ask("run", ticks=2000)
        return marks[1] - marks[0]

    def close(self):
        self.s.close()


def sha(lut):
    return hashlib.sha256(struct.pack("<512I", *lut)).hexdigest()[:12]


def at(lut, x):
    xs = check.positions()
    for i in range(511):
        if xs[i] <= x <= xs[i + 1]:
            f = 0 if xs[i + 1] == xs[i] else (x - xs[i]) / (xs[i + 1] - xs[i])
            return (lut[i] + (lut[i + 1] - lut[i]) * f) / FULL
    return lut[511] / FULL


def pq_signal(nits):
    m1, m2, c1, c2, c3 = 2610 / 16384, 2523 / 32, 3424 / 4096, 2413 / 128, 2392 / 128
    y = (nits / 10000) ** m1
    return ((c1 + c2 * y) / (1 + c3 * y)) ** m2


def table(title, columns):
    """LUT 0 output as a fraction of full scale (what the fixed stages after it see)."""
    print(f"\n{title}\n| content nit | " + " | ".join(columns) + " |\n|---|" + "---|" * len(columns))
    for n in NITS:
        print(f"| {n} | " + " | ".join(f"{at(lut, pq_signal(n)):.4f}" for lut in columns.values()) + " |")


def hdr10_cases(patched):
    cases = ((1000, 1000), (600, 600), (4000, 4000), (4000, 1500), (4000, 800), (4000, 0), (10000, 10000), (65535, 0))
    luts = {}
    for master, cll in cases:
        key = f"{master}/{cll}"
        for tag, image in (("stock", compare.STOCK), ("patched", patched)):
            s = Serve(image, f"{tag}-{master}-{cll}", master=master, cll=cll)
            luts[tag, key, 0] = s.lut()
            if tag == "patched":
                for v in (1, 2):
                    s.set(v)
                    luts[tag, key, v] = s.lut()
                s.set(0)
                expect(sha(s.lut()) == sha(luts["stock", key, 0]), f"{key}: back to 0 is not stock")
            s.close()
        expect(sha(luts["patched", key, 0]) == sha(luts["stock", key, 0]), f"{key}: setting 0 differs from stock")
    base = luts["stock", "1000/1000", 0]
    for master, cll in cases:
        key = f"{master}/{cll}"
        source = check.source_peak(master if master >= 1000 else 1000, cll if master >= 1000 else 10000)
        expect(luts["patched", key, 2] == base, f"{key}: clip is not the stock table of 1000 nit content")
        got = luts["patched", key, 1]
        if source <= 1200:
            expect(got == base, f"{key}: roll-off with a source of {source} nit is not the stock 1000 nit table")
            continue
        lmax, lw = check.pq_code_position(1200), check.pq_code_position(source)
        full, worst = check.pq_nits(lmax), 0.0
        for i, x in enumerate(check.positions()):
            want = min(check.pq_nits(check.bt2390(x, lw, lmax)), full)
            if want >= 1:
                worst = max(worst, abs(got[i] / FULL * full / want - 1))
        print(f"{key}: roll-off from {source} nit, largest error against BT.2390 where 1 nit or more: {100 * worst:.3f} %")
        expect(worst < 0.005, f"{key}: roll-off {100 * worst:.2f} % from BT.2390")
        expect(all(b >= a for a, b in zip(got, got[1:])), f"{key}: roll-off not monotonic")
    table("Smart HDR Vivid, LUT 0", {
        "stock, 1000 tag": base,
        "stock, 4000 tag": luts["stock", "4000/4000", 0],
        "stock, 10000 tag": luts["stock", "10000/10000", 0],
        "roll-off, 1500 MaxCLL": luts["patched", "4000/1500", 1],
        "roll-off, 4000": luts["patched", "4000/4000", 1],
        "roll-off, 10000": luts["patched", "10000/10000", 1],
        "clip, any": luts["patched", "4000/4000", 2],
    })


def normal_and_cost(patched):
    stock = Serve(compare.STOCK, "stock-normal", mode="normal", master=4000, cll=4000)
    want = sha(stock.lut())
    stock.close()
    s = Serve(patched, "patched-normal", mode="normal", master=4000, cll=4000)
    for v in (0, 1, 2):
        s.set(v)
        expect(sha(s.lut()) == want, f"Smart HDR Normal, setting {v}: not stock")
    s.close()
    s = Serve(patched, "patched-cost", master=4000, cll=4000)
    s.ask("counter", action="set", name="builder", address=BUILDER, length=4)
    s.ask("run", ticks=100000)
    expect(s.calls() == 0, "LUT rebuilt although nothing changed")
    for n, v in enumerate((1, 2, 0), 1):
        s.set(v)
        s.ask("run", ticks=30000)
        expect(s.calls() == n, f"setting change {n}: {s.calls()} builds, expected {n}")
    s.ask("counter", action="clear_all")
    costs = {name: s.builder_instructions(v) for name, v in (("stock path", 0), ("roll-off", 1), ("clip", 2))}
    s.close()
    print("\ninstructions from builder entry to return (interrupts included):", costs)


def hlg_cases(patched):
    stock = Serve(compare.STOCK, "stock-hlg", hdr="hlg")
    s = Serve(patched, "patched-hlg", hdr="hlg")
    plain = sha(stock.lut())
    expect(sha(s.lut()) == plain, "HLG source, setting 0: not stock")
    s.set(0x10)
    got = s.lut()
    flag, _, clip, norm = struct.unpack("<BBHH", s.mem(0x4006B0, 6))
    scale = 10000.0 if not flag else check.pq_nits(check.pq_code_position(norm))
    ref = [1000 * hlg.inverse_oetf(x) ** 1.2 for x in check.positions()]
    worst = max(abs(got[i] / FULL * scale / ref[i] - 1) for i in range(512) if ref[i] >= 1)
    print(f"\nHLG on: full scale {scale:.1f} nit, largest error against BT.2100 greys where 1 nit or more: {100 * worst:.3f} %")
    expect(worst < 0.01, "HLG curve differs from BT.2100")
    s.set(0x11)
    expect(s.lut() == got, "HLG curve changes with the HDR10 tone choice")
    s.set(0)
    expect(sha(s.lut()) == plain, "HLG off again: not stock")
    stock.close()
    s.close()
    stock = Serve(compare.STOCK, "stock-pq")
    s = Serve(patched, "patched-pq-hlg-on")
    s.set(0x10)
    expect(sha(s.lut()) == sha(stock.lut()), "HDR10 with HLG on: not stock")
    s.ask("counter", action="set", name="loader", address=0x216925, length=4)
    s.ask("ddc", payload="03eafe00", allow_writes=True)
    s.ask("run", ticks=30000)
    s.ask("ddc", payload="03eafe01", allow_writes=True)
    s.ask("run", ticks=30000)
    expect(s.calls() > 0 and s.mem(CHOICE + 1, 1)[0] == 1, "Smart HDR off and on did not reload an EDID with the HLG bit")
    print(f"Smart HDR off and on: {s.calls()} EDID loads, HLG bit added")
    stock.close()
    s.close()


def edid_at_boot():
    """The DisplayPort EDIDs a boot hands to the receivers, with the HLG bit preset in the image (test only)."""
    nm = ROOT / ".mstarfw/patchkit/bin/llvm-nm"
    syms = subprocess.run([str(nm), str(POKES.with_name("cave.elf"))], capture_output=True, text=True, check=True).stdout
    at = next(int(x.split()[0], 16) for x in syms.splitlines() if x.endswith(" tone_default_choice"))
    pokes = json.loads(POKES.read_text())
    for p in pokes:  # the default choice is one byte of the code blob
        if p["addr"] <= at < p["addr"] + len(p["new"]) // 2:
            i = 2 * (at - p["addr"])
            p["new"] = p["new"][:i] + "10" + p["new"][i + 2:]
    (OUT / "pokes_hlg.json").write_text(json.dumps(pokes))
    preset, _ = compare.build({"name": "hdr-tone-hlg-boot", "pokes_file": str((OUT / "pokes_hlg.json").relative_to(ROOT))},
                              compare.out_dir("hdr-tone-hlg-boot"), BIN)
    plain = compare.out_dir("hdr-tone-verify") / "flash_patched.bin"
    print("\n| image | EDID | HDR block | block sums |\n|---|---|---|---|")
    for name, image, eotf in (("stock", compare.STOCK, 0x07), ("patched, 0", plain, 0x07), ("patched, HLG", preset, 0x0F)):
        folder = OUT / f"edid_{eotf}_{len(name)}"
        folder.mkdir(exist_ok=True)
        subprocess.run([str(BIN / "emu"), "edid", str(image), "--settings", "emulator-rs/data/settings/dell-hdr-vivid.json",
                        "--no-pm-peer", "--out-dir", str(folder)], capture_output=True, check=True, cwd=ROOT)
        files = sorted(folder.glob("*.bin"))
        expect(len(files) == 2, f"{name}: {len(files)} EDIDs served")
        for f in files:
            data = f.read_bytes()
            i = data.find(bytes.fromhex("e606"))
            sums = [sum(data[k:k + 128]) % 256 for k in range(0, len(data), 128)]
            print(f"| {name} | {f.stem} | {data[i:i + 7].hex()} | {sums} |")
            expect(data[i + 2] == eotf and not any(sums), f"{name} {f.stem}: EOTF byte {data[i + 2]:#x}, sums {sums}")


def power_helper():
    """The curve's 1.2 gamma uses a third stock power helper (0x2bb165); no 32-bit wrap over the inputs it gets."""
    p = compare.Probe(BIN, compare.STOCK, OUT / "power.log")
    try:
        p.op("boot")
        xs = [*range(2048, 65536, 97), 65535]
        got = [p.op("call", addr="0x2bb165", args=[x, 819]) for x in xs]
    finally:
        p.close()
    worst = max(abs(g - 65536 * (x / 65536) ** (819 / 4096)) for x, g in zip(xs, got))
    print(f"\nstock power helper, exponent 819/4096, {len(xs)} inputs: largest error {worst:.1f} of 65536; "
          f"monotonic {all(b >= a for a, b in zip(got, got[1:]))}")
    expect(worst < 200 and math.isfinite(worst), "power helper wraps or is wrong")


def main():
    if not (compare.BIN / "emu").is_file():
        compare.setup()
    compare.prepare()
    recipe = {"schema": "emu.recipe/1", "name": "hdr-tone-verify", "pokes_file": str(POKES.relative_to(ROOT))}
    patched, _ = compare.build(recipe, OUT, BIN)
    hdr10_cases(patched)
    normal_and_cost(patched)
    hlg_cases(patched)
    edid_at_boot()
    power_helper()
    print(f"\n{'FAILED: ' + str(len(FAILED)) if FAILED else 'all checks passed'}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
