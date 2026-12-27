# Drawing on the screen

The Dell UP2718Q draws its menu with a small graphics engine and shows it on a layer above the video. The same parts could draw other
things: a crosshair, a clock, a ruler.

> [!NOTE]
> **Nothing here but the menu ever ran on a monitor.** The Dell has no crosshair, timer or other overlay. The [demos](demos.md)
> ran in the emulator. The ideas are starting points, with what is known and what is a guess.

It applies to monitors that [draw their menus](approaches.md#drawn-pictures). Addresses are for the Dell only.

The engine's registers: [registers of menu drawing](../chip/register-reference/drawing.md).

## How it works

```mermaid
flowchart TD
    CODE["Program:<br/>stock menu or your code"] --> ENG["2D engine"]
    FONT[("Fonts, pictures")] --> ENG
    ENG --> HID["Hidden buffer"]
    HID -->|"engine copies<br/>changed parts"| SHOW["Shown buffer"]
    SHOW --> LAY["Graphics layer<br/>place, size, fading"]
    VID["Finished video"] --> MIX["Mixer"]
    LAY --> MIX
    MIX --> PANEL["Panel"]
```

### The 2D engine

| It can | Known from |
|---|---|
| Fill a rectangle | Used by the menu; modelled in the emulator |
| Copy a rectangle, also between buffers | Same |
| Draw text: a copy that turns 2-bit letter shapes into a colour with soft edges | Same |
| Stretch a picture while copying | Same |
| Leave out one colour while copying (colour key) | Same |
| Blend with what is underneath | Same, for text |
| Fill with a gradient | The code is in Dell's program. Modelled approximately in the emulator, not tried on a monitor: see [below](#gradients) |
| Turn a picture by 90, 180 or 270 degrees, mirror, draw lines, draw a slanted copy | The code is in Dell's program. Not modelled in the emulator, not tried |

The engine writes straight into memory. **A wrong address or size overwrites whatever is there, without an error.** It has a guard that can
limit it to one area; whether Dell's program uses that guard is not known.

#### Gradients

Dell's program has complete code for filling a rectangle with a colour gradient. The stock menus do not use it: all 28 fill styles in its
tables are plain. The only gradient styles found there belong to a small page that nothing in the program was found to open (code).

* The stock routine for a filled rectangle (kind 2) takes two colours and a style: `1` plain, `2` left to right, `4` top to bottom,
  `0x16` and `0x32` there and back, `0x64` diagonal (code).
* For a gradient it gives the engine a start colour and a slope per colour, and switches on the engine's dithering, which may hide the
  steps (code, emulator; the effect is inferred).
* **The emulator draws it approximately**, and nobody has tried it on a monitor. The slopes are those the firmware works out. How the
  chip rounds and dithers can be learned only from a real one ([open question](../open-questions/picture.md#gradients-in-the-menu)).
* One other firmware is known to use it: the LG 28MQ780 draws a bar from nearly black to red. Its menu opens only when the emulator
  [sets a flag](emulation.md#which-menus-open) (emulator).
* A row of thin plain rectangles does the same without the gradient code. 32 of them cost the processor about 27 times the work of one
  gradient fill. With 32 levels per colour, black to white has 32 steps, 20 pixels each on a bar of 640 (computed).

![Colour gradients drawn by the emulator](images/gradient-emulator.png)

*A demo in the emulator. **The gradients are approximate.** From the top: across; down, diagonal, there and back in both
directions; a level bar at 70 %; black to white as one gradient, and below it as 32 plain rectangles.*

The demo is [`examples/drawing/gradient.c`](../examples/index.md). It is for the emulator only.

### Buffers

| | |
|---|---|
| Size | 3840 x 2160 at 2 bytes per pixel: 16.6 MB |
| Number | Three: one hidden, two for showing (emulator) |
| Colour | 32 levels each of red, green and blue, and one bit for see-through |

The menu draws in the hidden buffer and copies only the rectangles that changed. Something drawn outside those rectangles stays invisible: the
project's own patches ran into this.

### Layers

The chip has **four graphics layers** (code). The Dell uses one; the UP3218K joins two for its 8K screen.

| Property | What is known |
|---|---|
| Size and place | Set per layer. The Samsung uses small ones, the Dell one as large as the screen |
| Pixel formats | 16-bit with 1 bit of see-through (Dell), 32-bit with 8 bits (Samsung). Others exist |
| Fading | One value for the whole layer: the menu's Transparency, from 100 % down to about 37 % (inferred) |
| See-through colour | One colour, which the Dell sets to a nearly black one |
| Place in the picture path | After the 3D colour table: a test table darkened the video and not the menu (seen) |
| Which layer is on top | Not known |

**When the menu closes, the stock program switches the layer off** (emulator). That is the main obstacle for anything that should stay.

### Tearing, speed and delay

* Whether the copy to the shown buffer waits for the end of a refresh is not known. Things that stand still cannot tear; a moving one might.
* Showing a full-screen layer moves about 1 GB per second (arithmetic), half as much as a 4K video stream. A layer of 128 x 128 costs almost
  nothing. How much the memory has to spare is [not known](../chip/windows.md#how-much-memory-it-takes).
* The layer is mixed in after the picture is ready, so it should add no delay to the video (inferred, not measured).

## Beside the menu

An overlay of your own can live in one of two places:

| | On the menu's layer | On a layer of its own |
|---|---|---|
| How | Draw after the menu has drawn, into the same buffer | Set up a second, small layer with a small buffer |
| Good | Works today in the emulator ([below](#a-first-cross)), no new hardware setting | Stays while the menu opens and closes; its own fading; cheap |
| Bad | Vanishes with the menu. To stay, the layer must be kept on, and the menu's repaints must be followed | Never tried on the Dell. Needs the layer registers and the order of layers to be worked out |

Either way:

* Memory comes from the program's own allocator, as the Custom menu does it. A fixed address that looks free can be in use.
* Watch the menu: when it opens where your drawing is, hide yours.
* The menu turns with the monitor. An overlay has to follow, or say that it does not.
* Update it from the main loop, not from an interrupt, and wait until the engine is idle.

## A first cross

The [demos](demos.md) show more, with a script that runs them: shapes, text, own letters, a slider, something that moves.
This cross was made with the patch kit instead.

Drawn by new code in the emulator, with the stock routine for a filled rectangle:

![Left: a small green cross in the middle of a grey screen, with a grey block at the bottom right where the menu is. Right: the cross enlarged, four green bars with dark edges and an open centre](images/cross-emulator.png)

*Left the whole screen; the light block covers Dell's menu. Right the cross, enlarged. The background colour was added; the emulator draws no
video.*

* Eight rectangles: four dark ones, four green ones on top. The dark edge keeps it visible on any background.
* The menu itself did not change by a single pixel.
* **It is there only while the menu is open.** When the menu closed, so did the cross, as described above.
* Emulator only. It never ran on a monitor.

The whole code, for the [patch kit](../examples/index.md). The `stock_` names are described in the
[function reference](../dell-up2718q/functions.md):

```c
#include "stock_up2718q.h"

#define KIND_FILL 2u
#define KIND_PICTURE 4u
#define CX 1920
#define CY 1080

static const uint32_t green[3] = {0xff00ff00u, 0xff00ff00u, 1};
static const uint32_t dark[3] = {0xff101010u, 0xff101010u, 1};
static uint32_t busy;

static void bar(void *dc, const uint32_t *colour, int x, int y, int w, int h) {
    const struct stock_osd_rect r = {(int16_t)x, (int16_t)y, (int16_t)w, (int16_t)h};
    stock_osd_draw_primitive(KIND_FILL, colour, dc, &r);
}

/* After each picture that the menu draws. `busy`: the drawing done here comes through here too. */
uint32_t after_draw(uint32_t result, uint32_t kind, const void *record, void *dc, const void *rect) {
    (void)record;
    (void)rect;
    if (busy || stock_ui_page != 1 || kind != KIND_PICTURE)
        return result;
    busy = 1;
    for (int side = -1; side <= 1; side += 2) {
        bar(dc, dark, CX + (side < 0 ? -42 : 10), CY - 4, 32, 8);
        bar(dc, dark, CX - 4, CY + (side < 0 ? -42 : 10), 8, 32);
        bar(dc, green, CX + (side < 0 ? -40 : 12), CY - 2, 28, 4);
        bar(dc, green, CX - 2, CY + (side < 0 ? -40 : 12), 4, 28);
    }
    busy = 0;
    return result;
}
```

```toml
name = "cross-demo"
sources = ["cross.c"]

[[wrap]]
function = "osd_draw_primitive"
after = "after_draw"
proto = "uint32_t (uint32_t kind, const void *record, void *dc, const void *rect)"

[check]
behaviour = "differs"
walk = "differs"
```

It redraws the cross far more often than needed, which is fine for a demonstration only. The patch kit was used to build it; its full check (test
inputs and the walk through nine menus) was not run on it.

### Seeing your own drawing

1. Build with the [patch kit](../examples/index.md), as for `menu-row`. It needs your own copy of the Dell's firmware.
2. Look at the pictures of its menu walk, or load the result into `emu serve` and ask for a picture after each key
   ([scripted pictures](tools.md#scripted-pictures)).
3. For drawing that does not go through the stock routine, `emu run --gfx-render` shows the 2D engine and all four layers. It takes a whole
   image, not a patch.

The emulator does not show video behind the layer, soft blending with it, or tearing.

## A crosshair

| Monitor | What is known |
|---|---|
| Dough Spectrum One | The menu has a Crosshair setting; it was switched on in the emulator. How the cross looks was not recorded |
| KTC M27P20P | Crosshair, Timer (15 to 90 minutes) and FPS Counter are texts of the game assist menu, which was drawn in the emulator. The cross itself was not |
| Samsung Odyssey G5 | Menu texts only: a "virtual aim point" with two shapes that can be moved with the button and put back to the middle |
| Cooler Master GP27U | No text for one was found |
| Dell UP2718Q and UP3218K | None |

KTC and Dough use [character cells](approaches.md#character-cells), so theirs is probably one or a few cells with a special shape
(inferred). On the Dell it would be:

1. **A small layer**, about 128 x 128, in the middle of the screen: 32 KB.
2. **A see-through background**: every pixel but the cross marked see-through.
3. **The cross**: a few filled rectangles, drawn once.
4. **A row in the menu**: off, shape, colour. Off after every start, like the other options of the Custom menu.
5. **Moving it**: change the layer's position; nothing is redrawn.
6. **Hiding it** while a menu or message is shown there, in PIP and PBP, and with no signal.

Steps 2 to 4 are the same work as the Custom menu and known to be possible. Step 1 is what nobody has tried.

> **Is it fair?** Opinions differ. Some games and tournaments treat any added crosshair as cheating or forbid such monitor functions. Read the rules before you use one with others.

## Ideas

*Works*: done on the Dell's menu or patterns. *Likely*: every part is known, not put together. *Guess*: an important part is unknown.

| Idea | Needs | Can new code get the information? | Difficulty | State |
|---|---|---|---|---|
| Crosshair, dot, circle | A layer that stays | None needed | Medium | Likely |
| Refresh rate and input readout | The same, and a font | Yes: the [Signal screen](../chip/inputs.md#the-signal-screen) already reads it | Medium | Likely; inside the menu it exists |
| Frame rate counter | The same | Only the signal's refresh rate. That equals the game's frame rate only with FreeSync | Medium | Guess |
| HDR details of the signal | The same | HDR on or off and PQ or HLG are shown today. The source's stated peak is known to the HDR code here | Small, in the menu | Likely |
| Timer, stopwatch | A layer that stays | Yes, a millisecond counter | Medium | Likely |
| Clock | The same | No clock was found in the monitor. A computer would have to send the time | Medium | Likely, with a computer |
| Ruler and grid for lining things up | Lines only | The screen's size is fixed | Small on the menu's layer | Likely |
| Safe areas, 21:9 or 4:3 frame lines | Lines or solid bars | Fixed numbers. The video's own shape: yes | Small to medium | Likely |
| Black bars, dimmed surround | A large layer with holes. Dimming needs its own fading value | Yes | Medium | Likely for black, guess for dimming |
| Test patterns | The chip's own pattern generator, not the layer | None needed | Done: white, window, colour cycle | Works (emulator) |
| Dead pixel test | Full-screen colours | None needed | Done: the colour cycle | Works (emulator) |
| More patterns: grey steps, checkerboard | Rectangles on the layer | None needed | Small | Likely |
| Messages from a computer | Text on the layer, and a [control message](../dell-up2718q/control.md) to carry it | The live calibration build already receives data | Medium | Likely |
| Colour patch for calibration without a computer | A patch on the layer | None needed | Medium | Limited use, see below |
| Border around the small picture (PIP) | Four rectangles | Yes: its place and size are settings | Small to medium | Likely |
| Magnifier | The video's pixels in the program's buffer | **No.** The layer holds only what the program draws. No way to copy from the video was found | - | Not supported by the evidence |
| Zoom of the whole picture | The scaler, not the layer | Stock enlarges some HDMI pictures a little (overscan) | Large | Guess |

**About the colour patch.** The layer comes after the 3D colour table, so a patch drawn there is **not** corrected by the calibration. It could
check the panel and backlight, but not a finished calibration. The menu's layer also has only 32 levels per colour. The pattern generator may sit
elsewhere in the path; where is not known.

## What to be careful about

* **Burned-in shapes.** Something bright that stands still for hours can leave a temporary shadow on an LCD and a lasting one on an OLED. Keep it
  thin and not white, and switch it off with a timer.
* **HDR brightness.** The layer does not go through the HDR curve. In HDR the backlight is high, so full white on the layer may be glaring
  (inferred, not measured). Use grey.
* **Backlight zones.** Whether the zone statistics see the layer is not known. If they do not, a cross over a dark scene could be too dim; if they
  do, it could light up a zone and make a [halo](../glossary.md).
* **Reading a value is not free.** Read signal details about twice a second, as the Signal screen does, not in every loop.
* **Try it in the emulator first.** Putting your own code on a monitor means [writing flash](../safety.md).

## Good first steps

1. Run one of the [demos](demos.md), change it, and look at it in the emulator.
2. Make one of your own: a grid, or frame lines for 21:9.
3. Then the real question, which would open most of the list: **keep a layer on while the menu is closed.** Work out in the emulator which
   registers switch the Dell's layer on, then try a small second one.
