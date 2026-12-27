# Menus on your computer

Four ways to see a menu without a monitor. All need your own firmware file, and the first three the [emulator](../setup.md#required).

| Tool | Use it to | What runs | Monitors |
|---|---|---|---|
| [Scripted pictures](#scripted-pictures) | Get a picture after each button press; compare before and after a change | The firmware, in the emulator | Dell UP2718Q and UP3218K, KTC, GP27U, Samsung G5 |
| [Window](#window) | Press the buttons yourself, or replay a script without a screen | The firmware, in the emulator | The same, and Dough |
| [Menu discovery](#finding-the-menu-in-an-unknown-firmware) | Find the drawing routines in a new firmware | The firmware, in the emulator | Any that boots far enough |
| [Menu simulator](../tools/menu-simulator.md) | See any page quickly, or try other colours, places and words | Nothing: it reads the menu tables | Dell UP2718Q |

Start with scripted pictures: the firmware itself decides what to draw. Pictures hold the maker's artwork, so the tools
write them under `.mstarfw/`; keep them to yourself.

## Scripted pictures

For the Dell UP2718Q, `dump.bin` below is a full copy of the chip or Dell's update file.

`emu keys` boots the image, follows a script of button presses and writes PNG and text pictures. An
[example](changing.md#example-rename-a-menu-entry) is above. For the Dell UP2718Q a menu walk is included:

```sh
emulator-rs/target/release/emu keys dump.bin --cache \
  --script emulator-rs/crates/emu-keys/scripts/dell_menu_walk.keys \
  --osd-render .mstarfw/walk --osd-frames
```

`--osd-frames` writes one picture per step, `--osd-lang` picks the language. KTC and GP27U have walk scripts beside it.
Some boards need their menu description named with `--osd-map` (files in `emulator-rs/data/osd/`); the Samsung is one, and
its script starts with `event source_present`. Script commands are described in `emulator-rs/docs/osd.md`.

`emu run IMAGE --ticks N --gfx-render DIR` is a second, independent view for graphics-plane menus: it models the chip's 2D
engine and draws only the screen at the end of the run.

## Window

`emu osd window` runs the same thing with a panel of buttons. Without a screen it follows a script and saves pictures
(`--headless`). The live window is a separate program:

```sh
cd emulator-rs/emu-window-winit
cargo run --release --locked -- ../../dump.bin
```

It needs extra packages (`cargo fetch` in that folder once) and has been built for macOS and Windows 11. Its keys, save
states and rewind are described in `emulator-rs/docs/window.md`.

The Dough needs a work-around to show readable menus; the window applies it and says so.

## Finding the menu in an unknown firmware

`osd-discover` looks for the routine that draws, the one that shows windows, the current screen number and the picture,
text and font partitions, and writes a candidate description with a grade for each. It reads the code, then presses the
buttons and watches.

```sh
cd emulator-rs
cargo run --release --locked -p emu-osd-discover --bin osd-discover -- IMAGE --out ../.mstarfw/discover
```

On the Dell UP2718Q it found all 11 values of the known description (`--calibrate` compares them). Its rules were written
from the Dell, so that is not an independent test. On other makers' images it finds leads, not finished descriptions. A
candidate is not used until a person accepts it.

## How true are the pictures?

**No picture has been compared with a photograph of a monitor.** The checks so far compare one reconstruction with another:

| Compared | Result |
|---|---|
| Scripted pictures with [a second renderer](../tools/menu-simulator.md#check-the-emulators-pictures) written separately (Dell) | 20 pictures equal to the pixel (a test that needs your own dump) |
| Scripted pictures with the 2D engine model (Dell) | Differ in about 1 to 3 % of the menu's pixels: text placement, smoothing, picture filtering |
| Character-cell menus (KTC, GP27U) | Every cell had a glyph. The order of the colour channels is inferred |

Not reproduced: the video behind the menu and how the menu blends with it, the exact smoothing of text, and anything the
panel does to the picture.
