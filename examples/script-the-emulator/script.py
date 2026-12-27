"""Drive a monitor's firmware in the emulator from Python. Standard library only.

    poetry run python examples/script-the-emulator/script.py FILE

FILE is an update file or a dump. It is only read, and nothing is sent to a real monitor. The class
`Emulator` can be copied for other scripts and tests; every request it can send is described in
emulator-rs/docs/serve.md.
"""
import argparse
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EMU = Path(os.environ.get("EMU_BIN") or
           ROOT / "emulator-rs/target/release" / ("emu.exe" if sys.platform == "win32" else "emu"))
# Pictures show the maker's menu. The emulator writes them only below .mstarfw/ (which git ignores) or a temporary folder.
FOLDER = ROOT / ".mstarfw/script-the-emulator"
BRIGHTNESS = 0x10  # the number of this setting in control messages (DDC/CI)


class EmulatorError(Exception):
    """The emulator refused a request, stopped, or took too long."""


class Emulator:
    """One running emulator. Use it with `with`, so that it is stopped in every case."""

    def __init__(self, emu=EMU, folder=FOLDER, limit=120):
        """`limit`: seconds of real time that one request may take."""
        if not Path(emu).is_file():
            raise EmulatorError(f"The emulator is missing: {emu}. How to build it: docs/setup.md")
        self.folder, self.limit = Path(folder).resolve(), limit
        self.folder.mkdir(parents=True, exist_ok=True)
        self.log = self.folder / "emulator.log"  # what the emulator prints besides its answers
        try:
            with self.log.open("w", encoding="utf-8") as log:
                self.process = subprocess.Popen(
                    [str(emu), "serve", "--scratch", str(self.folder)], stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=log, text=True, encoding="utf-8")
        except OSError as error:
            raise EmulatorError(f"{emu} cannot be started ({error}). How to build it: docs/setup.md") from None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.stop()

    def stop(self):
        """End the emulator. Gives its exit status: 0 when it ended by itself."""
        try:
            self.process.communicate('{"op": "shutdown"}\n', timeout=10)
        except (OSError, ValueError, subprocess.TimeoutExpired):  # already gone, already stopped, or stuck
            self.process.kill()
        return self.process.wait()

    def ask(self, op, **fields):
        """Send one request and return the result. One line of JSON goes out, one line comes back."""
        late = threading.Event()

        def give_up():
            late.set()
            self.process.kill()  # ends the wait for the answer below

        timer = threading.Timer(self.limit, give_up)
        timer.start()
        try:
            self.process.stdin.write(json.dumps({"op": op, **fields}) + "\n")
            self.process.stdin.flush()
            line = self.process.stdout.readline()
        except (OSError, ValueError):  # the emulator is gone
            line = ""
        finally:
            timer.cancel()
        if late.is_set():
            raise EmulatorError(f"{op}: no answer within {self.limit} seconds. The emulator was stopped.")
        try:
            answer = json.loads(line)
        except ValueError:
            said = self.log.read_text(encoding="utf-8", errors="replace").strip().splitlines()
            why = f"It said: {said[-1]}" if said else "It said nothing."
            raise EmulatorError(f"{op}: the emulator ended without an answer. {why}") from None
        if not answer["ok"]:
            raise EmulatorError(f"{op}: {answer['error']['message']}")
        return answer["result"]

    def load(self, file):
        """Start a firmware. What is known about the monitor comes from its board file."""
        file = Path(file).resolve()
        if not file.is_file():
            raise EmulatorError(f"The firmware file is missing: {file}. Where to get one: docs/firmware-files.md")
        try:
            found = self.ask("load", image=str(file))
        except EmulatorError as error:
            if "no profile matches" not in str(error):
                raise
            raise EmulatorError(f"The emulator knows no monitor that {file.name} belongs to. "
                                "What to do with such a file: docs/start-with-your-monitor.md") from None
        self.board, self.buttons, self.events = found["board"], found["keys"], found["events"]
        self.has_pictures = found["osd"] is not None

    def wait(self, milliseconds):
        """Let the firmware run. The time is the monitor's, not real time."""
        self.ask("run", ticks=milliseconds)

    def connect(self):
        """Plug in a 4K source, where the emulator has one for this monitor."""
        if "source_plug_dp1" in self.events:
            self.ask("event", name="source_plug_dp1")

    def press(self, button):
        """Press and release a button, then wait 3 seconds of the monitor's time for the menu to react."""
        self.ask("key", key=button, action="tap")

    def picture(self, name=None):
        """A fingerprint of the menu on the screen; the same picture has the same one. `name`: also save it as PNG.
        The file holds only the part that is drawn. `self.box` says where that is on the screen, or is None."""
        found = self.ask("osd", **({"png": name} if name else {}))
        self.box = found["box"]
        return found["digest"]

    def message(self, payload, change=False):
        """Send a control message and return the reply. `change` must be set for messages that are not questions."""
        answer = self.ask("ddc", payload=payload.hex(), allow_writes=change)
        if not answer["reply"]:
            raise EmulatorError(f"No reply to the message {payload.hex()}: {answer['ended']}")
        return bytes.fromhex(answer["reply"])

    def setting(self, number):
        """Ask for a setting. Gives (value, highest value)."""
        # length, 02 = answer, 00 = no error, number, kind, highest value (2 bytes), value (2 bytes), checksum
        reply = self.message(bytes([0x01, number]))
        if len(reply) != 10 or reply[1:4] != bytes([0x02, 0x00, number]):
            raise EmulatorError(f"The monitor does not know the setting {number:#x}. Its reply: {reply.hex()}")
        return int.from_bytes(reply[7:9], "big"), int.from_bytes(reply[5:7], "big")

    def change_setting(self, number, value):
        """Change a setting. The reply only says that the message arrived: ask again to see what was set."""
        self.message(bytes([0x03, number]) + value.to_bytes(2, "big"), change=True)


