# Drawing on the screen

> [!NOTE]
> **Emulator only.** These demos were never on a monitor. No firmware file and no patch file is written, and there is nothing here for the
> flash tool.

Small C programs that draw on the menu layer of the Dell UP2718Q, beside Dell's menu. Each is short, does one thing, and is there to be changed.
[What they look like](../../docs/osd/demos.md).

| Demo | Shows |
|---|---|
| `shapes.c` | Everything from filled rectangles: a frame, a ruler, a circle, a ring with a see-through middle, a slanted line, a crosshair |
| `text.c` | Text in Dell's font: left, centred, right, a shadow, a line that is cut off, a number |
| `pixels.c` | New letters and a small picture, with a palette and holes |
| `slider.c` | A level bar that follows the Up and Down buttons |
| `bounce.c` | Something that moves, and how to paint only what changed |
| `stopwatch.c` | A small readout that keeps counting |
| `snake.c` | A game: Up turns the snake left, Down turns it right |
| `gradient.c` | Colour gradients, which the emulator draws only approximately |

You need the [emulator and the compiler](../../docs/setup.md), and FILE: Dell's [update file](../../docs/firmwares.md#getting-a-firmware-file)
for the UP2718Q, version M2T102. A full dump of your own monitor with that version works too, and gives the same pictures.

```sh
poetry run python examples/drawing/demo.py --list
poetry run python examples/drawing/demo.py firmware-library/up2718q.dat shapes --out out/shapes.png
poetry run python examples/drawing/demo.py firmware-library/up2718q.dat slider --press up up down --out out/slider.png
poetry run python examples/drawing/demo.py firmware-library/up2718q.dat bounce --seconds 3 --out out/bounce.gif
```

`snake.c` can also play itself, and a film of the game is saved. `snake_play.py` reads the game from the emulator's memory and presses
the two buttons; `--free-letters` draws the words with the free font Roboto instead of Dell's.

```sh
poetry run python examples/drawing/snake_play.py firmware-library/up2718q.dat --out out/snake.gif --free-letters
```

One takes about 10 to 20 seconds. `--emu` and `--tools` say where the emulator and the compiler are, if not in the usual place, or
[two variables](../../docs/setup.md#tools-you-already-have) do. FILE is only read, and looked at first: whether it fits is known before the
compiler is needed.

## Add your own

1. Copy `shapes.c` to `NAME.c`. Its first line, a comment, is what `--list` prints.
2. Set `demo_area`: x, y, width and height on the 3840 x 2160 screen, above Dell's menu or left of it.
3. Draw in `demo_draw()`, with `fill()`, `text()` or `request()` from `draw.h`. Positions count from the corner of your area.
4. Only if it changes by itself: `demo_tick()`. Only if it uses buttons: `demo_action()`. Both call `redraw()` when there is something new.

That is all: `demo.py` finds the file. If it needs a button pressed or a longer wait before the picture, add it to `PRESS` or `WAIT` in
`demo.py`. If the emulator shows it only roughly, say how in `NOTES`.

## How it works

Dell's program marks the parts of the screen that changed. Its main loop then empties these parts in a hidden buffer, lets the menu draw itself
there, and copies them to the screen. `glue.c` joins in at three calls:

| Call in the firmware | The demo code does first |
|---|---|
| "Paint what has changed", in the main loop | Runs `demo_tick()` |
| "Painted, now show it", inside that | Runs `demo_draw()`, on top of what the menu drew |
| "A button was pressed" | Asks `demo_action()` whether the demo wants it |

So a demo uses Dell's own drawing functions, buffers and timing. `demo.py` checks with a checksum of its code that the program is M2T102 and refuses any other before it
changes anything. Then it puts the demo into the emulator's memory at `0x534000` and turns the three calls round. At the end it
empties the area, puts the calls back and gives the memory its old content.

Three mistakes that are easy to make:

* **Nothing appears, or it stays as it was.** Only parts asked for with `redraw()` reach the screen.
* **Text gets thicker each time.** Its soft edges mix with what is there. Fill the background first.
* **Drawing outside of the area.** The drawing engine does not check: it writes over whatever is there. `fill()`, `text()` and `request()` cut
  everything to `demo_area` first.

## What the emulator does not show

* **The video behind the menu**, and how the two are mixed. The grey in the pictures was added. Where a demo leaves a hole, a monitor shows
  the video.
* **Text exactly.** The letters come from your file, but their place and soft edges are a close copy.
* **Speed, and tearing.** A film from the emulator says nothing about how smooth it is on a monitor.
* **Exact colours.** The menu keeps 5 bits for each colour, and the emulator does too. The panel is not modelled.

## What is known from the monitor

The project's own menu runs on one monitor. It uses the same function for text, marks parts as changed in the same way, restarts the same timer and
lies at the same address. The other two places in `glue.c`, and the demos' rectangles, were only run in the emulator.

**The drawings are there only while Dell's menu is open.** When it closes, the firmware switches the layer off. Keeping it on is
[the open question](../../docs/osd/drawing.md#good-first-steps).

## For another monitor

The C of the demos would hardly change. What has to be found again, for a monitor that [draws its menu](../../docs/osd/approaches.md):

| Here | Look for |
|---|---|
| The drawing function and its records | [Menu discovery](../../docs/osd/tools.md#finding-the-menu-in-an-unknown-firmware) looks for it |
| "Mark as changed", "paint" and the three calls | The functions around it, by reading the code |
| Unused memory | A place that the running firmware neither reads nor writes: watch it in the emulator |
| Size and colour format of the layer, the see-through colour | [What is known of each](../../docs/osd/approaches.md#drawn-pictures) |

The addresses here fit the UP2718Q only. Monitors with [character cells](../../docs/osd/approaches.md#character-cells) have no such layer, and
none of this applies to them.
