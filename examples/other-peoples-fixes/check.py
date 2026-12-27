"""Run stock and changed firmware side by side in the emulator. Files only: nothing is sent to a monitor.

    poetry run python examples/other-peoples-fixes/check.py samsung FILE
    poetry run python examples/other-peoples-fixes/check.py lg FILE
    poetry run python examples/other-peoples-fixes/check.py dough FILE [--patches FOLDER]
    poetry run python examples/other-peoples-fixes/check.py s718ql FILE

FOLDER is `patches/` of a copy of dough_es07d03_firmware. FILE and FOLDER are only read.
"""
import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
EMU = Path(os.environ.get("EMU_BIN") or ROOT / "emulator-rs/target/release/emu")
TOOLS = Path(os.environ.get("AEON_LLVM_BIN") or ROOT / "toolchain-work/llvm-build/bin")
NEEDED = {"samsung": ("samsung-odyssey-g5", "Samsung's file for the LC34G55T, version 1005.3, unpacked from its ZIP"),
          "lg": ("lg-27gl850", "LG's file for the 27GL850-B, version V3.3"),
          "dough": ("dough-spectrum-one", "Dough's file for the Spectrum One ES07D03, version Beta 03"),
          "s718ql": ("dell-s718ql", "Dell's file for the S718QL projector, version M0R005")}
JUMP, CALL = 1, 0


def branch(at, to, kind):
    """The instruction at `at` that calls or jumps to `to`."""
    return (0xE4000000 | ((to - at) << 1) & 0x03FFFFFE | kind).to_bytes(4, "big")


class Bench:
    def __init__(self, image, tools, emu, work):
        self.image, self.tools, self.emu, self.work = image, tools, emu, work

    def fits(self, monitor):
        """Is it a file for this monitor? Only then is the compiler needed. The versions are told apart later, by the old bytes."""
        board, wanted = NEEDED[monitor]
        run = subprocess.run([self.emu, "board", "detect", self.image], capture_output=True, text=True)
        found = run.stdout.split()[1] if run.returncode == 0 else None
        if found != board:
            why = f"is for another monitor: {found}" if found else "is no firmware that the emulator knows"
            raise SystemExit(f"{self.image.name} {why}.\nNeeded is {wanted}: docs/firmware-files.md. Nothing was changed.")

    def build(self, name, board, at, **stock):
        """Compile one of the C files here for the address `at`. Returns a change: address, old bytes, new bytes."""
        obj, out = self.work / f"{name}.o", self.work / f"{name}.bin"
        subprocess.run([self.tools / "clang", "--target=aeon-unknown-elf", f"-maeon-board={board}", "-Os",
                        "-ffreestanding", "-Wall", "-c", HERE / f"{name}.c", "-o", obj], check=True)
        subprocess.run([self.tools / "ld.lld", "--oformat=binary", f"-Ttext={at:#x}", "-e", "0", obj, "-o", out,
                        *(f"--defsym={k}={v:#x}" for k, v in stock.items())], check=True)
        code = out.read_bytes()
        return at, bytes(len(code)), code  # the place must be empty

    def call(self, at, args, changes, start="main-loop", stops=()):
        """Call a function of the running firmware. Returns its result, or the address of `stops` it reached."""
        pokes = self.work / "pokes.json"
        pokes.write_text(json.dumps([{"addr": a, "old": old.hex(), "new": new.hex()} for a, old, new in changes]))
        command = [self.emu, "call", self.image, hex(at), "--at", start, "--pokes", pokes, "--json",
                   "--args", ",".join(map(str, args)), *(x for s in stops for x in ("--stop", hex(s)))]
        run = subprocess.run(command, capture_output=True, text=True)
        if run.returncode or not run.stdout.strip():
            raise SystemExit(run.stderr)
        answer = json.loads(run.stdout.strip().splitlines()[-1])
        return answer["r3"] if answer["returned"] else hex(answer["pc"])


