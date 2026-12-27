"""EMULATOR ONLY: a sound level that holds, stock and changed firmware side by side.

    poetry run python examples/volume/check.py FILE

FILE is Dell's update file for the UP2718Q, version M2T102, or a full dump of your own monitor with that
version. It is only read. The change is made in the emulator's memory: no firmware file is written and
nothing is sent to a monitor.
"""
import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
EMU = Path(os.environ.get("EMU_BIN") or ROOT / "emulator-rs/target/release/emu")
TOOLS = Path(os.environ.get("AEON_LLVM_BIN") or ROOT / "toolchain-work/llvm-build/bin")

# A dump and Dell's update file. Both hold the same program, which the checksum of its code decides.
UPDATE = "dell-up2718q-update"
BOARDS = ("dell-up2718q", UPDATE)
CODE, CODE_END = 0x208000, 0x330000  # the firmware's own functions
CODE_SHA256 = "aba74304be31982c596a818085ddf94a12a0a4f25f0dd3fb78719c2714d77e01"
NEEDED = ("Needed is Dell's update file for the UP2718Q, version M2T102, or a full dump of a monitor with that "
          "version: docs/firmware-files.md. Nothing was changed.")

ROUTINE = 0x20E2A1  # the small routine all four callers use: 7 bytes, the second instruction jumps to LEVEL
ROUTINE_BYTES = bytes.fromhex("5ca506e7fffbc1")
LEVEL = 0x20E084  # the firmware's level function
LEVEL_BYTES = bytes.fromhex("1c21ec0d2110")
OURS = 0x375000  # unused space, all zero

# How the script watches: it stops at the firmware's two functions that write to the hardware.
WRITE_16, WRITE_BIT = 0x24280E, 0x24256B
MAIN = 0x112D36  # level register of the main output
PAIRS = range(0x112D20, 0x112D30, 2)  # four pairs, left and right
LEVEL_BITS = 0x7FF  # in steps of 1/8 dB down
SWITCH = 0x44A  # the pin that is switched with the mute
SILENT = 113  # dB down: from here on the firmware means silence
POWER_BUTTON = 12  # what the standby processor reports when the button starts the monitor


def jump(at, to):
    """The instruction at `at` that jumps to `to`."""
    return (0xE4000000 | ((to - at) << 1) & 0x03FFFFFE | 1).to_bytes(4, "big")


def build(tools, work, down=None):
    """Compile volume.c for the address OURS. `down` replaces the level chosen in the file."""
    obj, out = work / "volume.o", work / "volume.bin"
    choice = [] if down is None else [f"-DDOWN_DB={down}"]
    subprocess.run([tools / "clang", "--target=aeon-unknown-elf", "-maeon-board=dell-up2718q", "-Os",
                    "-ffreestanding", "-Wall", "-Wextra", *choice, "-c", HERE / "volume.c", "-o", obj],
                   check=True)
    subprocess.run([tools / "ld.lld", "--oformat=binary", f"-Ttext={OURS:#x}", "-e", "sound_level",
                    f"--defsym=stock_sound_level={LEVEL:#x}", obj, "-o", out], check=True)
    symbols = subprocess.run([tools / "llvm-nm", obj], check=True, capture_output=True, text=True).stdout
    start = next(int(line.split()[0], 16) for line in symbols.splitlines() if line.endswith(" sound_level"))
    return out.read_bytes(), OURS + start


def changes(code, entry):
    """What to change: address, old bytes, new bytes."""
    return [(OURS, bytes(len(code)), code), (ROUTINE, ROUTINE_BYTES[:4], jump(ROUTINE, entry))]


def whole_chip(update, work):
    """Dell's update file is the beginning of the flash. Gives a temporary file of the chip's 16 MiB; the rest is blank."""
    path = Path(work) / "whole-chip.bin"
    path.write_bytes(update.read_bytes().ljust(1 << 24, b"\xff"))
    return path


