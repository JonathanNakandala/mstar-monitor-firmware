#!/usr/bin/env python3
"""The Calibrated and Reference choices in the emulator, the patch written into RAM after boot. Emulator only.

    poetry run python -I compiler/patchkit/patch.py firmware/recipes/hdr_modes/patch.toml
    poetry run python firmware/recipes/hdr_modes/verify.py [registers tone led block menu]

`registers`: final register values and HDR download tables, patched against stock. `tone`: the table 0 roll-off.
`led`: the bytes sent to the backlight. `block`: the flash block is checked and used. `menu`: the two rows.
"Stock with none selected" over whole scenarios is gate.py's job (recipe.json), not this script's. Exit 1 if a check fails."""

import importlib.util
import json
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "firmware/recipes"))
import compare  # noqa: E402

BIN = compare.BIN
BUILT = ROOT / ".mstarfw/patchkit/out/hdr-modes"
SETTINGS_PTR, PAGE1_WINDOWS, AT_STATE = 0x3BFD70, 0x3EFFF0, 1227 * 44 + 16
STATE_MAGIC = 0x314D4448
STOCK_GAIN_50, GAIN_WORD = 98, 0x473490  # stock's gain code before HDR entry at contrast 50; where window 0 keeps it (x 8)
BLOCK, WINDOW_RECORDS, REAPPLY = 0x560000, 0x3E7C14, 0x4735E4
FAILED: list = []


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


profile = load("hdr_block", HERE / "block.py")
tables = load("tone_tables", HERE.parent / "hdr_tone/tables.py")
RECORDS, RECORD_BYTES = tables.RECORDS, tables.RECORD_BYTES


def expect(ok, what):
    print(("ok      " if ok else "FAILED  ") + what, flush=True)
    if not ok:
        FAILED.append(what)


def pokes():
    for p in json.loads((BUILT / "pokes.json").read_text()):
        old, new = bytes.fromhex(p["old"]), bytes.fromhex(p["new"])
        addr = p["addr"] if isinstance(p["addr"], int) else int(p["addr"], 0)
        for i in range(0, len(new), 1024):
            yield {"addr": addr + i, "old": old[i : i + 1024].hex(), "new": new[i : i + 1024].hex()}


def source(hdr, master=4000, cll=4000):
    doc = {"schema": "emu.source/1", "board": "dell-up2718q", "devices": {"d": {"kind": "pc", "link": "dp"}},
           "ports": {"dp1": "d"}, "signals": {"s": {"timing": "cta:97", **({"hdr": hdr, "colorimetry": "bt2020"} if hdr else {})}},
           "timeline": [{"at": {"ticks": 0}, "do": "plug", "port": "dp1", "signal": "s"}]}
    return doc


# ---- registers ---------------------------------------------------------------------------------------------------------------


class Bench:
    """One recipe_probe machine of the stock dump; `patched` writes the patch into RAM after boot."""

    def __init__(self, tag: str, patched: bool, contrast: int, mode: str = "normal") -> None:
        out = compare.out_dir("hdr-modes-verify")
        self.p = compare.Probe(BIN, compare.STOCK, out / f"{tag}.log")
        self.regs: dict = {}
        self.p.op("watch_regs", ranges=[["0xa0205e00", 512]])
        self.p.op("boot", settings=f"emulator-rs/data/settings/dell-hdr-{mode}.json")
        if patched:
            for q in pokes():
                assert self.p.op("read", addr=q["addr"], length=len(q["old"]) // 2) == q["old"], "stock bytes differ"
                self.p.op("write", addr=q["addr"], hex=q["new"])
        for k in range(8):
            for base in (0x1F1B, 0x1F1E):
                self.p.op("write", deref=hex(SETTINGS_PTR), offset=hex(base + 4 * k), hex=f"{contrast:02x}")

    def select(self, mode: int) -> None:
        """What modes_select leaves behind, written directly: the probe cannot call into a machine and then run on.
        The call itself (DDC, menu) is covered by `block` and `menu`."""
        if not int.from_bytes(self.read(PAGE1_WINDOWS, 4), "little") == BLOCK:
            for i in range(0, 1221 * 20, 512):
                self.p.op("write", addr=BLOCK + i, hex=self.read(WINDOW_RECORDS + i, min(512, 1221 * 20 - i)).hex())
            self.p.op("write", addr=BLOCK + AT_STATE, hex=struct.pack("<IBBBBI", STATE_MAGIC, 0, 0, 0, 0, 0).hex())
            self.p.op("write", addr=PAGE1_WINDOWS, hex=struct.pack("<I", BLOCK).hex())
        self.p.op("write", addr=BLOCK + AT_STATE + 4, hex=f"{mode:02x}")
        self.p.op("write", addr=REAPPLY, hex="01")

    def signal(self, hdr) -> None:
        self.p.op("source", file=source(hdr))
        self.run()

    def run(self, ticks: int = 30000) -> None:
        self.p.op("run", ticks=ticks)
        for key, row in self.p.op("regs_report").items():
            self.regs[key] = row["last"]

    def read(self, addr: int, n: int) -> bytes:
        return bytes.fromhex("".join(self.p.op("read", addr=addr + i, length=min(1024, n - i)) for i in range(0, n, 1024)))

    def state(self) -> bytes:
        at = int.from_bytes(self.read(PAGE1_WINDOWS, 4), "little")
        return self.read(at + AT_STATE, 16)

    def close(self) -> None:
        self.p.close()


def differing(a: dict, b: dict) -> list:
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))


