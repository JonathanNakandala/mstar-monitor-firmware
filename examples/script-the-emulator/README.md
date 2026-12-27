# Drive the emulator from Python

A Python program that starts a firmware in the emulator, presses a button, saves pictures of the menu, and reads and changes the brightness
as a computer would. It needs the [emulator](../../docs/setup.md#required), Python without extra packages, and an
[update file or a dump](../../docs/firmware-files.md). The file is only read, and nothing is sent to a real monitor.

```sh
poetry run python examples/script-the-emulator/script.py firmware-library/up2718q.dat
```

```text
Monitor: dell-up2718q-update, buttons: button1, button2, button3, exit, menu, power
Button menu: the picture changed
On the screen: 507 x 64 pixels at 3223, 2024
Saved: .../.mstarfw/script-the-emulator/before.png
       .../.mstarfw/script-the-emulator/menu.png
Brightness: 75 of 100
Set to 40, read back: 40 of 100
Emulator ended with status 0
```

This takes 5 to 20 seconds. `before.png` is a single empty pixel, because nothing is on the screen yet. `menu.png` holds
only the part of the screen that is drawn. It shows the maker's menu, so keep it to yourself: git ignores `.mstarfw/`.

| Option | Meaning |
|---|---|
| `--brightness 60` | The value to set |
| `--emu FILE` | The emulator, if it is not in `emulator-rs/target/release/`. The variable `EMU_BIN` does the same |
| `--folder FOLDER` | Where the pictures and `emulator.log` go. It must be below a folder named `.mstarfw`, or in the system's temporary folder |

The exit status is 1 if a part could not be done, with the reason in the output.

## Which monitors

Tried with the update files of these monitors, and with a full dump of the UP2718Q:

| Monitor | Button and picture | Brightness |
|---|---|---|
| Dell UP2718Q | Yes | Yes |
| Dell UP3218K, M2T102 and M2T204 | Yes | Yes. M2T102 counts to 255 here |
| Dough Spectrum One | Yes | Yes |
| KTC M27P20P, Cooler Master GP27U | Yes | Yes, but 40 is read back as 39, and the highest value is 197 (KTC) or 255 (GP27U) |
| Samsung Odyssey G5, LG 28MQ780 | No menu pictures in a session | Not in a session. `emu ddc` sends single messages |
| LG 27GP950, HP U28, Dell S718QL | No buttons or menu known | Where the firmware keeps its messages is not known |

Nothing in the program is made for one monitor. The names of the buttons come from the
[board file](../../docs/tools/boards.md), and the program tries them until one puts something on the screen. A monitor that gets
[a board file](../../docs/tools/add-monitor.md) with buttons, menu and messages works too.

## Use it for your own tests

The class `Emulator` in [script.py](script.py) stands on its own:

```python
from script import Emulator

with Emulator() as monitor:
    monitor.load("firmware-library/up2718q.dat")
    monitor.connect()          # plug in a 4K source
    monitor.wait(30_000)       # 30 seconds of the monitor's time
    monitor.press("menu")
    monitor.picture("menu.png")
    monitor.change_setting(0x12, 60)          # contrast
    assert monitor.setting(0x12)[0] == 60
```

* `ask()` sends any other request: `monitor.ask("mem", ...)` reads memory, for example. All of them are in
  [serve.md](../../emulator-rs/docs/serve.md).
* The emulator gives the same result each time, so a test needs no waiting in real time and no repeats.
* `monitor.ask("snapshot", name="ready")` and `monitor.ask("restore", name="ready")` go back to an earlier point much faster than a new start.
* A request that takes longer than two minutes ends the emulator with an error. `Emulator(limit=600)` allows more.
* A firmware that stops at hardware the emulator does not know gives an `EmulatorError`, not a wrong answer.

For tests without a program of your own, `emu test` runs [files with steps and expected results](../../emulator-rs/docs/serve.md).