class Monitor:
    """The firmware running in the emulator. Keeps the level of each output, in dB down."""

    def __init__(self, emu, image, work, edits):
        self.process = subprocess.Popen([emu, "serve", "--scratch", work], text=True,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL)
        self.image, self.work, self.edits = image, work, edits

    def __enter__(self):
        try:
            self.start()
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_):
        self.process.stdin.close()
        self.process.stdout.close()
        self.process.wait()

    def ask(self, op, **fields):
        self.process.stdin.write(json.dumps({"op": op, "id": 1, **fields}) + "\n")
        self.process.stdin.flush()
        answer = json.loads(self.process.stdout.readline())
        if not answer["ok"]:
            raise SystemExit(f"{op}: {answer['error']['message']}")
        return answer["result"]

    def memory(self, at, length):
        parts = [self.ask("mem", address=at + n, length=min(1024, length - n))["hex"] for n in range(0, length, 1024)]
        return bytes.fromhex("".join(parts))

    def load(self, **options):
        """Start the firmware and check that it is the program the addresses belong to. Nothing is changed here."""
        try:
            self.board = self.ask("load", image=str(self.image), **options)["board"]
        except SystemExit as error:
            raise SystemExit(f"{self.image.name} does not start in the emulator ({str(error).split(" (")[0]}).\n{NEEDED}") from None
        if self.board not in BOARDS:
            raise SystemExit(f"{self.image.name} is for another monitor: {self.board}.\n{NEEDED}")
        if hashlib.sha256(self.memory(CODE, CODE_END - CODE)).hexdigest() != CODE_SHA256:
            raise SystemExit(f"{self.image.name} holds another version of the UP2718Q's program.\n{NEEDED}")

    def start(self, **options):
        """Start the firmware, check every old byte, and only then change anything."""
        self.load(effects={"devices": True}, **options)
        if self.board == UPDATE:  # the emulator's cables and signals (connect) are known for the whole chip only
            self.image = whole_chip(self.image, self.work)
            self.load(effects={"devices": True}, **options)
        known = [(ROUTINE, ROUTINE_BYTES), (LEVEL, LEVEL_BYTES), *((at, old) for at, old, _ in self.edits)]
        for at, old in known:
            if bytes.fromhex(self.ask("mem", address=at, length=len(old))["hex"]) != old:
                raise SystemExit(f"Other bytes than expected at {at:#x}: another version. Nothing was changed.")
        for at, old, new in self.edits:
            self.ask("write_mem", address=at, hex=new.hex(), expect_old=old.hex())
        self.levels, self.switch = {}, 0
        for at in (WRITE_16, WRITE_BIT):
            self.ask("break", action="set", pc=at, stop=True)

    def run(self, ticks):
        """Let it run. Returns the smallest number of dB down that was set on any output, or None."""
        loudest = None
        while ticks > 0:
            stop = self.ask("run_until", ticks=ticks, until=[{"kind": "halt"}])
            ticks -= stop["ticks"]
            if stop["reason"] == "budget":
                break
            if stop["reason"] != "break":
                raise SystemExit(f"The firmware stopped: {stop['reason']}")
            register, value, mask = self.ask("regs")["r"][3:6]
            if stop["pc"] == WRITE_BIT:
                self.switch = value & 1 if register == SWITCH else self.switch
            elif mask == LEVEL_BITS and (register == MAIN or register in PAIRS):
                self.levels[register] = (value & LEVEL_BITS) / 8
                loudest = min(self.levels[register], 999 if loudest is None else loudest)
        self.compare()
        return loudest

    def compare(self):
        """The emulator also keeps the last value of every register. It must agree with what we saw."""
        last = self.ask("effects")["mmio"]
        for register, level in self.levels.items():
            low, high = (last[f"{0xA0000000 + 2 * register + side:#x}"]["last"] for side in (0, 1))
            if ((high << 8 | low) & LEVEL_BITS) / 8 != level:
                raise SystemExit(f"Register {register:#x} was changed by something this script does not watch.")

    def connect(self, port, signal, before=None, then=None):
        """Plug a computer or a player in. `before`: (port, signal) that is unplugged first."""
        steps = [("plug", port, signal)] if before is None else [
            ("plug", *before), ("unplug", before[0]), ("plug", port, signal)]
        steps += [then] if then else []
        timeline = [dict(zip(("do", "port", "signal"), step), at={"ticks": 3 * n})
                    for n, step in enumerate(steps)]
        ports = {step[1] for step in steps}
        self.ask("source", file={
            "schema": "emu.source/1", "board": "dell-up2718q",
            "devices": {name: device for name, device in DEVICES.items() if PORTS[name] in ports},
            "ports": {port: name for name, port in PORTS.items() if port in ports},
            "signals": {step[2]: SIGNALS[step[2]] for step in steps if len(step) > 2},
            "timeline": timeline})


def _sound(kind):
    return {"timing": "cta:16", "format": "rgb", "depth": 8,
            "audio": {"kind": kind, "channels": 2, "rate_khz": 48}}


PORTS = {"computer": "dp1", "player": "hdmi1"}
DEVICES = {"computer": {"kind": "pc", "link": "dp", "dp": {"rate": "hbr2", "lanes": 4}},
           "player": {"kind": "player", "link": "hdmi"}}
SIGNALS = {"4k": {"timing": "cta:97", "format": "rgb", "depth": 8},
           "1080p": {"timing": "cta:16", "format": "rgb", "depth": 8},
           "plain": _sound("lpcm"), "compressed": _sound("nonpcm")}


def events(monitor):
    """The things that make the firmware set the level again. Gives (name, loudest level set meanwhile)."""
    dp, hdmi = "dp1", "hdmi1"
    monitor.connect(dp, "4k")
    yield "Computer connected, 4K", monitor.run(8000)
    monitor.connect(dp, "4k", then=("blank", dp))
    yield "Signal lost", monitor.run(1500)
    monitor.connect(dp, "4k")
    yield "Signal back", monitor.run(8000)
    monitor.connect(dp, "4k", then=("mode", dp, "1080p"))
    yield "Change to 1080p", monitor.run(8000)
    monitor.connect(hdmi, "plain", before=(dp, "1080p"))
    yield "Input change to HDMI", monitor.run(16000)
    monitor.connect(hdmi, "plain", then=("mode", hdmi, "compressed"))
    yield "Compressed while playing", monitor.run(9000)
    monitor.connect(hdmi, "compressed", then=("unplug", hdmi))
    yield "Cable unplugged", monitor.run(9000)
    monitor.connect(hdmi, "compressed")
    yield "Compressed from start", monitor.run(12000)
    monitor.connect(hdmi, "compressed", then=("mode", hdmi, "plain"))
    yield "Normal sound again", monitor.run(9000)
    monitor.ask("key", key="power", action="down")
    yield "Power button: standby", monitor.run(3000)
    monitor.start(keep_eeprom=True, wake_cause=POWER_BUTTON)
    monitor.connect(hdmi, "plain")
    yield "Switched on again", monitor.run(24000)


def measure(emu, image, work, edits):
    """One row per event: name, level of the main output, levels of the pairs, switch, loudest meanwhile."""
    with Monitor(emu, image, work, edits) as monitor:
        return [(name, monitor.levels.get(MAIN), [monitor.levels.get(r) for r in PAIRS], monitor.switch, loudest)
                for name, loudest in events(monitor)]


def text(down):
    if down is None:
        return "-"
    return "silent" if down >= SILENT else f"{-down:g} dB" if down else "0 dB"


def table(stock, ours):
    lines = [f"{'':26}{'level afterwards':22}loudest level set meanwhile",
             f"{'event':26}{'stock':11}{'changed':11}{'stock':11}changed"]
    for old, new in zip(stock, ours):
        lines.append(f"{old[0]:26}{text(old[1]):11}{text(new[1]):11}{text(old[4]):11}{text(new[4])}")
    return "\n".join([*lines, "", "silent: muted by the firmware.   -: the firmware set no level."])


def require(parser, file=None, emu=None, tools=None):
    """Stop with what is missing and where to get it."""
    build = "How to build it: docs/setup.md"
    needed = [(file, "FILE, the firmware", "Where to get one: docs/firmware-files.md"),
              (emu, "the emulator, --emu or EMU_BIN", build)]
    if tools:
        needed += [(tools / name, "the compiler, --tools or AEON_LLVM_BIN", build) for name in ("clang", "ld.lld", "llvm-nm")]
    for path, what, how in needed:
        if path and not path.is_file():
            parser.error(f"{path} is missing ({what}). {how}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=Path)
    parser.add_argument("--emu", type=Path, default=EMU, help="the emulator, else EMU_BIN or the one built here")
    parser.add_argument("--tools", type=Path, default=TOOLS,
                        help="folder with the compiler, else AEON_LLVM_BIN or the one built here")
    options = parser.parse_args()
    require(parser, options.file, options.emu)
    print("EMULATOR ONLY. Never tried on a monitor. No firmware file is written.\n", flush=True)
    with tempfile.TemporaryDirectory() as folder:
        work, image = Path(folder), options.file.resolve()
        with Monitor(options.emu, image, work / "look", []):  # does the file fit? Only then is the compiler needed
            require(parser, tools=options.tools)
        ours = changes(*build(options.tools, work))
        with ThreadPoolExecutor() as both:
            print(table(*both.map(lambda name, edits: measure(options.emu, image, work / name, edits),
                                  ("stock", "ours"), ([], ours))))
    print("\nThis is what the firmware writes to the chip. Whether the line-out follows it is not known.")


if __name__ == "__main__":
    main()