def registers() -> None:
    want = {}
    for c in (50, 75):
        b = Bench(f"stock-{c}", False, c)
        b.signal("hdr10")
        want[c] = (dict(b.regs), b.read(RECORDS, RECORD_BYTES))
        b.signal(None)
        want[c, "sdr"] = dict(b.regs)
        b.close()
    d = differing(want[50][0], want[75][0])
    expect(bool(d), f"control: stock contrast 50 and 75 differ in HDR ({len(d)} registers: {d[:6]})")

    # no choice selected, patched: everything as stock
    b = Bench("off", True, 50)
    b.signal("hdr10")
    d = differing(b.regs, want[50][0])
    expect(not d and b.read(RECORDS, RECORD_BYTES) == want[50][1], f"none selected: registers and HDR tables are stock's {d[:8]}")
    # switched on while HDR is showing, then off again
    b.select(1)
    b.run()
    d = differing(b.regs, want[75][0])
    expect(not d, f"Calibrated without a block, user contrast 50, selected in HDR: registers of stock at 75 {d[:8]}")
    b.select(0)
    b.run()
    d = differing(b.regs, want[50][0])
    expect(not d and b.read(RECORDS, RECORD_BYTES) == want[50][1], f"switched off in HDR: stock's registers at 50 again {d[:8]}")
    b.close()

    # selected before HDR starts, then back to SDR
    for mode in (1, 2):
        b = Bench(f"mode{mode}", True, 50)
        b.select(mode)
        b.signal("hdr10")
        expect(b.state()[4] == mode and b.state()[5] == 1, f"mode {mode}: selected and contrast pinned ({b.state().hex()})")
        d = differing(b.regs, want[75][0])
        expect(not d and b.read(RECORDS, RECORD_BYTES) == want[75][1],
               f"mode {mode} without a block: registers and tables of stock HDR Normal at contrast 75 {d[:8]}")
        b.signal(None)
        d = differing(b.regs, want[50, "sdr"])
        expect(not d, f"mode {mode}, signal back to SDR: registers of stock SDR at contrast 50 {d[:8]}")
        expect(b.state()[5] == 0, f"mode {mode}: pin dropped in SDR")
        b.close()


# ---- tone --------------------------------------------------------------------------------------------------------------------


def spec_block(**choice) -> bytes:
    return profile.block({"calibrated": choice, "reference": choice})


def give_block(b: Bench, data: bytes) -> None:
    """What a good flash read leaves in the state: the block, and the flag its check sets."""
    at = int.from_bytes(b.read(PAGE1_WINDOWS, 4), "little") + AT_STATE
    for i in range(0, len(data), 512):
        b.p.op("write", addr=at + 12 + i, hex=data[i : i + 512].hex())
    b.p.op("write", addr=at + 8, hex="01000000")


