# The live window

`emu-window-winit` shows the emulated monitor's menu in a window and lets you press its buttons. How to build it is in
[Seeing the menus](../../docs/osd/tools.md#window). Pressing H shows the keys.

```text
emu-window-winit FLASH_IMAGE [--library DIR] [--source FILE] [--zoom N|fit] [--lang N] [--no-cache] [--drawn-menu]
```

`--help` lists all options. `emu osd window --headless SCRIPT` runs the same logic without a screen.

## Keys

| Key | Does |
|---|---|
| Enter, Space, Right | OK |
| Up or W, Down or S | Up, Down |
| Escape, Backspace, Left | Back |
| P, 1 | Power, button 1 |
| F1, F2 | Plug and unplug a source |
| T, R | Pause, rewind |
| F5, F9 | Save and load a state; F6 and F7 choose the slot |
| F8, F12 | Write a report, save a screenshot |
| X | Send a control message |
| + - 0 Z | Zoom in, out, fit, smooth |
| M, H | The window's own menu, help |

You can also click the buttons under the picture. A board whose button meanings are unknown has one button for each, on the
keys 1 to 9.

On the Dell, the first OK shows the shortcut bar and the second opens the main menu.

A press always lasts 300 ticks of the monitor's time, however long you hold the key. Held longer, it repeats slowly.

## The menus

* **File** lists the firmware files at the top of the repository and in `firmware-library/`, and any folder given with `--library`.
  Files that cannot run are grey, with the reason. Only the few bytes that identify a firmware are read for this.
* **Source** plugs, unplugs, blanks and changes the source on each port, and opens a [source file](source.md). Files in
  `.mstarfw/sources/` are listed. On the Dell, unplug DisplayPort before you try HDMI: the firmware stays on the input it has.
* **Emulation** pauses, steps, resets and changes the speed.

macOS shows them in the system menu bar, other systems at the top of the window.

## Going back, and reports

* Every 5000 ticks, and before a key press, the window keeps a copy of the machine. R goes back to the newest; press it again to go
  further. This also works after the program has stopped.
* If the firmware stops, time stands still, the status line says why, and a report is written: the registers, the calls, the last
  code that ran and the keys you pressed. The state is saved too, so `emu restore IMAGE STATE.emst --press ok` can repeat it.
* All files go to `.mstarfw/window/`. **They contain memory of the firmware: do not share them.**
* A saved state loads only in the same build of the emulator, with the same image.

## Which monitors

| Monitors | What you see |
|---|---|
| Dell UP2718Q, UP3218K, Samsung G5 | The menu with its icons |
| KTC M27P20P, Cooler Master GP27U, Dough | The menu with its icons; the order of the colours is inferred |

Other boards are grey in the list.

## The code

`crates/emu-window` has everything except the window: it builds without a screen and without a window library, and its tests run
everywhere. `emu-window-winit/` is a separate workspace with its own lock file, so its many dependencies stay out of the emulator.
The backend passes keys in and shows the finished picture; it knows nothing about monitors.
