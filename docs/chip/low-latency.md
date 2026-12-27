# Low latency mode

The [Custom menu](modes.md#custom-menu) of the Dell UP2718Q has a **Low latency** row. It selects a way of tying the
picture on the panel to the incoming signal that is in Dell's firmware but that Dell's firmware never uses.

> **Nobody has measured yet whether it helps.** The row is in the menu installed on the monitor, but it has only been run in
> the emulator. It could save about one frame (17 ms), or nothing. [The test below](#testing-it) answers that.

## Where the delay comes from

A [public review](https://tftcentral.co.uk/reviews/dell_up2718q.htm) of this model measured about 25 ms in total.

| Part | About | Based on | Can it be shortened? |
|---|---|---|---|
| The chip shows the previous, completely stored frame | 17 ms | Inferred | Perhaps, with another sync mode |
| Line buffers, panel electronics, measuring error | 3 to 4 ms | What is left over | No known way |
| Pixels changing | 5 ms | Review | A little: Response Time set to Fast saves about 1.5 ms (from the review's figures) |
| Colour, scaling, sharpness, HDR curves | Under 1 ms | Inferred | Nothing to gain |

The 5 ms is half of the review's average pixel time, 9.9 ms with Response Time at Fast; with Normal it is 13 ms. That the total was read
with Fast is inferred from this.

The panel also draws from top to bottom, so the bottom line always appears up to 16 ms after the top one. The **Game** preset
changes colour only; no shorter path was found behind it. Local dimming does not delay the picture, though the backlight
itself can take longer to reach its level.

![Timelines of one 60 Hz frame, time to the right and picture lines from top to bottom. As sold, each line arrives over the cable, waits in memory and is drawn about one frame later, then its pixels change: about 25 ms. The bottom line arrives and is drawn 16 ms after the top one, so its delay is the same. With Low latency it is either about 8 ms, if the chip stops waiting, or still about 25 ms; which one is unknown.](images/latency-timeline.svg)

A line is drawn about one frame after it arrived because the chip is showing the frame before. The bottom line appears
late, but it was also sent late: the delay is much the same at every height. The 8 ms case is the 25 ms less one frame,
and rests on two inferences: that a stored frame is what takes 17 ms, and that the chip would stop waiting for it.

## The ten sync modes

One routine in the firmware sets up the output timing, and it knows ten modes. Which mode does what, and when it is chosen,
is read from the code. **The delays are inferred, not measured.**

| Mode | When it is used | How the panel follows the signal | Expected delay |
|---|---|---|---|
| **0** | Any rate outside 58 to 62 Hz (24, 30, 50, 75 Hz), and no signal | Not at all: runs at 60 Hz by itself, so frames are repeated or dropped | Drifts over a range of about one frame |
| 1 | Never: nothing asks for it | Runs by itself, with another line length | - |
| 2 | Never | Locked, at the first line | About as mode 5 |
| 3 | Never | Locked, at lines worked out from the input's size | Not worked out |
| 4 | Never | Locked, at the first line | About as mode 5 |
| **5** | **The usual case:** 59.7 to 60.4 Hz, 1080p or 2160p, one window | Locked, at a line worked out from the input's timing | About one frame, steady |
| **6** | Other signals from 58 to 62 Hz, such as 1440p | Locked in frequency, at the first line | About as mode 5 |
| 7 | Never | As mode 6, with a ratio between input and output | About as mode 5 |
| **8** | A source that says it uses [FreeSync](latency.md#freesync), with one window | The panel's frame stretches to follow the source | Possibly very short |
| **9** | Never in Dell's firmware. **Low latency selects it** | The panel's clock is set so that its frame lasts exactly as long as the source's | Under 1 ms if the frame is no longer waited for. As built here, unknown |

### Why mode 9 may save nothing

In driver code for related MStar chips, mode 9 goes with a path that does not store the picture first (inferred for this chip). The
menu row changes **only the sync mode**
and leaves the frame memory, scaling and picture settings as they are, because switching the memory path off is a much larger
change: it would work for unscaled 4K only, break two-window layouts, and mean checking the colours again. If the chip goes on
reading a completely stored frame, the delay stays.

## What the menu row does

| Shown | Meaning |
|---|---|
| Off | Dell's behaviour. Every start begins here; the setting is never saved |
| On | Mode 9 is in use |
| On (waiting) | The signal does not qualify, so the monitor behaves as stock |

Mode 9 ignores the firmware's own 58 to 62 Hz check, so on its own it would drive the panel at whatever rate arrives. The menu
code therefore uses it only when all of this holds, and looks again all the time:

* Dell's firmware would have chosen mode 5: 60 Hz, 1080p or 2160p, one window, no FreeSync;
* the picture is progressive, not interlaced;
* the signal's frame is no longer than Dell's own: 2,200 to 2,224 lines, scaled to a 2160-line picture.

The last rule keeps the panel within the timing Dell drives it with. The DisplayPort timing the monitor asks for fits. The usual
HDMI video timing, as sent by game consoles, has 2,250 lines and **does not qualify**.

If the signal stops qualifying, the menu code goes back to the mode Dell's firmware would use.

**Possible costs:** tearing, an unsteady picture, or backlight zones that trail the picture by one more frame. None has been
checked. If the picture goes wrong, unplug the monitor from the mains: it starts with Low latency off.

## Testing it

`latency/` holds a test for a Mac and a phone with slow motion. A program shows a running frame number, as black and white
squares, on the Mac's own screen and on the monitor. The phone films both, and a second program works out how much later the
monitor shows each frame.

The result is **the monitor minus the Mac's screen**, not the monitor's whole delay. The Mac's part is the same in every film, so
the difference between Off and On is the answer.

You need macOS 14 or newer with the Swift compiler (`xcode-select --install`), Python with NumPy, `ffmpeg`, a Mac with a built-in screen, and
a phone that films a real 240 pictures a second. Samsung phones: Slow motion, FHD 240. Not Super Slow-mo or Instant slow-mo,
which invent pictures.

### Filming

1. Put the Mac beside the monitor, lid open. Extend the desktop (do not mirror it), and set both screens to 60 Hz. Keep HDR, preset
   and Response Time the same for the whole test.
2. Put the phone on a stand, sideways, with both patterns whole and sharp in the picture. Lock focus and exposure.
3. Start the clock with `latency/run.sh`. For another monitor, add part of its name as macOS shows it:
   `latency/run.sh --monitor "LG ULTRA"`.
4. Film 15 seconds with Low latency **Off**. Press Esc to stop the clock.
5. Set Low latency to **On**. It must say **On**, not **On (waiting)**. Start the clock again, press **L** so that its label says
   ON, and film 15 seconds without having moved the phone.
6. Set it to Off again and film a third time. This must agree with the first film; if not, something else changed.
7. Copy the original files to the Mac. Chat programs re-encode them.

Each start of the clock saves its own log in `out/latency/`.

### Reading the films

```sh
poetry run python latency/lag_read.py still CLIP.mp4 still.png
poetry run python latency/lag_read.py read CLIP.mp4 LOG.csv --mac x,y x,y x,y x,y --dell x,y x,y x,y x,y
```

The first command saves one picture. Find the corners of the grey frame around the squares in it, for both screens: top left, top
right, bottom right, bottom left. Give them to the second command, with the log of the same recording. `--dell` is the tested
monitor, whatever its make.

| On minus Off | Meaning |
|---|---|
| About -17 ms | It works: one frame saved |
| Within 2 ms of zero | No gain |
| Anything else | Repeat all three films before believing it |

Also look for **tearing**: a break across the squares that moves.

### How it works

* From one frame to the next **exactly one square changes** (a Gray code), so a picture filmed in the middle of a change is still
  read correctly.
* The log holds the time at which macOS says each frame was shown on each screen. The Mac's own squares then serve as the clock for
  the film, so the phone's exact speed does not matter.
* The time of a change is worked out between two film pictures, which gives finer steps than the 4 ms between them.
* Both patterns cover the same part of their screens, so the top-to-bottom drawing affects both alike.

**State of the test:** on made-up films with a known delay the reader is right to within 0.6 ms. No real film has been read
yet. The pixels' own response is part of the result, so compare films with each other and not with figures from reviews.

### Other comparisons

The clock does not depend on the custom menu, so it can compare anything on any monitor: Response Time Normal and Fast, HDR on
and off, two presets, or 4K (mode 5) and 1440p (mode 6) at 60 Hz.
