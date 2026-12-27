# Picture hardware

The blocks a frame passes through inside the chip, and the machinery around them. The **order of the picture stages** and
what is switched on in SDR and HDR are on [Picture pipelines](../dell-up2718q/picture-pipelines.md). What each block can do
is on [Colour and HDR blocks](colour.md). Here the chip is looked at as a machine.

Most of this comes from reading Dell's firmware and running it in the emulator. The emulator has no video engines, so it
shows what the firmware **asks** the hardware to do, not what the hardware does.

The registers of these blocks: [video scaler](register-reference/scaler.md), [panel output and sound](register-reference/output.md).

## From cable to panel

```mermaid
flowchart TD
    IN["Receivers"] --> CAP["Capture and<br/>measurement"]
    CAP --> SC["Scaler"]
    MEM[("Frame memory<br/>in DRAM")] <--> SC
    SC --> COL["Colour and<br/>HDR blocks"]
    COL --> MIX["Menu layer<br/>mixed in"]
    MIX --> TIM["Output timing,<br/>panel link"]
    TIM --> PANEL["LCD panel"]
    COL -.-> LD["Zone statistics"]
    LD -.-> LED["LED drivers"]
```

The arrangement is a simplification (inferred). The receivers, sizes and rates are on [Inputs](inputs.md).
How software and hardware share this work: [What runs when](../architecture/what-runs-when.md).

