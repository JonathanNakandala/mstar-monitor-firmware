#!/usr/bin/env python3
"""The new codes in the emulator. Build the image first (README.md), then

    poetry run python firmware/recipes/ddc_new_codes/emulator_checks.py behaviour
    poetry run python firmware/recipes/ddc_new_codes/emulator_checks.py menu

`behaviour`: Get, Set, refusals and ignored values. `menu`: each Set against the same choice made in the menu, both on a
fresh machine; the settings block and the EEPROM are compared, and the registers outside the drawing and DDC blocks."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "firmware/recipes"))
import compare  # noqa: E402

EMU = compare.BIN / "emu"
PATCHED = compare.WORK / "ddc-new-codes/flash_patched.bin"
SCRATCH = PATCHED.parent / "scratch"
SETTINGS = 0x4EDC60
OFF = {"smart_hdr": "off", "preset": "standard"}
VIVID = {"smart_hdr": "vivid", "preset": "standard"}
NORMAL = {"smart_hdr": "normal", "preset": "standard"}
ROWS = {
    "response": (180, {0: 410, 1: 413}),
    "uniformity": (182, {1: 417, 0: 420}),
    "hdr": (184, {0: 424, 1: 427, 2: 430}),
}
CASES = {
    "response fast": (OFF, "response", 1, "03ec0001"),
    "hdr off to normal": (OFF, "hdr", 1, "03ed0001"),
    "hdr off to vivid": (OFF, "hdr", 2, "03ed0002"),
    "hdr vivid to off": (VIVID, "hdr", 0, "03ed0000"),
    "hdr vivid to normal": (VIVID, "hdr", 1, "03ed0001"),
    "hdr normal to vivid": (NORMAL, "hdr", 2, "03ed0002"),
    "uniformity on (stock E4)": (OFF, "uniformity", 1, "03e40001"),
    "uniformity off (stock E4)": ({**OFF, "uniformity": True}, "uniformity", 0, "03e40000"),
}
FAILED: list[str] = []


class Machine:
    def __init__(self, image: Path, settings: dict) -> None:
        SCRATCH.mkdir(parents=True, exist_ok=True)
        self.p = subprocess.Popen(
            [str(EMU), "serve", "--scratch", str(SCRATCH)],
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        profile = {"schema": "emu.settings/1", "board": "dell-up2718q", "settings": settings}
        self.req(
            op="load",
            image=str(image),
            board="dell-up2718q",
            settings=profile,
            effects={"devices": True},
        )
        self.req(op="event", name="source_plug_dp1")
        self.req(op="run", ticks=10000)

    def req(self, **r: object) -> dict:
        self.p.stdin.write(json.dumps(r) + "\n")
        self.p.stdin.flush()
        a = json.loads(self.p.stdout.readline())
        if not a.get("ok", True):
            raise RuntimeError(f"{r.get('op')}: {a}")
        return a.get("result", a)

    def key(self, *names: str, gap: int = 8000) -> None:
        for n in names:
            self.req(op="key", key=n, action="tap", hold=300, gap=gap)

    def record(self) -> dict:
        return self.req(op="state")["record"]

    def mem(self, addr: int, n: int) -> bytes:
        return bytes.fromhex(self.req(op="mem", address=addr, length=n)["hex"])

    def ddc(self, payload: str, run: int = 20000) -> str:
        reply = self.req(op="ddc", payload=payload, allow_writes=True).get("reply")
        if run:
            self.req(op="run", ticks=run)
        return reply

    def get(self, code: str) -> tuple[int, int, int]:
        """(result, maximum, current) of a Get VCP."""
        r = bytes.fromhex(self.ddc("01" + code, run=0))
        return r[2], int.from_bytes(r[5:7], "big"), int.from_bytes(r[7:9], "big")

    def word(self) -> str:
        return self.mem(SETTINGS + 0xC3B, 6).hex()

    def close(self) -> None:
        self.req(op="shutdown")
        self.p.wait()


def check(name: str, got: object, want: object) -> None:
    ok = got == want
    if not ok:
        FAILED.append(name)
    print(("ok  " if ok else "FAIL"), name, got, "" if ok else f"want {want}", flush=True)


def behaviour() -> None:
    m = Machine(PATCHED, OFF)
    check(
        "EC, ED, EE at start",
        [m.get("ec"), m.get("ed"), m.get("ee")],
        [(0, 1, 0), (0, 2, 0), (0, 1, 1)],
    )
    ignored = (
        "03ec0002",
        "03ec0101",
        "03ec00ff",
        "03ec",
        "03ec00",
        "03ed0003",
        "03ed0102",
        "03ed00",
        "03ee0000",
        "03ec0000",
        "03ed0000",
    )
    for payload in ignored:
        word = m.word()
        check(f"ignored {payload}", (m.ddc(payload, run=2000), m.word()), ("80be", word))
    for value in (1, 0):
        m.ddc(f"03ec{value:04x}")
        check(f"EC set {value}", m.get("ec"), (0, 1, value))
    for value in (1, 2, 1, 0, 2):
        m.ddc(f"03ed{value:04x}", run=60000)
        check(f"ED set {value}", m.get("ed"), (0, 2, value))
    check("stock F2 agrees with ED", m.get("f2")[2], 0x40)
    m.close()
    m = Machine(PATCHED, {**OFF, "layout": "pbp"})
    word = m.word()
    check(
        "PBP: ED set refused", (m.ddc("03ed0001"), m.word(), m.get("ed")), ("80be", word, (0, 2, 0))
    )
    check("PBP: layout kept", m.mem(SETTINGS + 0xC56, 1).hex(), "02")
    m.close()
    for image in (compare.STOCK, PATCHED):
        m = Machine(image, {"smart_hdr": "off", "preset": "movie"})
        m.ddc("03e40001")
        check(
            f"{image.name}: E4=1 in Movie is remembered, not applied",
            (m.get("e4"), m.word()[4:6]),
            ((0, 1, 0), "8e"),
        )
        m.close()


def chosen_in_menu(m: Machine, row: str, value: int) -> None:
    focus, items = ROWS[row]
    m.key("ok", "ok", "down", "down", "down", "ok")
    for _ in range(8):
        if m.record()["focus"] != focus:
            m.key("down")
    m.key("ok")
    for _ in range(4):
        now = m.record()["focus"]
        if now != items[value]:
            m.key("down" if items[value] > now else "up")
    m.key("ok", gap=20000)
    for _ in range(5):
        if m.record()["menu"] != "picture":
            m.key("back")


def observe(m: Machine) -> dict:
    m.req(op="run", ticks=60000)
    mmio = m.req(op="effects")["mmio"]
    regs = {k: v["last"] for k, v in mmio.items()}
    block = b"".join(m.mem(SETTINGS + o, 1024) for o in range(0, 0x2000, 1024))
    m.req(op="eeprom", path="eeprom.bin")
    return {"settings": block, "eeprom": (SCRATCH / "eeprom.bin").read_bytes(), "regs": regs}


def differing(a: bytes, b: bytes) -> list[str]:
    return [hex(i) for i in range(len(a)) if a[i] != b[i]]


def menu() -> None:
    for name, (settings, row, value, payload) in CASES.items():
        seen = []
        for how in ("menu", "ddc"):
            m = Machine(PATCHED, settings)
            start = observe(m)
            if how == "menu":
                chosen_in_menu(m, row, value)
            else:
                m.ddc(payload)
            seen.append((start, observe(m)))
            m.close()
        (start, a), (_, b) = seen
        # 0xC01 is a running counter; drawing engine (0xA02038xx, 0xA020505x..0xA02051xx) and DDC port registers differ by path
        changed = [
            k
            for k, v in a["regs"].items()
            if start["regs"].get(k) != v
            and not k.startswith(("0xa02038", "0xa02050", "0xa02051", "0xa0007c", "0xa0007804"))
        ]
        print(
            f"    {name}: settings {differing(a['settings'], b['settings'])}, EEPROM {differing(a['eeprom'], b['eeprom'])}, "
            f"{len(changed)} registers changed by the menu",
            flush=True,
        )
        check(
            f"{name}: settings",
            [o for o in differing(a["settings"], b["settings"]) if o not in ("0xc01", "0xc02")],
            [],
        )
        check(
            f"{name}: registers",
            {
                k: (a["regs"][k], b["regs"].get(k))
                for k in changed
                if a["regs"][k] != b["regs"].get(k)
            },
            {},
        )


if __name__ == "__main__":
    compare.prepare()
    if not PATCHED.is_file():
        sys.exit("build it first: compare.py firmware/recipes/ddc_new_codes/recipe.json --build-only")
    {"behaviour": behaviour, "menu": menu}[sys.argv[1]]()
    print("FAILED:", FAILED)
    sys.exit(1 if FAILED else 0)
