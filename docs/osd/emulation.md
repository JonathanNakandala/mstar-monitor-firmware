# Menu emulation

The [emulator](../tools/emulator.md) can show a monitor's menus without the monitor. The firmware decides what to draw,
exactly as it would on the desk. The emulator catches the drawing and turns it into a picture.

For the steps, see
[Menus on your computer](tools.md).

## Try it

The KTC M27P20P's update file works as it is:

```sh
E=emulator-rs/target/release/emu
$E keys ktc.bin --script emulator-rs/crates/emu-keys/scripts/ktc_menu_walk.keys \
  --osd-render .mstarfw/ktc --osd-frames
```

It writes a picture for every step into `.mstarfw/ktc/`, in about 5 seconds.

**For the Dell UP2718Q, Dell's update file is enough.** You do not need to read your monitor.

```sh
printf 'plug\nwait 9000\ntap ok\ntap ok\n' | $E keys up2718q.dat --script - \
  --osd-render .mstarfw/dell --osd-crop 2405,1351,1330,632
```

`.mstarfw/dell/final.png` then shows the main menu, open at Brightness/Contrast. It was the same to the pixel as from a
full copy of the chip.

## How the picture is made

```mermaid
flowchart TD
    KEY["Button press"] --> FW["The monitor's firmware"]
    FW -->|"draw this"| A["Catch each<br/>request"]
    FW -->|"engine<br/>commands"| B["Model of the<br/>2D engine"]
    FW -->|"grid of<br/>characters"| C["Model of the<br/>character display"]
    A --> PIC["PNG, text picture<br/>or live window"]
    B --> PIC
    C --> PIC
```

| Way | Monitors | Good for | Option |
|---|---|---|---|
| Catch the drawing requests | Dell UP2718Q and UP3218K, Samsung G5 | Every step of a walk; also says what was drawn and where | `keys --osd-render` |
| Model the 2D engine | The same | A second opinion, closer to the hardware. Only the last screen of a run | `run --gfx-render` |
| Model the character display | KTC, Cooler Master GP27U, Dough | Menus built from character cells | `keys --osd-render` (KTC, GP27U), `run --cell-render` |

The first way needs to know where the drawing routine is. That is written in a menu description per firmware. For a new
one, [menu discovery](tools.md#finding-the-menu-in-an-unknown-firmware) looks for it.

## The live window

The window shows the menu with a row of buttons under it, and works like an emulator for a games console:

| Feature | Notes |
|---|---|
| Press buttons | With the mouse or the keyboard. Enter is OK, the arrow keys move, Escape goes back |
| Change the video source | Plug, unplug or blank an input; 1080p or 4K, HDR10, HLG |
| Open another firmware | From a list of the files it finds |
| Save and load | Nine slots, and rewind |
| Speed, pause, single step | |
| Zoom, screenshot | |
| Crash report | When the firmware stops, a file says where it was and how it got there |

It has been built and run on macOS and Windows 11. [How to start it](tools.md#window). `emu osd window --headless`
replays a script the same way without a screen, for tests.

## What is drawn and what is not

| Part of a menu | Drawn? |
|---|---|
| Boxes, lines, level bars | Yes |
| Pictures and icons | Yes |
| Text, in the menu's own fonts and languages | Yes. You choose the language with `--osd-lang` (Dell) |
| Pop-ups, moving windows, highlighted rows | Yes |
| Smooth edges of letters | Simplified |
| Rectangles with a [colour gradient](drawing.md#gradients) | Approximately. Rounding, dithering and what happens at a clipped edge are not known. The emulator counts them and says so, in text and JSON |
| The video behind the menu, and the menu's transparency | No |
| Exact colours on the panel | No. On the KTC and GP27U the order of red, green and blue is inferred |
| How fast the menu reacts | No |

No picture has been compared with a photo of a real menu yet. What has been compared is under
[How true are the pictures?](tools.md#how-true-are-the-pictures)

## Beware of the numbers in a menu

A menu shows what the firmware worked out from its inputs, and here the inputs are made up. An emulated information page
can say [83 Hz for a 60 Hz signal](../how/emulator-trust.md#an-example-of-a-wrong-number). Settings show the factory
defaults unless you give the emulator others.

## Which menus open

| Monitor | State |
|---|---|
| Dell UP2718Q | All main pages, in all its languages. The [Custom menu](../dell-up2718q/custom-firmware.md) was tested this way too |
| Dell UP3218K | Yes. Its place on the screen is worked out from a value that is inferred |
| KTC M27P20P, Cooler Master GP27U | The shortcut menus. The main menu that leads to the information page was not reached |
| Samsung Odyssey G5 | Start screens and the source list, not the main settings menu |
| Dough Spectrum One | Main menu, after a work-around for unreadable text |
| LG, HP, Dell S718QL | None |

**Dough.** All 13 builds looked at give a readable main menu after a fixed series of button presses. Opened the obvious
way, much of its text is unreadable, because the firmware has loaded a smaller layout and, without hardware the emulator
does not model, never reloads the menu's (emulator, inferred cause).

**Samsung and LG.** In the Samsung G5, holding one button for about 6 seconds of emulator time opens a menu state in the
firmware, with no change to its memory. What it looks like has not been checked. In the LG 28MQ780 the part that draws
windows is switched on by a flag that nothing in the application sets, so its pages open only if the emulator sets the
flag (emulator, code).