def tone() -> None:
    check = load("tone_check", HERE.parent / "hdr_tone/check.py")
    full = 0xFFF00000
    b = Bench("tone-stock", False, 75)
    b.signal("hdr10")
    stock = tables.lut0(b.read(RECORDS, RECORD_BYTES))
    b.close()
    for peak in (0, 380, 1000, 4000):
        b = Bench(f"tone-{peak}", True, 75)
        b.select(2)
        give_block(b, spec_block(tone_peak=peak))
        b.signal("hdr10")  # source: mastering 4000, MaxCLL 4000 (the source model's)
        got = tables.lut0(b.read(RECORDS, RECORD_BYTES))
        master, cll = (int.from_bytes(b.read(a, 2), "little") for a in (0x4736DE, 0x4736E2))
        b.close()
        src = check.source_peak(master, cll)
        print(f"  source {master}/{cll} -> {src} nit, peak {peak}")
        if not peak or src <= peak:
            expect(got == stock, f"peak {peak}: Normal's own table")
            continue
        lmax, lw = check.pq_code_position(peak), check.pq_code_position(src)
        worst = 0.0
        for i, x in enumerate(check.positions()):
            want = min(check.pq_nits(check.bt2390(x, lw, lmax)), peak)
            if want >= 1:
                worst = max(worst, abs(got[i] / full * 10000 / want - 1))
        expect(worst < 0.006, f"peak {peak}: within {100 * worst:.3f} % of BT.2390 where 1 nit or more")
        expect(all(y >= x for x, y in zip(got, got[1:])), f"peak {peak}: monotonic")


# ---- the flash block ----------------------------------------------------------------------------------------------------------


def block() -> None:
    """The real selection over DDC/CI in `emu serve`: the flash read, its check, and what a good block changes. A good
    read is stood in for by writing the block into the buffer when the stock flash routine has returned."""
    good = spec_block(matrix=[900, 60, 64, 40, 950, 34, 10, 20, 994], table_hex=bytes(960).hex(), contrast=60, blend=128)
    out = compare.out_dir("hdr-modes-block")
    s = compare.Lines([str(BIN / "emu"), "serve", "--scratch", str(out), "--cache-dir", str(compare.WORK / "boot-cache")], out / "block.log")

    def ask(op, **kw):
        r = s.ask({"op": op, **kw})
        if not r.get("ok"):
            raise RuntimeError(f"{op}: {r.get('error')}")
        return r.get("result")

    def mem(a, n):
        return bytes.fromhex("".join(ask("mem", address=a + i, length=min(1024, n - i))["hex"] for i in range(0, n, 1024)))

    def ddc(payload, write=False):
        r = ask("ddc", payload=payload, **({"allow_writes": True} if write else {}))
        ask("run", ticks=8000)
        return r["reply"]

    ask("load", image=str(compare.STOCK), board="dell-up2718q", settings="emulator-rs/data/settings/dell-hdr-normal.json")
    for q in pokes():
        ask("write_mem", pokes=[q])
    (out / "source.json").write_text(json.dumps(source("hdr10")))
    low = subprocess.run([str(BIN / "emu"), "source", "lower", str(out / "source.json")], capture_output=True, text=True, check=True)
    ask("events", schedule=json.loads(low.stdout))
    ask("run", ticks=30000)
    for name, pc in (("flash", 0x2A3B24), ("matrix", 0x2B3232), ("final", 0x23E703), ("normal", 0x20877A)):
        ask("counter", action="set", name=name, address=pc, length=2)

    def calls():
        return {c["name"]: c["calls"] for c in ask("counter", action="read")["counters"]}

    reply = ddc("01e7")
    print("  Get E7", reply)
    ddc("03e70001", write=True)
    at = int.from_bytes(mem(PAGE1_WINDOWS, 4), "little") + AT_STATE
    data, state = mem(at + 12, len(good)), mem(at, 12)
    expect(state[4] == 1 and state[8] == 0 and data == bytes(len(good)),
           f"blank flash at 0xa30000: read as zeros and refused ({state.hex()})")
    blank = calls()
    expect(blank["flash"] >= 1 and blank["normal"] == 1 and blank["matrix"] == 1, f"calls with a blank block: {blank}")
    expect(ddc("01e7")[-6:-2] == "0001", "Get E7 reports Calibrated, no block")
    # a good block, then a second stock reload
    for i in range(0, len(good), 512):
        ask("write_mem", address=at + 12 + i, hex=good[i : i + 512].hex())
    ask("write_mem", address=at + 8, hex="01000000")
    ask("write_mem", address=REAPPLY, hex="01")
    ask("run", ticks=20000)
    after = calls()
    expect(after["normal"] == 2 and after["matrix"] == 3 and after["final"] == blank["final"] + 2,
           f"the block's matrix and table are written after stock's: {after}")
    expect(ddc("01e7")[-6:-2] == "0101", "Get E7 reports Calibrated with its block")
    ddc("03e70000", write=True)
    expect(ddc("01e7")[-6:-2] == "0000" and calls()["matrix"] == 4, "off: only stock's own matrix write")
    ddc("03e70003", write=True)
    ddc("03e70100", write=True)
    expect(ddc("01e7")[-6:-2] == "0000", "values 3 and 0x100 are refused")
    expect(ask("state")["halted"] is None, "no halt")
    s.close()


