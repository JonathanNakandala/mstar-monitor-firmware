# Showing several inputs at once

How the chip puts two or more video inputs on one screen, what the Dell UP2718Q does with that, what other monitors do, and what it
would take to get three or four pictures.

> **Four at once: very likely possible for the chip (inferred), never shown.** The firmware of four other monitors holds complete
> layouts for four windows. In the emulator, Dell's firmware was forced to set up four. This project never showed four pictures on
> any monitor, and an emulator cannot show that the hardware would display them.

The second window's registers: [register reference](register-reference/scaler.md).

*Code* means read in the firmware, *emulator* seen when it ran there, *inferred* a conclusion that could be wrong.

## How a window is made

A **window** is one video input shown in one rectangle of the screen.

```mermaid
flowchart TD
    I1["Input 1"] --> P1["Pipe 1"]
    I2["Input 2"] --> P2["Pipe 2"]
    I3["Inputs 3, 4"] --> P3["Pipes 3, 4"]
    P1 --> MEM[("Frame memory")]
    P2 --> MEM
    P3 --> MEM
    MEM --> OUT["Placed on the screen<br/>by four window records"]
    OUT --> MENU["Menu layer on top"]
    MENU --> PANEL["Panel"]
```

The picture shows four inputs with one pipe each and leaves out the receivers. It is a simplification: which input gets which pipe is decided while running.

