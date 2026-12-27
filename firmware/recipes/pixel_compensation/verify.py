#!/usr/bin/env python3
"""What VCP EB does, stock against patched in `emu serve`. Emulator only.

    poetry run python -I compiler/patchkit/patch.py firmware/recipes/pixel_compensation/patch.toml
    poetry run python -I firmware/recipes/pixel_compensation/verify.py

The reference for turning it on is stock itself: an image with only the two config bytes +0x0a and +0x14 set, so that stock's
own LD setup loads the tables at boot. The patched image must write the same LUT values and put the same table in DRAM at
run time. The emulator has no model of the compensation hardware: nothing here shows what the picture does. Exit 1 if a
check fails."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "firmware/recipes"))
import compare  # noqa: E402

BIN = compare.BIN
POKES = ".mstarfw/patchkit/out/pixel-compensation/pokes.json"
OUT = compare.out_dir("pixel-compensation-verify")
TABLE_AT_STOCK_BASE, TABLE_AT_SETUP_BASE = 0x0CFC3C00, 0x0CFC4000
CONFIG, BUDGET = 0x3BDF6C, 0x3BEA78

# run-time window address of a banked register: byte b of a bank -> (b >> 1) * 4 + (b & 1)
def reg(bank, byte):
    return f"0xa0205{0xE00 + (byte >> 1) * 4 + (byte & 1):03x}@{bank}"


COMP, EDGE2D = reg("2e", 0x8C), reg("2e", 0x6E)
LUT_DATA = [reg(b, x) for b in ("2e", "4e") for x in (0x7A, 0x7B, 0x7E, 0x7F)]
WINDOW = [reg("4e", 0x22), reg("4e", 0x23)]
ALLOWED = {COMP, EDGE2D, *LUT_DATA, *WINDOW}
FAILED: list = []


def expect(ok, what):
    print("ok    " if ok else "FAILED", what)
    if not ok:
        FAILED.append(what)


class Machine:
    def __init__(self, image, tag, mode="normal"):
        scratch = OUT / f"serve_{tag}"
        scratch.mkdir(exist_ok=True)
        self.s = compare.Lines([str(BIN / "emu"), "serve", "--scratch", str(scratch), "--cache-dir", str(compare.WORK / "boot-cache")],
                               OUT / f"{tag}.log")
        self.ask("load", image=str(image), board="dell-up2718q", effects={"devices": True},
                 settings=f"emulator-rs/data/settings/dell-hdr-{mode}.json")
        self.ask("run", ticks=20000)

    def ask(self, op, **fields):
        r = self.s.ask({"op": op, **fields})
        if not r.get("ok"):
            raise compare.RecipeError(f"{op}: {r.get('error')}")
        return r.get("result")

    def mem(self, address, length):
        parts = (self.ask("mem", address=address + i, length=min(1024, length - i))["hex"] for i in range(0, length, 1024))
        return bytes.fromhex("".join(parts))

    def get(self):
        return bytes.fromhex(self.ask("ddc", payload="01eb")["reply"])

    def value(self):
        return self.get()[-2]

    def set(self, payload):
        r = self.ask("ddc", payload=payload, allow_writes=True, observe=True, after_ticks=4000)
        return r["effects"]

    def mmio(self):
        return self.ask("effects")["mmio"]

    def table(self, base):
        rows = self.mem(base, 128 * 72 * 32)
        return b"".join(rows[i : i + 25] for i in range(0, len(rows), 32))

    def close(self):
        self.s.close()


def image(tag, **recipe):
    out = compare.out_dir(f"pixel-compensation-{tag}")
    return compare.build({"name": tag, **recipe}, out, BIN)[0]


def ld_writes(effects):
    return {k: v for k, v in effects["registers"].items() if k.endswith(("@2e", "@4e"))}


def main():
    if not (compare.BIN / "emu").is_file():
        compare.setup()
    compare.prepare()
    table = compare.APP.read_bytes()[0x3843EC - compare.APP_BASE:][:128 * 72 * 25]
    patched = image("patched", pokes_file=POKES)
    both_flags = image("setup", edits=[{"offset": "0x1BA776", "old": "00", "new": "01", "why": "compensation"},
                                    {"offset": "0x1BA780", "old": "00", "new": "01", "why": "Edge2D"}])

    stock = Machine(compare.STOCK, "stock")
    reply = stock.get()
    expect(reply[2] == 1, f"stock answers Get VCP EB 'unsupported' ({reply.hex()})")
    stock_boot = stock.mmio()
    stock.close()

    v = Machine(both_flags, "setup")
    setup_boot = v.mmio()
    expect(v.table(TABLE_AT_SETUP_BASE) == table, "stock setup with the two flags: DRAM table equals the image's")
    v.close()

    m = Machine(patched, "patched")
    boot = m.mmio()
    for key in sorted(ALLOWED):
        a, b = stock_boot.get(key), boot.get(key)
        expect((a and a["seq"]) == (b and b["seq"]), f"after start, {key} is as stock")
    reply = m.get()
    expect(reply[2] == 0 and reply[-4:-1] == bytes([1, 0, 0]), f"after start, Get is 0 of 1 ({reply.hex()})")
    config, budget = m.mem(CONFIG, 0x4C), m.mem(BUDGET, 8)

    for payload in ("03eb0000", "03eb0002", "03eb0100", "03ebff01", "03eb00"):
        written = ld_writes(m.set(payload))
        expect(not written, f"off, {payload}: no LD register written ({sorted(written)})")
    control = m.set("03eb0000")
    on = m.set("03eb0001")
    written = ld_writes(on)
    expect(set(written) <= ALLOWED, f"Set 1 writes only the listed LD registers (others: {sorted(set(written) - ALLOWED)})")
    expect({COMP, EDGE2D} <= set(written), "Set 1 writes the two enable registers")
    expect(written[COMP]["last"] == setup_boot[COMP]["last"] == 0x40, "2E:8C = 0x40, as stock setup with the flags")
    expect(written[EDGE2D]["last"] == setup_boot[EDGE2D]["last"], "2E:6E as stock setup with the flags")
    for key in WINDOW:
        expect(written[key]["last"] == setup_boot[key]["last"] == 5, f"{key} = 5, as stock setup")
    after = m.mmio()
    for key in LUT_DATA:
        if key in setup_boot:
            expect(after[key]["seq"] == setup_boot[key]["seq"], f"{key}: same values in the same order as stock setup")
    expect(m.table(TABLE_AT_STOCK_BASE) == table, "DRAM table at the stock Edge2D base equals the image's")
    moved = [k for k in (reg("2e", b) for b in range(0xF2, 0x100)) if k in written]
    expect(not moved, "no buffer base register moved")
    expect(on["flash_ops"] == 0 and sorted(e[0] for e in on["eeprom"]) == sorted(e[0] for e in control["eeprom"])
           and on["settings"] == control["settings"], "Set 1: no EEPROM, flash or settings change beyond a no-op message's")
    expect(m.value() == 1, "Get is 1")
    expect(m.mem(CONFIG, 0x4C) == config and m.mem(BUDGET, 8) == budget, "config block and LED power budget unchanged")

    again = ld_writes(m.set("03eb0001"))
    expect(not again, f"Set 1 while on: nothing written ({sorted(again)})")
    off = ld_writes(m.set("03eb0000"))
    expect(set(off) == {COMP, EDGE2D}, f"Set 0 writes the two enable registers only ({sorted(off)})")
    expect(off[COMP]["last"] == stock_boot[COMP]["last"] and off[EDGE2D]["last"] == stock_boot[EDGE2D]["last"],
           "Set 0 restores both to stock's values")
    expect(m.value() == 0, "Get is 0")
    m.set("03eb0001")
    expect(m.value() == 1, "on again")

    for name in ("source_plug_dp1", "source_unplug_dp1", "source_plug_dp1"):
        m.ask("event", name=name)
        m.ask("run", ticks=20000)
        print("      after", name, "Get =", m.value())
    m.close()

    m = Machine(patched, "power-cycle")
    expect(m.value() == 0, "a new start: Get is 0")
    m.ask("write_mem", address=CONFIG + 0x2A, hex="07")
    written = ld_writes(m.set("03eb0001"))
    expect(not written and m.value() == 0, "unexpected config block: Set 1 refused, nothing written")
    m.close()

    (OUT / "report.json").write_text(json.dumps({"failed": FAILED}))
    print(f"{len(FAILED)} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