# ---- the backlight ----------------------------------------------------------------------------------------------------------


def led() -> None:
    import numpy as np

    dim = load("dim_evaluate", HERE.parent / "dimming/evaluate.py")
    plan = json.loads((BUILT / "pokes.json").read_text())
    stock, patched = dim.Bench([]), dim.Bench([p for p in plan if p["addr"] != dim.HEAP_WORD])
    vivid = dim.Bench([], vivid=True)
    block_at, at = 0x560000, 0x560000 + AT_STATE

    def arm(mode: int, blend: int) -> None:
        w = patched.m.core.write
        w(PAGE1_WINDOWS, struct.pack("<I", block_at))
        w(at, struct.pack("<IBBBBI", STATE_MAGIC, mode, 0, 0, 0, 1 if blend is not None else 0))
        if blend is not None:
            w(at + 12, spec_block(blend=blend))
        w(0x473650, b"\x01")

    rng = np.random.default_rng(3)
    pictures = []
    for avg, peak in ((0, 0), (255, 255), (0, 255), (128, 255), (10, 200)):
        pictures.append((np.full(384, avg), np.full(384, peak)))
    one = np.zeros(384)
    one[180:184] = 255
    pictures.append((one / 8, one))
    for _ in range(5):
        peak = rng.integers(0, 256, 384) * (rng.random(384) < 0.2)
        pictures.append(((peak * rng.random(384)).astype(int), peak))

    def settled(bench, avg, peak):
        for _ in range(400):
            duty, _n = bench.frame(avg, peak)
        return duty

    cases = {"none": (0, None), "calibrated, no block": (1, None), "blend 0": (1, 0), "blend 128": (1, 128), "blend 256": (1, 256),
             "reference": (2, None)}
    rows = {}
    for name, (mode, blend) in cases.items():
        patched.reset()
        arm(mode, blend)
        rows[name] = [settled(patched, a, p) for a, p in pictures]
    stock.reset()
    base = [settled(stock, a, p) for a, p in pictures]
    vivid.reset()
    bright = [settled(vivid, a, p) for a, p in pictures]
    for name in ("none", "calibrated, no block", "blend 0"):
        expect(all((x == y).all() for x, y in zip(rows[name], base)), f"LED bytes, {name}: stock Normal's on {len(base)} pictures")
    for name, got in rows.items():
        top, total = max(int(x.max()) for x in got), max(int(x.sum()) for x in got)
        expect(top <= 100 and total <= 11880, f"LED bytes, {name}: highest byte {top} (cap 100), highest sum {total} (budget 11880)")
    above = max(int((x - y).max()) for x, y in zip(rows["blend 256"], bright))
    print(f"  blend 256 against stock Vivid: largest excess {above} of 100")
    expect(any((x > y).any() for x, y in zip(rows["blend 128"], base)), "blend 128 lights small highlights more than Normal")
    ref = rows["reference"]
    values = sorted({int(v) for x in ref for v in x})
    expect(len(values) == 1, f"reference: one duty byte for every zone and picture {values}")


# ---- menu ---------------------------------------------------------------------------------------------------------------------


