"""EMULATOR ONLY: set a brightness that is too high and see what the Dell UP2718Q's firmware makes of it.

    poetry run python examples/brightness-limit/compare.py FILE               the stock firmware
    poetry run python examples/brightness-limit/compare.py FILE --watch 300   which code uses the value 300
    poetry run python examples/brightness-limit/compare.py FILE --fixed       stock and fixed, side by side

FILE is Dell's update file, version M2T102, or a full dump of your own monitor with that version. It is only read.
The fix is put into the emulator's memory: no firmware file is written and nothing is sent to a monitor.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "examples/script-the-emulator"))
from script import EMU, Emulator, EmulatorError  # noqa: E402

FOLDER = ROOT / ".mstarfw/brightness-limit"
PATCH = ROOT / ".mstarfw/patchkit/out/example-brightness-limit/pokes.json"  # written by patch.py
BRIGHTNESS = 0x10
BEFORE = 50  # set before each try, so that "ignored" can be seen
TRIES = (100, 101, 255, 256, 300, 1000)
MESSAGE, COPY = 0x4878E2, 0x46A484  # where the firmware keeps the message, and its copy of the value
PLACES = {MESSAGE + 1: "message: what to do", MESSAGE + 2: "message: which setting",
          MESSAGE + 3: "message: value, high byte", MESSAGE + 4: "message: value, low byte",
          COPY + 1: "copy: value, high byte", COPY: "copy: value, low byte"}


def start(monitor, file, patch=()):
    """Start the firmware with a computer connected. `patch`: address, old and new bytes; nothing is changed if the old ones differ."""
    if not file.is_file():
        raise EmulatorError(f"The firmware file is missing: {file}. Where to get one: docs/firmware-files.md")
    found = monitor.ask("load", image=str(file.resolve()), effects={"devices": True})
    if not found["board"].startswith("dell-up2718q"):
        raise EmulatorError(f"{file.name} is for another monitor: {found['board']}. Needed is one for the Dell UP2718Q.")
    monitor.events = found["events"]
    monitor.connect()
    monitor.wait(30_000)
    for change in patch:
        monitor.ask("write_mem", address=change["addr"], hex=change["new"], expect_old=change["old"])


def too_high(monitor):
    """Try each value. Gives what the monitor answers afterwards."""
    found = []
    for value in TRIES:
        monitor.change_setting(BRIGHTNESS, BEFORE)
        monitor.change_setting(BRIGHTNESS, value)
        found.append(monitor.setting(BRIGHTNESS)[0])
    return found


def everything_else(monitor):
    """Use the monitor in the normal way. Gives all that can be compared afterwards."""
    for value in range(101):
        monitor.change_setting(BRIGHTNESS, value)
    monitor.wait(5_000)  # the settings are saved 1 to 3 seconds after the last message
    changed = monitor.ask("effects")
    answers = [monitor.message(bytes([0x01, code])) for code in range(256)]
    return {"hardware registers written": changed["mmio"], "blocks of settings memory saved": changed["eeprom"],
            "answers to all 256 codes": answers}


def watch(monitor, value):
    """Set the brightness to `value` and list each use of the message and of the copy."""
    monitor.ask("trace", capacity=1000)
    monitor.ask("watch", action="set", address=MESSAGE + 1, length=4, kind="read")
    monitor.ask("watch", action="set", address=COPY, length=2, kind="rw")
    monitor.change_setting(BRIGHTNESS, value)
    print(f"{'code from':11}{'does':7}{'value':7}place")
    seen = []
    for event in monitor.ask("drain")["events"]:
        if event["kind"] == "watch":
            line = f"{event['pc']:#x}   {event['access']:7}{event['value']:02x}     {PLACES[event['address']]}"
            if line not in seen:
                print(line)
            seen.append(line)


def compare(emu, file):
    if not PATCH.is_file():
        raise EmulatorError("The fix is not built yet. First: "
                            "poetry run python -I compiler/patchkit/patch.py examples/brightness-limit/patch.toml")
    tries, rest = [], []
    for patch in ([], json.loads(PATCH.read_text())):
        for part, results in ((too_high, tries), (everything_else, rest)):  # each from a fresh start
            with Emulator(emu, FOLDER) as monitor:
                start(monitor, file, patch)
                results.append(part(monitor))
    print(f"Brightness is {BEFORE} before each line.\n\nset to   stock   fixed")
    for value, stock, fixed in zip(TRIES, *tries):
        print(f"{value:<9}{stock:<8}{fixed}")
    print("\nBrightness 0 to 100, one after the other:")
    same = True
    for name, stock in rest[0].items():
        equal = stock == rest[1][name]
        same &= equal
        print(f"{name:33}{len(stock):<6}{'all the same' if equal else 'DIFFERENT'}")
    return same and tries[1] == [value if value <= 100 else BEFORE for value in TRIES]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=Path, help="Dell's update file or a dump")
    what = parser.add_mutually_exclusive_group()
    what.add_argument("--watch", type=int, metavar="VALUE", help="show which code uses this value")
    what.add_argument("--fixed", action="store_true", help="compare with the fix that patch.py built")
    parser.add_argument("--emu", type=Path, default=EMU, help="the emulator, else EMU_BIN or the one built here")
    options = parser.parse_args()
    if options.watch is not None and not 0 <= options.watch <= 0xFFFF:
        parser.error("--watch: 0 to 65535")
    try:
        if options.fixed:
            return 0 if compare(options.emu, options.file) else 1
        with Emulator(options.emu, FOLDER) as monitor:
            start(monitor, options.file)
            if options.watch is not None:
                watch(monitor, options.watch)
            else:
                print(f"Brightness is {BEFORE} before each line.\n\nset to   read back")
                for value, now in zip(TRIES, too_high(monitor)):
                    print(f"{value:<9}{now}")
    except EmulatorError as error:
        sys.exit(str(error))
    return 0


if __name__ == "__main__":
    sys.exit(main())