def samsung(bench, _):
    board = "samsung-odyssey-g5"
    test = bench.build("samsung_test", "aeon-r2-generic", 0x399900, answer_message=0x270EB3)
    ours = bench.build("samsung_shown_input", board, 0x399820)
    site, back = 0x26FC9B, 0x26FCD3
    glue = (site, bytes.fromhex("98eec0a00981f8e5"), branch(site, ours[0], CALL) + branch(site + 4, back, JUMP))
    names = {9: "DisplayPort", 6: "HDMI"}
    print("asked on      on the screen  stock says    C here says")
    for asked in (0, 1):
        for shown in (0, 1):
            old, new = (bench.call(test[0], (asked, shown), [test, *extra]) for extra in ([], [ours, glue]))
            print(f"{names[9 - 3 * asked]:13} {names[9 - 3 * shown]:14} {names[old]:13} {names[new]}")


def lg(bench, _):
    board = "aeon-r2-generic"  # the compiler has no list of confirmed instructions for this monitor
    test = bench.build("lg_test", board, 0x203900, message_waits=0x28C3A6, power_state=0x2A2F4A, poll_step=0x2AC721)
    ours = bench.build("lg_all_inputs", board, 0x203800, poll_channel=0x295F5B)
    site = 0x2AC764
    hook = (site, bytes.fromhex("e7fb8208"), branch(site, ours[0], CALL))
    text = {0: "taken", 1: "still waits"}
    print("on the screen  message on DisplayPort: stock, C here")
    for shown, name in ((0, "DisplayPort"), (1, "HDMI 1"), (2, "HDMI 2")):
        old, new = (bench.call(test[0], (shown,), [test, *extra], "app") for extra in ([], [ours, hook]))
        print(f"{name:14} {text[old]}, {text[new]}")


def s718ql(bench, _):
    board = "aeon-r2-generic"  # the instructions of this projector were not counted: take the careful list
    video, colour, stock = 0x1AC05B, 0x1C6FE9, 0x1821C0
    test = bench.build("s718ql_test", board, 0x182300, show_video=video)
    names = {"stock_show_video": stock, "stock_plain_colour": stock + 16}
    ours = bench.build("s718ql_no_signal", board, 0x182100, **names)
    ours_colour = ours[0] + ours[2].index(bytes.fromhex("1c21fc"), 1)  # the second function
    changes = [ours]
    for site, old, back, new in ((video, "1c21ec0d2110", stock, ours[0]), (colour, "1c21e00d211c", stock + 16, ours_colour)):
        first = bytes.fromhex(old)  # the two instructions that our jump replaces run in `back`
        changes += [(back, bytes(10), first + branch(back + 6, site + 6, JUMP)),
                    (site, first, branch(site, new, JUMP) + bytes.fromhex("9800"))]
    print("asked to show video with:  stock shows, C here shows")
    for screen, text in ((0, "a picture"), (4, "no signal, page 4"), (11, "no signal, page 11")):
        old, new = (bench.call(test[0], (screen,), [test, *extra]) for extra in ([], changes))
        print(f"{text:26} {('a plain colour', 'video')[old]}, {('a plain colour', 'video')[new]}")


