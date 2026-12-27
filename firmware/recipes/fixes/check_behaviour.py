#!/usr/bin/env python3
"""Start the stock and the fixed image in the emulator and check the two faults that need a prepared settings memory.

    poetry run python -I firmware/recipes/compare.py firmware/recipes/fixes/recipe.json --build-only
    poetry run python -I firmware/recipes/fixes/check_behaviour.py [clamp|reset|hdr ...]

clamp: a bad table byte in every picture record. reset: what each factory reset route does to the calibration slots and to the
rest of the EEPROM. hdr: Uniformity Compensation across HDR (not patched; stock restores it). Emulator only; the settings memory is the emulator's own."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "firmware/recipes"))
import compare  # noqa: E402

EMU = compare.BIN / "emu"
SCRATCH = compare.WORK / "fixes" / "behaviour"
IMAGES = {
    "stock": compare.STOCK,
    "fixes": SCRATCH.parent / "flash_patched.bin",
}
CAL = slice(0x9792, 0x1D378)  # the two calibration slots and their two 7-byte summaries
SUMMARIES = 0x1D36A
HOURS = range(0x0C01, 0x0C05)  # usage seconds: move with run time
RECORDS, INPUT_STRIDE, WINDOW_STRIDE = 0x1CEB, 0x8C, 0x23
FACTORY_FLAGS = 0x46E0E4  # deferred factory requests; bit 0 is what the C8 command sets
USER_FLAGS = 0x46E0D6  # main-loop request halfword (low byte first); bit 1 is what DDM's FactoryReset (AF) sets
DDM_STATE = (0x46A337, 5)  # the main loop serves USER_FLAGS only in this state


class Emu:
    def __init__(self, tag: str) -> None:
        self.image, self.dir = IMAGES[tag], SCRATCH / tag
        self.dir.mkdir(parents=True, exist_ok=True)
        self.p = subprocess.Popen(
            [EMU, "serve", "--scratch", self.dir],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            cwd=ROOT,
        )

    def ask(self, op: str, /, **fields):
        self.p.stdin.write(json.dumps({"op": op, **fields}) + "\n")
        self.p.stdin.flush()
        reply = json.loads(self.p.stdout.readline())
        if not reply["ok"]:
            raise RuntimeError(f"{op}: {reply['error']['message']}")
        return reply["result"]

    def load(self, eeprom: bytes | None = None, signal: bool = True):
        extra = {"effects": {"devices": True}}
        if eeprom is not None:
            (self.dir / "in.bin").write_bytes(eeprom)
            extra["eeprom"] = str(self.dir / "in.bin")
        self.ask("load", image=str(self.image), board="dell-up2718q", **extra)
        if signal:
            self.source({"timing": "cta:97"})
            self.run(30000)

    def source(self, signal: dict) -> None:
        self.ask(
            "source",
            file={
                "schema": "emu.source/1",
                "board": "dell-up2718q",
                "devices": {"d": {"kind": "pc", "link": "dp"}},
                "ports": {"dp1": "d"},
                "signals": {"s": signal},
                "timeline": [{"at": {"ticks": 0}, "do": "plug", "port": "dp1", "signal": "s"}],
            },
        )

    def run(self, ticks: int) -> None:
        self.ask("run", ticks=ticks)

    def mem(self, address: int, length: int = 1) -> bytes:
        return bytes.fromhex(self.ask("mem", address=address, length=length)["hex"])

    def eeprom(self) -> bytes:
        self.ask("eeprom", path=str(self.dir / "out.bin"))
        return (self.dir / "out.bin").read_bytes()

    def taps(self, *keys: tuple[str, int]) -> None:
        for key, gap in keys:
            self.ask("key", key=key, action="tap", hold=300, gap=gap)


def first_boot_eeprom() -> bytes:
    e = Emu("stock")
    e.load()
    return e.eeprom()


# --- clamp ---------------------------------------------------------------------------------------------------------------------


def clamp(base: bytes) -> list[str]:
    bad, problems = bytearray(base), []
    for i in range(4):
        for w in range(4):
            record = RECORDS + i * INPUT_STRIDE + w * WINDOW_STRIDE
            bad[record + 1], bad[record + 9] = (
                0xFF,
                1,
            )  # table select out of range; preset ComfortView, which uses it
    for tag in IMAGES:
        e = Emu(tag)
        try:
            e.load(bytes(bad))
            e.ask("ddc", payload="0110")
            booted, how = True, "boots and answers Get brightness"
        except RuntimeError as err:
            booted, how = False, str(err)[:90]
        print(f"clamp {tag}: {how}")
        if booted != (tag == "fixes"):
            problems.append(f"clamp {tag}: booted {booted}")
    return problems


# --- factory reset ---------------------------------------------------------------------------------------------------------------


def osd_reset(e: Emu) -> None:
    down = [("down", 3000)]
    e.taps(
        ("ok", 8000),
        ("ok", 8000),
        *down * 8,
        ("ok", 8000),
        *down * 7,
        ("ok", 8000),
        ("button2", 3000),
        ("ok", 60000),
    )


def vcp04(e: Emu) -> None:
    e.ask("ddc", payload="03040001", allow_writes=True)
    e.run(60000)


def request(flags: int, bit: int, state: tuple[int, int] | None = None):
    """Make the request as the handler would (RAM write: the protocol in front of it is not driven here)."""

    def set_bit(e: Emu) -> None:
        for address, value in ([state] if state else []) + [(flags, e.mem(flags)[0] | bit)]:
            e.ask("write_mem", address=address, hex=f"{value:02x}", expect_old=e.mem(address).hex())
        e.run(60000)

    return set_bit


def clear_user_area(e: Emu) -> None:
    e.ask("ddc", payload="c01103", allow_writes=True)
    e.run(3000)
    e.taps(("button1", 5000), ("ok", 60000))


FACTORY_MODE = "c01103"  # bits 1 and 2 of settings +0xC3B


def in_factory_mode(action):
    def run(e: Emu) -> None:
        e.ask("ddc", payload=FACTORY_MODE, allow_writes=True)
        e.run(3000)
        action(e)

    return run


# route: (action, the fixes image still erases)
ROUTES = {
    "osd": (osd_reset, False),
    "vcp04": (vcp04, False),
    "ddm-af-request": (request(USER_FLAGS, 2, DDM_STATE), False),
    "factory-c8-request-in-factory-mode": (in_factory_mode(request(FACTORY_FLAGS, 1)), True),
    "factory-menu-clear-user-area": (clear_user_area, True),
    "vcp04-in-factory-mode": (in_factory_mode(vcp04), True),
}


def reset(base: bytes) -> list[str]:
    marked, problems = bytearray(base), []
    for at in range(CAL.start, CAL.stop):
        marked[at] = (at * 7 + 3) & 0xFF
    marked = bytes(marked)
    for name, (action, factory) in ROUTES.items():
        after = {}
        for tag in IMAGES:
            e = Emu(tag)
            e.load(marked)
            # a settings change first, so that "the reset ran" is visible
            e.ask("ddc", payload="03100014", allow_writes=True)
            e.run(20000)
            action(e)
            brightness = bytes.fromhex(e.ask("ddc", payload="0110")["reply"])[-2]
            after[tag] = e.eeprom()
            changed = [i for i in range(CAL.start, CAL.stop) if after[tag][i] != marked[i]]
            erases = tag == "stock" or factory
            print(
                f"reset {name} {tag}: brightness 20 -> {brightness}, calibration bytes changed {len(changed)}"
            )
            if brightness == 20:
                problems.append(f"reset {name} {tag}: the reset did not run")
            if bool(changed) != erases:
                problems.append(
                    f"reset {name} {tag}: {len(changed)} calibration bytes changed, erase expected: {erases}"
                )
        rest = [
            i
            for i, (a, b) in enumerate(zip(after["stock"], after["fixes"]))
            if a != b and not CAL.start <= i < CAL.stop and i not in HOURS
        ]
        same_cal = after["stock"][CAL] == after["fixes"][CAL]
        print(
            f"reset {name}: EEPROM outside the slots differs at {[hex(i) for i in rest]}; slots equal: {same_cal}"
        )
        if rest or same_cal != factory:
            problems.append(f"reset {name}: stock and fixes differ beyond the erase")
    return problems


# --- uniformity across HDR -------------------------------------------------------------------------------------------------------


def hdr(_base: bytes) -> list[str]:
    problems = []
    for tag in IMAGES:
        e = Emu(tag)
        e.load()
        e.ask("ddc", payload="03e40001", allow_writes=True)
        e.run(20000)
        pointer = int.from_bytes(
            e.mem(0x3BFD70, 4), "little" if e.mem(0x3BFD70)[0] == 0x60 else "big"
        )
        seen = [e.mem(pointer + 0xC3F)[0] & 0x40]
        for signal in (
            {"timing": "cta:97", "hdr": "hdr10", "colorimetry": "bt2020"},
            {"timing": "cta:97"},
        ):
            e.source(signal)
            e.run(60000)
            seen.append(e.mem(pointer + 0xC3F)[0] & 0x40)
        print(f"hdr {tag}: uniformity bit before, during, after HDR: {[bool(x) for x in seen]}")
        if [bool(x) for x in seen] != [True, False, True]:
            problems.append(f"hdr {tag}: {seen}")
    return problems


CHECKS = {"clamp": clamp, "reset": reset, "hdr": hdr}

if __name__ == "__main__":
    compare.prepare()
    if not IMAGES["fixes"].is_file():
        sys.exit("build it first: compare.py firmware/recipes/fixes/recipe.json --build-only")
    start = first_boot_eeprom()
    assert start[0x0C00] == 0x27, "first boot did not finish"
    found = [p for name in (sys.argv[1:] or CHECKS) for p in CHECKS[name](start)]
    print("FAIL\n" + "\n".join(found) if found else "PASS")
    sys.exit(1 if found else 0)