| Block | What it does | How it is known |
|---|---|---|
| Receivers | Turn the cable signal into pixels. Four HDMI receiver sets exist in the registers; the Dell has two HDMI connectors | Code |
| Capture | Measures the incoming picture's size and timing | Code, inferred |
| Scaler | Resizes, sharpens and places up to two windows | Code |
| Second window | A nearly complete second set of the scaler's registers | Code |
| Colour blocks | Matrices, curves, 3D table, six-colour adjustment | Code, some seen |
| Menu layer | A separate picture drawn by software and blended over the video | Code |
| Sound | Takes audio from the input and has an output level control and mute: see [Sound](#sound) | Code, emulator |

## The frame memory

The chip keeps whole frames in DRAM, so it can output them at its own pace.

| Buffer | What it is for | How it is known |
|---|---|---|
| A pool of 600 MiB | Frames of the main and second window | Code |
| Overdrive buffer | The previous frame, so each pixel can be [pushed harder](latency.md#response-time) | Code |
| Backlight buffers | Picture statistics for the [zones](backlight.md) | Emulator |
| Menu buffers | Where the menu is drawn before it is shown | Emulator |

How much memory **bandwidth** (bytes moved per second) the video path needs, and how much the memory can give, has not
been worked out. The memory clock was not read either.

## Panel timing and link

| Property | Value | How it is known |
|---|---|---|
| Kind of link | A DisplayPort-style transmitter, as in eDP | Code |
| Lanes and speed | Four lanes at the "HBR2" rate, 5.4 Gbit/s each | Code |
| Frame sent | 4,000 by 2,222 pixel times, for a 3,840 by 2,160 picture | Code |
| Pixel clock | 533.28 MHz, which gives 60 Hz | Code, emulator |
| Spread spectrum | The clock is deliberately varied a little to reduce interference | Code |
| Link drive strength | Taken from fixed tables | Code |

The panel is set up over the link's slow side channel, and the firmware trains the link at start. It can lock the output to
the input only for sources near 60 Hz; other rates are converted (see [Latency and refresh](latency.md)). At 10 bits per
colour the link has about 8 % to spare (computed), which is one reason the Dell stays at 60 Hz.

No LVDS or V-by-One panel link was seen in the Dell. Other monitors of the family may use other link types; that was not
worked out. The KTC and Cooler Master firmware sends the picture as two halves (code).

## Menu hardware

The menu uses a **2D engine** that fills rectangles, copies pictures and draws text, and a **graphics layer** that shows
the result over the video. Some other monitors use simpler hardware that shows a grid of character cells. See
[On-screen menus](../osd/index.md).

## Sound

The Dell has a line-out connector (seen) and no volume control in its menu.

* **Level.** The firmware sets the main output level to 0 dB, which means not turned down, and never to anything else
  (code; the register ends there in the emulator). The control can go down in steps of 1/8 dB to about -113 dB. Its table has
  no level above 0 dB.
* **Mute.** The firmware mutes when the source changes, when there is no signal and when HDMI starts with compressed sound (a
  switch to compressed sound while playing changed nothing in the emulator). It
  also switches one pin with the mute, probably for a part outside the chip (inferred).
* **Order.** For silence it mutes first and switches the pin a moment later. For sound it sets the level, lifts the mute,
  and switches the pin last (emulator).
* **What sets it back.** Four places in the firmware set 0 dB again, mostly at each start of the sound. All go through one small
  routine. With a test change there, a lower level held in every case tried (emulator, never on a monitor). The change is
  [`examples/volume/`](../examples/index.md), marked emulator only.
* **Not known.** Whether the connector is fed by a converter in the chip or by a separate part.

The volume message a computer can send (code `62`) always answers 50 of 100, and setting it does nothing (emulator).
What a volume row would need is under [Open questions](../open-questions/picture.md#a-volume-control).

## Blocks of this chip family

Whether the chip **has** something and whether the Dell **uses** it are separate questions. "No sign" means that the
Dell's firmware shows none, not that the chip lacks it.

| Feature | In this chip? | Used by the Dell? | How it is known |
|---|---|---|---|
| Overdrive | Yes. One table of 33 x 32 levels, 8 bit, plus a strength setting | Yes, two strengths | Code, emulator |
| Uniformity correction | Yes. Red, green and blue separately, room for five brightness levels | Yes, with the same correction at all five levels | Code |
| 3D colour table | Yes, 17 x 17 x 17 points. Its true precision is not known | Yes | Seen |
| Gamma tables | Yes, 256 points of 14 bits; the final table has 1,024 points | Yes | Code |
| De-interlacing, film (3:2, 2:2) detection | Very likely: the firmware has settings for several kinds | Settings exist for interlaced sources. A 1080p24 film gets the plain progressive one | Code, emulator |
| Noise and block reduction | Likely: control code is there | Its switches are off at 4K 60 Hz and 1080p 24 Hz | Code, emulator |
| Motion-adaptive picture step | Likely: see [below](#three-steps-that-follow-motion) | Its switches are on | Code, emulator |
| Gradient fills in the menu | Very likely, in the 2D engine: the firmware has [complete code for it](../osd/drawing.md#gradients) | Not seen, plain fills only | Code, emulator |
| See-through menu | Yes | Yes (Transparency) | Code |
| Character-cell menu | Yes, up to 8 colours per character | No. KTC and Cooler Master use it | Code |
| Test pattern generator | Yes: full screen or window, 8 colours | Little; the Custom menu uses it | Emulator |
| xvYCC colour | Likely: the firmware has matrices for it | Advertised on HDMI | Code |
| Output level and mute for sound | Yes | Fixed at full level | Code, emulator |
| DisplayPort daisy chain (MST) | No sign | No sign | Code |
| HDMI CEC (the player switches the monitor) | No sign: see [below](#no-sign-of-cec) | No sign | Code |
| VGA, dual-link DVI | Cannot tell | No connector | |
| "Super resolution" | Cannot tell: only an unused menu text | No sign | Code |
| Copy protection | Not looked at | | |

### Three steps that follow motion

Once per frame the firmware reads hardware counters of how much the picture changes, and adjusts a few settings (code, run in
the emulator with made-up counts):

| Step | Reads | Does |
|---|---|---|
| 1 | How much changed | Picks one of four strengths. A still picture gets the lowest, and after motion it goes back there |
| 2 | The same count | Switches between two settings, after about 150 frames of strong change |
| 3 | Two other counters | Picks one of seven values. Also changes two values for some frames after a new window size |

* **What it means for the picture.** Probably how strongly the previous frame is used for the current one (inferred). Whether
  anything is visible with a normal computer picture is not known.
* **Calibration.** The steps write no colour, sharpness or level setting. With a still test patch they settle on
  the same values each time (emulator), so they should not disturb a measurement (inferred).
* **Modes.** They are on for 4K 60 Hz, 1080p 24 Hz and HDR10. The project's Low latency option and HDR modes do not touch them (code).

### No sign of CEC

CEC is one slow wire in the HDMI cable, over which a player can wake a screen. The part of the
[standby program](../standby/inside.md) that could be read was searched:

* No register or pin use in it looks like CEC.
* Its two timers tick at about 1 ms and only count. CEC bits have to be read more finely than that (inferred).
* HDMI wakes the monitor when a picture signal arrives (emulator), not by a message on that wire.

Not covered: closed parts of that program, one interrupt routine, and register accesses whose address could not be worked out. Whether the
wire is connected on the board is not known either.

## Backlight link

The backlight is a separate circuit. The chip computes a level for each zone and sends them over a serial link
([SPI](../glossary.md)) to **24 LED driver chips with 16 outputs each** (emulator). A dedicated engine copies the message
from DRAM to the link. One message is 794 bytes. At the clock that is inferred, about 9 MHz, it takes under 1 ms, once per
frame. Which LED driver part is used is not known. See [Backlight and dimming](backlight.md).