class Session:
    """A running monitor: buttons, messages and memory."""

    def __init__(self, bench, changes):
        self.process = subprocess.Popen([bench.emu, "serve", "--scratch", bench.work / "serve"], text=True,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.ask("load", image=str(bench.image))
        self.ask("run", ticks=9000)
        for at, old, new in changes:
            self.ask("write_mem", address=at, hex=new.hex(), expect_old=old.hex())
        self.tap("f7", 2500)  # the first press only ends the start-up

    def ask(self, op, **fields):
        self.process.stdin.write(json.dumps({"op": op, "id": 1, **fields}) + "\n")
        self.process.stdin.flush()
        answer = json.loads(self.process.stdout.readline())
        if not answer["ok"]:
            raise SystemExit(f"{op}: {answer['error']['message']}")
        return answer["result"]

    def byte(self, at):
        return bytes.fromhex(self.ask("mem", address=at, length=1)["hex"])[0]

    def tap(self, key, gap=50):
        self.ask("key", key=f"code_{key}", action="tap", hold=120, gap=gap)
        return self.byte(0x457854)

    def message(self, *payload):
        text = bytes([0x80 | len(payload), *payload])
        check = 0x6E ^ 0x51
        for value in text:
            check ^= value
        for at, data in ((0x47EB40, text + bytes([check])), (0x45410C, bytes([len(text) + 1])), (0x453B4C, b"\5")):
            self.ask("write_mem", address=at, hex=data.hex())
        self.ask("run", ticks=200)

    def close(self):
        self.process.stdin.close()
        self.process.wait()


def dough(bench, patches):
    board = "dough-spectrum-one"
    test = bench.build("dough_test", board, 0x202C00, set_limits=0x260E0E, no_signal=0x26A7C5, scan_step=0x25FE39)
    ours = bench.build("dough_menu_flag", board, 0x202900, stock_step=0x20BD37)
    site = 0x262128
    versions = {"stock": [], "C here": [ours, (site, bytes.fromhex("e7f5381e"), branch(site, ours[0], CALL))]}
    names = ("d6-standby-lock", "osd-lock-ignore", "menu-flag-clear", "port-accept", "port-nosignal",
             "standby-timeout", "scan-one-round")
    for name in names if patches else ():
        edits = json.loads((patches / f"{name}.json").read_text())["edits"]
        versions[name] = [(int(e["addr"], 16), bytes.fromhex(e["old"]), bytes.fromhex(e["new"])) for e in edits]
    for name, changes in versions.items():
        accept, give_up = (lambda word: (word & 0xFFFF, word >> 16))(bench.call(test[0], (0, 1), [test, *changes]))
        countdown = bench.call(test[0], (1, 0), [test, *changes])
        tries = next(n for n in range(12) if bench.call(test[0], (2, n), [test, *changes], stops=(0x2653EA, 0x26A809))
                     == hex(0x26A809))
        monitor = Session(bench, changes)
        monitor.message(0x03, 0xD6, 0, 4)
        locked = monitor.byte(0x48251C) >> 4 & 1
        opens = monitor.tap("f7") == 8
        monitor.close()
        monitor = Session(bench, changes)
        steps = [monitor.tap("f7"), monitor.tap("fb"), monitor.tap("df")]
        stuck = monitor.byte(0x453C72) & 1
        monitor.close()
        if steps != [8, 12, 6]:
            raise SystemExit(f"{name}: the menu did not open and close as expected: {steps}")
        print(f"{name}\n  after 'standby' by message: lock mark {locked}, input menu {'opens' if opens else 'stays shut'}"
              f"\n  after the input menu was left by a button: mark {stuck}"
              f"\n  accept after {accept * 20} ms, give up after {give_up * 20} ms, 'No signal' at decision {tries + 1},"
              f" standby after {countdown} s")
    blocked = bench.call(test[0], (2, 0x109), [test], stops=(0x2653EA, 0x26A809)) != hex(0x26A809)
    print(f"stock with the mark left set: 'No signal' is {'never shown' if blocked else 'shown'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("monitor", choices=("samsung", "lg", "dough", "s718ql"))
    parser.add_argument("file", type=Path)
    parser.add_argument("--patches", type=Path)
    parser.add_argument("--emu", type=Path, default=EMU, help="the emulator, else EMU_BIN or the one built here")
    parser.add_argument("--tools", type=Path, default=TOOLS,
                        help="folder with the compiler, else AEON_LLVM_BIN or the one built here")
    options = parser.parse_args()
    if not options.file.is_file():
        parser.error(f"{options.file} is missing (FILE, the firmware). Where to get one: docs/firmware-files.md")
    if not options.emu.is_file():
        parser.error(f"{options.emu} is missing (the emulator, --emu or EMU_BIN). How to build it: docs/setup.md")
    with tempfile.TemporaryDirectory() as work:
        bench = Bench(options.file.resolve(), options.tools, options.emu, Path(work))
        bench.fits(options.monitor)
        for name in ("clang", "ld.lld"):
            if not (options.tools / name).is_file():
                parser.error(f"{options.tools / name} is missing (the compiler, --tools or AEON_LLVM_BIN). How to build it: docs/setup.md")
        {"samsung": samsung, "lg": lg, "dough": dough, "s718ql": s718ql}[options.monitor](bench, options.patches)


if __name__ == "__main__":
    main()
