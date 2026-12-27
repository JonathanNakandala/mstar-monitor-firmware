# Latency and refresh

**This project has not measured the delay of the monitor.** A [public
review](https://tftcentral.co.uk/reviews/dell_up2718q.htm) of the model reports about 25 ms in total, of which about 5
ms is the pixels changing and about 20 ms is processing.

## Where a picture delay comes from

![One 60 Hz frame on its way down the screen, time to the right and the screen from top to bottom. Each line arrives over the cable, waits about 20 ms of processing in the chip, is sent to the panel, and its pixels then change gradually, half way after about 5 more ms: 25 ms in all, the same at the top and at the bottom. Because the last line arrives 16 ms after the first, it also changes 16 ms later. A small screen beside the plot shows that at 32 ms the top has the new picture, the middle is changing and the bottom still has the old one.](images/latency-down-screen.svg)

How to read it:

* **Across, at one height:** what happens to one line. The distance from the blue line to the dashed line is that line's
  delay.
* **Down, at one moment:** what is on the screen. The dotted line is the moment drawn on the right.
* **The slant** is the time a frame takes to arrive and be drawn. It makes the bottom change later than the top, but adds
  nothing to any one line's delay.

For a measurement, this means that the height on the screen must be noted. Timed from the start of the frame, the half-way
point comes at about 25 ms at the top, 33 ms in the middle and 41 ms at the bottom (calculated from the figures above).
Compare two settings or two screens at the same height, as the [phone test](low-latency.md#testing-it) does. A light sensor
or camera that reacts before or after the half-way point gives another figure, since the pixels change over several
milliseconds. With Response Time at Normal the review's average is 13 ms instead of 10 ms, so the shaded strip is wider.

## How the output follows the input

The panel is driven at 60 Hz. Stock holds a whole frame in memory, which is probably most of the delay: about 17 ms
(inferred). Scaling, colour and sharpening work on the picture as it streams through and probably add under 1 ms (inferred).

The chip has several ways of tying its output to the input. Dell's firmware picks one when a signal arrives:

| Source | What the chip does |
|---|---|
| 59.7 to 60.4 Hz at 1080p or 2160p, one window | Locks to the source: the usual case |
| Another rate from 58 to 62 Hz | Locks to the source's rate |
| Any other rate, for example 24, 30, 50 or 75 Hz | Runs at 60 Hz by itself, so frames are repeated or dropped (at 75 Hz, one in five is lost) |
| A source that says it uses FreeSync | [Follows the source](#freesync) |

![A model of a 50 Hz and a 75 Hz source on a panel running at 60 Hz by itself. At 50 Hz a frame is now and then shown twice; at 75 Hz one frame in five is never shown. The time from a frame's arrival to its drawing changes from frame to frame.](images/latency-other-rate.svg)

The Game preset changes colour only; no delay reduction was found in it.

## Low latency

The firmware has ten such sync modes, one of which Dell never uses. The [Custom menu](modes.md#custom-menu) can select it. It might
save one frame or nothing; it has not been measured. **[Low latency mode](low-latency.md)** has the table of all ten modes, the
conditions, and a test you can do with a phone.

## Response time

The chip does **overdrive** itself: it keeps the previous frame and pushes each pixel harder according to how much it
has to change. There is one table ([what is in it](overdrive.md)), and Response Time changes a single strength number applied to it: 3 for Normal and 20
for Fast (code). The full scale is probably about 64, so Fast would apply about a third of the table and Normal about a
twentieth (inferred, not measured). After some signal changes stock switches overdrive off when Response Time is Normal.
The review above measured pixel changes of about 13 ms with Normal and 10 ms with Fast. A different table or strength
has not been tried.

## Refresh rate

**Dell's firmware always drives the panel at 60 Hz**, and the panel is sold as 60 Hz. The link from the chip to the panel
leaves little room (computed): about 64 Hz at most with 10 bits per colour, or about 80 Hz with 8 bits. Nobody has tried
whether the panel accepts either. 120 Hz can never fit, whatever the firmware does. Other products on the same chip family
run [faster panels](index.md#in-other-monitors).

## FreeSync

Ranges that other monitors offer are on [Other monitors](../other-monitors.md#freesync-ranges). The firmware can let the
panel follow the source's frame rate (FreeSync, or Adaptive-Sync on DisplayPort). It does so if the source says it is
using it, but the monitor never advertises support, so a computer normally does not. It has **not been tried**, and
whether the panel accepts it is unknown.

> [!WARNING]
> **Do not force it casually.** On this path the firmware applies no lowest refresh rate. A computer told to use FreeSync
> and then set to a fixed 24 or 30 Hz would drive the panel far outside anything it is known to accept. No damage is known,
> and none is ruled out; the Custom menu's FreeSync fix is a limit that has only run in the emulator.
