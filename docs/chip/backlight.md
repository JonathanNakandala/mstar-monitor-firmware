# Backlight and dimming

The chip measures the picture in a grid, decides a level for each backlight zone and sends the levels to separate LED
driver chips. The Dell has 384 zones (24 by 16). What each HDR mode measures is on the
[pipeline page](../dell-up2718q/picture-pipelines.md#hdr-smart-hdr-normal-and-vivid).

Register by register: [registers of the backlight](register-reference/backlight.md).

## Steady or zoned

| | Zones follow the picture | All zones equal |
|---|---|---|
| Used by stock | HDR, and SDR in Movie or Game with Smart HDR on | Other SDR |
| Black | Zones can go fully off (seen) | About 0.37 cd/m2 (seen) |
| Same white at different patch sizes | Differs (seen) | The same in SDR (seen) |

**Zones are slow to light on the Dell.** A white patch appearing on black reaches about half its brightness in the first
0.3 seconds and 93 % after about a second in HDR Normal (seen); Vivid is nearly there at once (seen). The chip's smoothing
setting for this is a number, and the faster value that the Cooler Master and KTC monitors use exists in the same code. The
Custom menu's Response row changes it; in Reference zoned the Fast setting looked clearly better (by eye, not
measured). Faster means more risk of flicker (from the
[backlight simulator](../tools/backlight-simulator.md), not seen).

The chip also spreads light between neighbouring zones and can aim each zone anywhere between the average and the
brightest point of its area.

The steps from measurement to LED, one by one: [One frame of local dimming](../architecture/what-runs-when.md#example-one-frame-of-local-dimming).

## The Dell's zones and their driver chips

Each of the 24 columns has its own driver chip, whose 16 outputs light the 16 zones of that column. In odd columns the upper eight
zones are on outputs 9 to 16, in even columns on outputs 1 to 8. Going down the screen, the numbers rise in odd columns
(9 to 16, then 1 to 8) and fall in even ones (8 to 1, then 16 to 9) (code). [One message](picture-hardware.md#backlight-link)
carries the levels of all chips, those of chip 1 first (emulator). None of this was checked on the board.

![Top: a grid of 24 by 16 zones with a driver chip number from 1 to 24 above each column. Upper and lower halves of the columns alternate between outputs 9 to 16 and outputs 1 to 8. Bottom: one fully lit zone, 100, with its neighbours. The next zones up, down, left and right get 19 percent, the second ones 13, the diagonal ones 2 to 4, and those further away 0](images/backlight-zones.svg)

**The lower part is the firmware's own spreading**, before any light spreads in the panel. A bright zone lifts the two zones on each side, and
diagonal ones a little, so that its edge is not a hard step. It is the same in HDR Normal and Vivid. What such a spot looks like in motion:
[backlight simulator](../tools/backlight-simulator.md#a-small-bright-object-on-black).

## Limits and heat

The firmware caps each zone's drive level and also the total across all zones, so very bright full screens are scaled
down. It also watches for long heavy use: after about 30 minutes with some zone near full drive, it stops dimming and sets
a fixed brightness of 75, and recovers later (read in code; the timing is inferred).

> [!WARNING]
> **These limits are the only protection found.** Neither processor reads any temperature, and nothing is known about what
> the LEDs or their power supply can take. This project does not raise any limit, and you should not.

The fan is switched by the firmware: it starts in factory mode, and also on its own on a hot, sunny day (both seen). The
code runs it faster during HDR. What tells it to start is not known.

## Whose code this is

Dell did not write the dimming algorithm. It is MStar's: its stages were read in Dell's firmware (code), and they match the
chip vendor's library for related chips (inferred from that comparison). Dell's part is the settings, one output curve,
and a layer around it: it switches dimming on only for HDR, adds the power limit and heat fallback, scales for
brightness and drives the LEDs.

**Fade speed is two numbers.** Changing them from stock's values made a zone reach 90 % of its target in 10 picture updates
instead of 72 when lighting, and in 31 instead of 52 when fading (emulator, HDR Normal). Because the program is stored
compressed, writing this to flash is not a two-byte write ([why](../how/reading.md#the-compressor)). Faster fades may
flicker.

## Finer statistics

The chip measures 24 by 16 blocks, one per zone. Two configuration numbers would make it measure 48 by 48, and the
firmware already averages finer blocks down to 384 zones (code). The zones themselves would not change. Whether the
chip's hardware accepts this is **not proven** (inferred that it might); in the backlight simulator it helps.

## Switched off by Dell

**Pixel compensation** brightens pixels whose zone is dimmed, so that dim detail beside black keeps its level. The tables
for it are in Dell's firmware and the chip has the switch, but stock never turns it on. The Custom menu can (emulator
only). Why Dell left it off is unknown; wrong tables would give halos or clipped highlights.

## Other monitors

The firmware of other MStar monitors sets up different numbers of zones with the same code:

| Monitor | Zones |
|---|---|
| Cooler Master GP27U, KTC M27P20P | 576 (32 by 18) |
| Dell UP2718Q | 384 (24 by 16) |
| LG 28MQ780, LG 27GL850 (a related chip, MST9U5) | 24 |
| Dough Spectrum One | 16 or 32, depending on the firmware version |
| LG 27GP950 | 64 (in its settings; dimming itself not seen) |
| Samsung Odyssey G5, HP U28 | 8 |

With the small numbers it is not known whether the product really dims by zones. The number of zones is fixed by the LEDs
and their drivers, so a firmware cannot give a monitor more of them.
