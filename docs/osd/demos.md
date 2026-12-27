# Drawing demos

Small programs that draw on the menu layer of the Dell UP2718Q, beside Dell's menu. The code is in `examples/drawing/`, one short C file
for each picture. The drawing engine and the layer are explained under [Drawing on the screen](drawing.md).

> [!NOTE]
> **Emulator only.** None of these was ever on a monitor, and no file for one is written. The grey behind the pictures was added: a
> monitor shows the video there. The drawings are visible only while Dell's menu is open.

You need the [emulator and the compiler](../setup.md), and FILE:
Dell's [update file](../firmwares.md#getting-a-firmware-file) for the UP2718Q, version M2T102, or a full dump of your own monitor with
that version. The pictures are the same, apart from the letters in [Text](#text).

```sh
poetry run python examples/drawing/demo.py --list
poetry run python examples/drawing/demo.py FILE shapes --out out/shapes.png
```

## Shapes

![A blue frame with a ruler along its top edge, an orange disc, a blue ring, a small green crosshair and a slanted white line](images/demo-shapes.png)

`shapes.c`. The firmware has a function for filled rectangles, and that is enough for all of this.

* A line is a thin rectangle, and a frame is four of them.
* A disc is one rectangle for each row. The firmware has faster code for some round shapes, but nobody has worked it out.
* The hole in the ring is filled with the one colour that the layer does not show. Here a monitor shows the video.
* The slanted line climbs in steps. Smooth edges would need colours in between, mixed by hand.

## Text

![Lines of text: left, in the middle, right, with a shadow, one cut off with three dots, one with a number, and some accented, Cyrillic and Greek letters](images/demo-text.png)

`text.c`. The firmware's own function writes a line in its menu font, left, centred or right.

* **With your file the letters are Dell's.** The picture shows letters of the free font Roboto, put into the
  [menu font](fonts.md#change-or-add-a-letter) of a copy of the update file. The copy was used in the emulator only and then deleted:
  `poetry run python scripts/gen_font_pictures.py --demo FILE --out out/text.png`.

* A line that is too wide is cut and gets three dots.
* A shadow is the same text twice, the dark one first.
* A letter that the [font](fonts.md#which-characters) lacks is left out without a sign.
* There is no function here to put a number into a text, so the demo has its own few lines for it.

The place and the soft edges of the letters are a close copy of what a monitor would show, not exact.

## Own letters and pictures

![A house in blocks with a red roof, one yellow and one grey window, and the word HELLO in three sizes](images/demo-pixels.png)

`pixels.c`. Letters and a picture written as text in the C file, one character for each dot. No font and no icon of Dell's is used, so
the result is all yours to share.

* The palette is a few lines of C: which character means which colour.
* The left window is a hole through the whole layer: the video is seen there.
* Dots of one colour beside each other are drawn as one rectangle, which is much less work.

This is fine for something small. For large pictures the engine can copy from memory, as the menu does with its [icons](pictures.md). That is not
in the demos.

## A level bar with buttons

![A bar filled in yellow to about two thirds, with a scale below](images/demo-slider.png)

`slider.c`. The Up and Down buttons change the level. The demo sees each button before Dell's menu does and says whether it used it. All
other buttons still work the menu. For a real setting in the menu itself, see [`examples/menu-row`](../examples/index.md).

## Something that moves

![A yellow ball that bounces inside a green field and passes over a line](images/demo-bounce.gif)

`bounce.c`. The program looks at the firmware's millisecond counter and moves the ball 25 times a second. It asks for two small parts to be painted
again: where the ball was, and where it is now. Everything else stays as it is on the screen.

How smooth this is on a monitor, and whether it tears, is not known.

## A readout that keeps counting

![Green digits made of bars: 0014.2](images/demo-stopwatch.png)

`stopwatch.c`. A small box in the corner that is painted only when its number changes. A readout of the refresh rate would work the same way.
How to ask the firmware for the signal's details is in `firmware/menu/signal.c`.

## A game

![Moving picture, 12 seconds: a green snake eats ten red pieces, grows from 3 to 13 parts and runs into the wall. Bites and Length are counted at the top](images/demo-snake.gif)

`snake.c`. Snake, steered with two buttons of the monitor: Up turns the snake left and Down turns it right, as the snake sees it. The film
runs at 2.5 times the emulated speed, and the letters are Roboto.

* The rules are in `snake_game.h` and know nothing about a monitor, so they are also tested on a computer.
* The snake makes four steps a second. Only the part around what changed is painted.
* The firmware can empty more of the layer than a program asked for. The game therefore paints the whole box around its changes, or
  see-through gaps stay behind.
* The game stands still while the menu is closed.

`snake_play.py` plays it by itself, with the same two buttons, and saves the film:

```sh
poetry run python examples/drawing/snake_play.py FILE --out out/snake.gif --free-letters
```

## Gradients

`gradient.c`. The picture, and what is approximate about it: [Gradients](drawing.md#gradients).

## Not made, and why

| Idea | Why not |
|---|---|
| Something that stays when the menu closes | The firmware switches the layer off. This is [the open question](drawing.md#good-first-steps) |
| A second layer, or fading the layer | The emulator's menu pictures do not show it, and a second layer was never tried |
| Moving one of Dell's windows | It works, and the [Custom menu](changing.md#how-the-custom-menu-hooks-in) does it. The picture would show Dell's menu |
| Dell's icons | The function is the same as for text, with the number of the icon. The pictures are Dell's |
| Turned or mirrored pictures, slanted lines by the engine | The code is in the firmware. The emulator does not draw it |

## Make one yourself

Copy one of the files, change it, and run it: `examples/drawing/README.md` says how in four steps. It also says what is needed to carry the idea to
another monitor.