| Part | What it does | What is there | How it is known |
|---|---|---|---|
| Receiver | Turns the cable signal into pixels | On the Dell: two for DisplayPort, two separate HDMI ports | Code |
| Pipe | Captures and scales one picture | Four are handed out | Code; all four used in the emulator |
| Frame memory | Holds pictures, so sources need not run in step | A pool of 600 MiB on the Dell | Code |
| Window record | Which input, which rectangle, which pipe | Four | Code |
| Layout | The rectangles for each arrangement | See [the comparison](#monitors-compared) | Code |

**One window usually needs one pipe.** A 4K DisplayPort source that sends 4:2:0 colour takes **two** (emulator). Such a source with three
others would need five, one more than there are (inferred).

## How much memory it takes

Only arithmetic, for 60 pictures a second and 4 bytes per pixel. Real figures depend on how the chip packs a picture, which is not known.

| Case | Moved per second |
|---|---|
| One 4K picture, one way | 2.0 GB |
| Four pictures of 1920 x 1080, written and read | 4.0 GB |
| Four 4K pictures stored at full size: writing only | 8.0 GB |
| The same with reading back | 10 to 16 GB, depending on whether a picture can be shrunk before it is read |

Room is not the problem: a stored 4K picture is 33 MB in this arithmetic. Speed may be. The memory's clock and width were not read, so
**there is no limit to compare these numbers with**. Whether the chip shrinks a picture before storing it is inferred, not read. If it does,
four small windows cost about as much as two full 4K streams.

## What the Dell offers

| Choice in the menu | Windows | Rectangles |
|---|---|---|
| Off | 1 | The whole screen |
| PIP Small | 2 | 1344 x 756 in one of four corners |
| PIP Large | 2 | 1920 x 1080 in one of four corners |
| PBP | 2 | Two halves of 1920 x 2160. The main input is on the right (code) |

* Two different inputs can be chosen freely, also both HDMI ports or both DisplayPort inputs (code).
* While it is on, Aspect Ratio, automatic input selection and Smart HDR are greyed, and the faster
  [sync methods](latency.md#how-the-output-follows-the-input) are not used. PBP turns HDR off (code).
* Each change **disconnects all four inputs for about 0.65 seconds** as far as the sources can tell, so a computer may rearrange its
  windows (code).

### What is unused in its firmware

The layout code knows eight arrangements. The menu and the control messages reach only the first three.

| Arrangement | Windows it sets up | Rectangles | Reachable |
|---|---|---|---|
| 0, 1, 2: off, PIP, PBP | 1, 2, 2 | Real | Yes |
| 3 | None | - | No |
| 4, 5 | 3 | Junk: unrelated bytes | No |
| 6 | 4 | Junk | No |
| 7 | 2 | Junk | No |

* **A stored 3 to 7 is put back to off at start** (3, 4, 6 and 7 tried in the emulator).
* **Nothing checks the rectangles.** With the junk ones the firmware ran through without complaint (emulator).
* The function that says how many windows there are answers **1** for arrangements 3 to 7. Its 29 callers would treat four windows as one.
* The texts "Window 1" to "Window 4" exist but are on no menu page.

### Forced in the emulator

| Forced | Result |
|---|---|
| Three windows, proper rectangles | Set up without an error; three pipes used |
| Four windows as quarters, RGB sources | Set up without an error; each window got a pipe of its own |
| Four windows, one with a 4K 4:2:0 DisplayPort source | Stopped at a register the emulator does not know, after asking for a fifth pipe |

This shows that the set-up code runs, no more. The emulator has no model of the scaler, of memory speed or of the panel, and the mini
DisplayPort input had no signal.

## Monitors compared

"Layout code" is what the program could place; "menu" is what a user is offered. None of the other monitors was seen running.

| Monitor | Screen | Most windows in the layout code | Rectangles for 3 and 4 | What the menu offers |
|---|---|---|---|---|
| Dell UP2718Q | 3840 x 2160 | 4 | Junk | 2 (code) |
| Dough Spectrum One (ES07D03 108) | 3840 x 2160 | 4 | Real: four quarters; one half with two quarters | Not known. Some [descriptions it gives a computer](../other-monitors.md#what-the-ktc-cooler-master-and-dough-descriptions-claim) look made for two (inferred) |
| HP U28 4K HDR | 3840 x 2160 | 4 | Real: the same | Its texts name only a two-way split |
| LG 28MQ780 | 2560 x 2880 | 4 | Real: four quarters; two layouts for three | Not known. It has a text and computer descriptions named for four windows |
| Samsung Odyssey G5 | 3440 x 1440 | 4 | Real for four quarters. For three they are computed; not checked | PIP and PBP (texts) |
| KTC M27P20P | 3840 x 2160 | 2 (inferred) | None | No row found: [see below](#the-ktcs-three-and-four-window-texts) |
| Cooler Master GP27U | 3840 x 2160 | 2 (inferred) | None | No text for it found |
| Dell UP3218K | 7680 x 4320 | Not looked at | Not looked at | PIP and PBP (texts) |
| LG 27GP950, 27GL850, Dell S718QL | | Not looked at | Not looked at | Not looked at |

On the Dough a stored four-quarter layout would survive a start: its check allows arrangements 0 to 5, the Dell's 0 to 2 (code). Whether
anything ever stores one is not known. **No firmware was found whose menu is shown to offer three or four pictures.**

### The KTC's three and four window texts

The KTC's program contains the words "PBP 3Win" and "PBP 4Win", choices for the inputs of windows 2 to 4, and picture-in-picture sizes. That
looks like a feature, but the rest does not support it:

* The table that says which text belongs to which menu page does not name this one, and no code was found that reads it.
* It has 8 languages, while every table that the menu uses has 9.
* None of the main menu's six headings is for it, and the layout code has no arrangement for three or four.

So the texts are most likely left over from another product (inferred). One of these tables that is not on the list is read directly by
the program, so a hidden use is not excluded.

## Trying more than two on the Dell

Nobody has. In order of risk:

| Step | What it answers | Risk |
|---|---|---|
| 1. Use PBP from Dell's menu with each of the six pairs of inputs | Whether every pair can be received together | None beyond normal use |
| 2. PBP with a DisplayPort source sending 4:2:0, if one can be made to | Whether a window with two pipes works beside another | A wrong picture until power-off |
| 3. Write the change and run it in the [emulator](../tools/emulator.md) | Whether the program sets up what you meant | None |
| 4. Three windows on the monitor, 1920 x 1080 RGB sources | Whether the hardware shows a third picture | Needs [your own firmware](../dell-up2718q/custom-firmware.md) in flash, with all its [dangers](../safety.md) |
| 5. Four windows, then larger sources one at a time | Where the limit is | As above |

What the code of step 3 has to do:

1. Supply a proper rectangle for **every** window before choosing the arrangement: inside the screen and not overlapping.
2. Correct the window count, and look at what its 29 callers do with a 3 or 4.
3. Set the input of windows 3 and 4. The settings have places for them that nothing else uses.
4. Start only on a deliberate action and never by itself at power-on, so that switching off always brings back one window.
5. Return to one window in the same way as Dell's menu does.

What could go wrong:

* **Never choose arrangements 4 to 7 with the rectangles that are in the firmware.** They are random bytes, nothing stops them, and what the
  hardware does with them is not known.
* The picture may tear, flicker or stay black if the memory is too slow, or if the frame buffers of four windows overlap.
* The program may hang. The menu, sound selection and frame sync all assume at most two windows.
* No control message can supply rectangles or choose more than two windows (code), so this cannot be tried by messages alone.

## Not known

* Whether any monitor shows three or four pictures with this chip.
* The speed of the memory, and what the chip does when it is not enough.
* Whether three or four of the Dell's inputs can be received at the same moment.
* On which side of the screen the Dell's main input really appears in PBP: the right half is read from code.

See also: [Inputs, windows and USB](inputs.md), [Picture hardware](picture-hardware.md),
[Drawing a border or labels on top](../osd/drawing.md#ideas).
