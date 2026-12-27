# Overscan: when the Dell cuts the edges off

With some HDMI signals the Dell UP2718Q does not show the outermost 1.5 % of the picture on each side, and enlarges the rest to fill the
screen.

> **How sure this is.** Read in Dell's program and run in the [emulator](../tools/emulator.md). **Nobody has checked it on the monitor.**
> Interlaced signals could not be fully emulated: only the program's decision was seen, with the signal type put in by hand.

![Left: a source picture with an orange border that is cut off. Right: the screen, where the border is gone and the rest is slightly larger](images/overscan.svg)

## What overscan is

Old television tubes could not show a picture exactly to its edge, so broadcasts kept a margin that sets were expected to hide. The edge could
also hold noise and data lines. Many flat televisions kept the habit: they cut a little off and enlarge the rest. That enlarging is **overscan**.

A computer or a game console uses the picture to its last line. There overscan does harm: menu bars, scores or text at the edge are cut.

## Which signals are trimmed

The width and height are each cut to 97 %. This table is for a source that does **not** mark its picture as computer content
([see below](#the-mark-that-turns-it-off)).

| Signal over HDMI | Sent as RGB | Sent as YCbCr (4:4:4 or 4:2:2) |
|---|---|---|
| 480p, 576p, 720p at 50 or 60 Hz | Whole | **Trimmed** |
| 480i, 576i, 1080i at 50 or 60 Hz (interlaced) | **Trimmed** | **Trimmed** |
| 1080p | Whole | Whole |
| 4K, and computer sizes such as 1280 x 1024 | Whole | Whole |

RGB and YCbCr are two ways to send colour. Video players and televisions prefer YCbCr, computers RGB. **Interlaced** means that each
pass carries only every second line.

| Signal | Cut off left and right, each | Top and bottom, each | Evidence |
|---|---|---|---|
| 640 x 480 | 10 pixels | 8 lines | Emulator, whole signal |
| 720 x 576 | 11 | 9 | Emulator, whole signal |
| 1280 x 720 | 20 | 11 | Emulator, whole signal |
| 1920 x 1080 interlaced | 29 | 17 | Emulator, decision only |

On the 27-inch screen that is about 9 mm left and right and 5 mm at the top and bottom (arithmetic).

**DisplayPort.** The program does not leave it out, so YCbCr at 480, 576 or 720 lines is probably trimmed there too (inferred). RGB
is not: progressive sizes are spared in RGB on any input. **PIP and PBP** windows go through the same code (code).

## How the program decides

```mermaid
flowchart TD
    S["New signal, or new window layout"] --> I{"Marked as<br/>computer content?"}
    I -->|yes| W["Whole picture"]
    I -->|no| V{"A video size with<br/>480 to 1080 lines?"}
    V -->|no| W
    V -->|yes| L{"Interlaced?"}
    L -->|yes| T["Trim to 97 %"]
    L -->|no| C{"RGB, or<br/>1080 lines?"}
    C -->|yes| W
    C -->|no| T
```

No setting is asked on the way, and Dell's menu has no row for it (code).

### The mark that turns it off

An HDMI source sends short notes about its picture. One bit in them says **IT content**: this is computer content, show every pixel. With it
come four kinds: graphics, photo, cinema and game. The Dell only looks at whether the mark is there. All four kinds give the whole picture, and "game"
does nothing else (code; the emulator's sources never set the mark, so this branch was read, not run).

## What you see, and who is affected

* **Cut edges.** Lines, clocks, scores or menu bars at the border are missing or half gone.
* **Softer text and lines.** 720p would fit the 4K screen exactly three times. After trimming it is enlarged 3.1 times, so fine lines fall
  between pixels (arithmetic; not looked at).

| Source | Affected? |
|---|---|
| Computer sending RGB, or 1080p or 4K | No |
| Computer sending 720p as YCbCr | Yes, unless it sets the mark. Some computers choose YCbCr by themselves when they take the monitor for a television |
| Older consoles, disc players and set-top boxes at 480, 576 or 720 lines, or 1080i | Probably. It depends on what they send, which was not tested |
| Newer ones at 1080p or 4K | No |

## Is it happening to you?

1. Make a picture of exactly the size your source sends. This script needs Python and Pillow:

    ```python
    from PIL import Image, ImageDraw

    W, H = 1280, 720                       # the size your source really sends
    picture = Image.new("RGB", (W, H), "black")
    draw = ImageDraw.Draw(picture)
    for i in range(0, 40, 4):              # ten frames, one every 4 pixels
        draw.rectangle((i, i, W - 1 - i, H - 1 - i), outline="red" if i == 0 else "white")
    picture.save("border-720p.png")
    ```

2. Show it full screen, not enlarged by the player or the desktop.
3. **All ten frames, the outer one red: nothing is trimmed.** If the red one is missing, count the white ones that are left. For trimmed 720p
   expect five at the sides (20 of 40 pixels gone) and seven at the top and bottom (11 lines gone).

A source can trim or shrink the picture itself. Set its own "overscan", "screen size" or "safe area" option to the full picture first. The Custom menu's
[Signal screen](../chip/inputs.md#the-signal-screen) shows the size and whether the colour is RGB or YCbCr.

## What to do with Dell's firmware

Any one of these is enough:

1. **Send 1080p, or better 4K,** the screen's own size.
2. **Send RGB.** Look for "RGB", "PC mode" or "output colour format". This does not help with interlaced signals.
3. **Send a progressive signal** (480p, 720p) as RGB instead of 480i, 576i or 1080i.
4. **Let the source set the mark.** It may be called "content type" or "IT content"; any choice other than "none" does.

## What Overscan: Off in the Custom menu does

In the [Custom menu](menu-map.md#status-signal-and-fixes): Status > Fixes and options > **Overscan**. *Stock* leaves Dell's behaviour, *Off* shows 100 %
of every signal.

The change is two numbers in Dell's program: 97 and 97 become 100 and 100. The result is what Dell's own code gives a source that sets the mark. In the
emulator the listed formats came out whole, and all others stayed as they were.

| | |
|---|---|
| State | Installed on the test monitor, **never checked there with a trimmed signal** |
| Takes effect | When the monitor next sets the picture up: after a change of signal or layout, not at once |
| After power-off | Back to Stock. The menu stores nothing, and it loads only 30 seconds or more after power-on |
| Side effect | Old recordings, analogue sources behind a converter and some set-top boxes may show noise, black or flickering lines at the edge. That is what overscan hides |
| Does not do | Undo trimming made by the source itself. Improve interlaced pictures otherwise |

For the change itself see the [patch recipes](patch-recipes.md).

## A bug or a choice?

**A choice, with a switch missing.**

| Speaks for a choice | Speaks for a fault |
|---|---|
| The program has a 97 % written into it, and a separate test for when to use it | A monitor is not a television, and nothing in the menu mentions it |
| The test spares what computers usually send: RGB, 1080p, 4K | The same 720p is whole in RGB and trimmed in YCbCr. No user could guess that |
| It obeys the mark made for this purpose | It cannot be switched off for a source that lacks the mark |

So it is listed under [related behaviour](stock-faults.md#related-behaviour) and not among the faults.

## Not known

* How it looks on the monitor, and which real players and consoles are affected.
* Whether the chip reports a real interlaced signal the way the program expects.
* Whether DisplayPort in YCbCr is trimmed.
* Whether other monitors with this chip do the same: not looked at.