def menu_button(monitor):
    """The first button that puts something on the screen. The board files do not say which one it is."""
    before = monitor.picture()
    monitor.ask("snapshot", name="start")
    for button in sorted(monitor.buttons, key=lambda name: name != "menu"):  # "menu" first, if there is one
        if button == "power":
            continue
        try:
            monitor.press(button)
            if monitor.picture() != before:
                return button
        except EmulatorError:
            pass  # the firmware stopped at hardware that is not emulated; go back and try the next one
        finally:
            monitor.ask("restore", name="start")
    raise EmulatorError("No button puts anything on the screen.")


def show_menu(monitor):
    if not monitor.has_pictures:
        raise EmulatorError("The emulator cannot draw the menu of this monitor in a session.")
    button = menu_button(monitor)
    before = monitor.picture("before.png")
    monitor.press(button)
    after = monitor.picture("menu.png")
    print(f"Button {button}: the picture {'changed' if after != before else 'stayed the same'}")
    if monitor.box:
        print("On the screen: {width} x {height} pixels at {x}, {y}".format(**monitor.box))
    print(f"Saved: {monitor.folder / 'before.png'}\n       {monitor.folder / 'menu.png'}")


def change_brightness(monitor, value):
    now, highest = monitor.setting(BRIGHTNESS)
    print(f"Brightness: {now} of {highest}")
    monitor.change_setting(BRIGHTNESS, min(value, highest))
    now, highest = monitor.setting(BRIGHTNESS)
    print(f"Set to {min(value, highest)}, read back: {now} of {highest}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=Path, help="update file or dump")
    parser.add_argument("--brightness", type=int, default=40, help="value to set (default 40)")
    parser.add_argument("--emu", type=Path, default=EMU, help="the emulator, else EMU_BIN or the one built here")
    parser.add_argument("--folder", type=Path, default=FOLDER, help="where the pictures go")
    options = parser.parse_args()
    if not 0 <= options.brightness <= 0xFFFF:
        parser.error("--brightness: 0 or more, at most 65535")
    failed = False
    try:
        with Emulator(options.emu, options.folder) as monitor:
            monitor.load(options.file)
            print(f"Monitor: {monitor.board}, buttons: {', '.join(monitor.buttons) or 'none known'}")
            monitor.connect()
            monitor.wait(30_000)  # some firmwares take this long before they react to buttons
            for part in (show_menu, lambda m: change_brightness(m, options.brightness)):
                try:
                    part(monitor)
                except EmulatorError as error:
                    failed = True
                    print(f"Not done. {error}")
            print(f"Emulator ended with status {monitor.stop()}")
    except EmulatorError as error:
        sys.exit(str(error))
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