def menu() -> None:
    out = compare.out_dir("hdr-modes-menu")
    s = compare.Lines([str(BIN / "emu"), "serve", "--scratch", str(out), "--cache-dir", str(compare.WORK / "boot-cache")], out / "menu.log")

    def ask(op, **kw):
        r = s.ask({"op": op, **kw})
        if not r.get("ok"):
            raise RuntimeError(f"{op}: {r.get('error')}")
        return r.get("result")

    ask("load", image=str(compare.STOCK), board="dell-up2718q", settings="emulator-rs/data/settings/dell-hdr-normal.json")
    for q in pokes():
        ask("write_mem", pokes=[q])
    path = json.loads((HERE / "menu_path.json").read_text())
    (out / "source.json").write_text(json.dumps(source("hdr10")))
    low = subprocess.run([str(BIN / "emu"), "source", "lower", str(out / "source.json")], capture_output=True, text=True, check=True)
    at = int.from_bytes(bytes.fromhex(ask("mem", address=SETTINGS_PTR, length=4)["hex"]), "little")
    for k in range(8):
        for base in (0x1F1B, 0x1F1E):
            ask("write_mem", address=at + base + 4 * k, hex="32")
    ask("events", schedule=json.loads(low.stdout))
    ask("run", ticks=30000)

    def key(k):
        ask("key", key=k, action="tap")
        return ask("state")["record"]["focus"]

    def mem(a, n):
        return bytes.fromhex(ask("mem", address=a, length=n)["hex"])

    def state():
        return mem(int.from_bytes(mem(PAGE1_WINDOWS, 4), "little") + AT_STATE, 16)

    def shot(name):
        ask("run", ticks=3000)
        ask("osd", png=f"{name}.png")

    focus = 0
    for k in path:
        focus = key(k)
    expect(focus in (424, 427, 430), f"the Smart HDR list is open (focus {focus})")
    shot("open")
    for _ in range(5):
        if focus == 430:
            break
        focus = key("down")
    seen = [focus] + [key("down") for _ in range(5)]
    expect(seen == [430, 1221, 1224, 424, 427, 430], f"down ring from Vivid: {seen}")
    seen = [key("up") for _ in range(5)]
    expect(seen == [427, 424, 1224, 1221, 430], f"up ring: {seen}")
    key("down")
    shot("on_calibrated")

    def reopen():
        """Stock remembers the menu position, so the rows are found by their ids, not by counting keys."""
        seen = [key("ok"), key("ok")]
        for wanted in (72, 184):
            for _ in range(10):
                if seen[-1] == wanted:
                    break
                seen.append(key("down"))
            seen.append(key("ok"))
        if seen[-1] not in (424, 427, 430):
            print("  reopen focus trail", seen)
        return seen[-1]

    def choose(row, name):
        """Move to `row`, select, and report the state, the contrast gain codes written and the row the list reopens on.
        Stock closes the menu after a Smart HDR choice, so it is opened again."""
        focus = ask("state")["record"]["focus"]
        for _ in range(6):
            if focus == row:
                break
            focus = key("down")
        expect(focus == row, f"{name}: on row {row} ({focus})")
        key("ok")
        ask("run", ticks=16000)
        got = state()
        expect(ask("state")["record"]["focus"] == 65535 and ask("state")["halted"] is None,
               f"select {name}: the menu closes as after a stock choice")
        back_on = reopen()
        shot(f"{name}_selected")
        gain = int.from_bytes(mem(GAIN_WORD, 2), "little") >> 3
        print(f"  {name}: state {got[:8].hex()}, contrast gain code {gain}, list reopens on {back_on}")
        return got, gain

    got, gains = choose(1221, "calibrated")
    expect(gains > STOCK_GAIN_50, f"Calibrated raises the gain to that of contrast 75 {gains}")
    expect(got[4] == 1 and got[5] == 1, f"select Calibrated: state {got[:8].hex()}")
    got, _ = choose(1224, "reference")
    expect(got[4] == 2 and got[5] == 1, f"select Reference: state {got[:8].hex()}")
    got, gains = choose(430, "vivid")
    expect(got[4] == 0 and got[5] == 0, f"select stock Vivid: state {got[:8].hex()}")
    expect(gains == STOCK_GAIN_50, f"Vivid gets the user's contrast 50 back {gains}")
    got, gains = choose(1221, "calibrated_again")
    expect(got[4] == 1 and got[5] == 1, f"select Calibrated again: state {got[:8].hex()}")
    got, gains = choose(427, "normal")
    expect(got[4] == 0 and got[5] == 0, f"select stock Normal: state {got[:8].hex()}")
    expect(gains == STOCK_GAIN_50, f"Normal gets the user's contrast 50 back {gains}")
    got, _ = choose(1224, "reference_again")
    got, gains = choose(424, "off")
    expect(got[4] == 0 and got[5] == 0, f"select stock Off: state {got[:8].hex()}")
    expect(gains == STOCK_GAIN_50, f"Off leaves the user's contrast 50 {gains}")
    focus = key("back")
    expect(focus not in (424, 427, 430, 1221, 1224), f"back leaves the list (focus {focus})")
    shot("back")
    expect(ask("state")["halted"] is None, "no halt")
    s.close()
    print(f"  pictures in {out}")


def main(argv: list) -> int:
    if not (compare.BIN / "emu").is_file():
        compare.setup()
    compare.prepare()
    parts = {"registers": registers, "tone": tone, "led": led, "block": block, "menu": menu}
    for name in argv or list(parts):
        print(f"== {name}", flush=True)
        parts[name]()
    print(f"{len(FAILED)} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
