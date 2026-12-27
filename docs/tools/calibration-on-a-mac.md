# Calibrating from a Mac

To calibrate a monitor you must show a colour whose value you know exactly. A Mac does not make that easy: it changes
colours on the way to the screen, and ArgyllCMS, the usual free tool, can only draw SDR patches. So this project draws its
own patches with two small Swift programs. Below: what was in the way, what was done and what is still not
proven. The rest of the tools are on [Calibration tools](calibration-tools.md).

How sure each point is: **code** (read in these programs), **measured** (with the meter), **recorded** (macOS says so),
**inferred** (the best explanation) or **unknown**. The tests used macOS 27.2 on Apple silicon, with the monitor on
DisplayPort at 3840 x 2160 and 60 Hz.

| Problem | Answer |
|---|---|
| 8-bit colours are too coarse for HDR | [A 10-bit drawing surface](#showing-10-bit-colours) |
| macOS converts colours | A surface labelled BT.2020 PQ, so that no conversion should be needed |
| macOS changes the light level | [Measure the factor and allow for it](#macos-changes-the-light-level) |
| Is an error from the patch program, or the monitor? | [Draw the same colours in three ways](#two-patch-programs) |
| The patch must be on the right screen | [Find the screen by its name](#the-right-screen-and-the-patch) |
| Sending data to the monitor | [The monitor's USB hub](#sending-data-to-the-monitor), not the Mac's video output |

## Showing 10-bit colours

### Why the ordinary way is not good enough

A colour is sent as three numbers. With 8 bits each number has 256 steps, with 10 bits 1,024. HDR uses the PQ curve,
which spreads those steps from 0 to 10,000 cd/m2. SDR covers only a few hundred. The same number of steps has to reach much
further, so each step is bigger.

Calculated from the PQ formula, full range. "Step" is the change in light to the next code:

| Light wanted, cd/m2 | 10-bit code | One 10-bit step | 8-bit code | One 8-bit step |
|---|---|---|---|---|
| 1 | 153 | 0.019 (1.9 %) | 38 | 0.078 (8.0 %) |
| 10 | 307 | 0.13 (1.2 %) | 76 | 0.50 (5.1 %) |
| 100 | 520 | 0.98 (1.0 %) | 130 | 4.0 (4.0 %) |
| 330 | 647 | 3.1 (0.9 %) | 161 | 12 (3.7 %) |
| 1,000 | 769 | 9.0 (0.9 %) | 192 | 37 (3.7 %) |

The meter repeats to about 0.3 % (measured). With 8 bits the source would be coarser than the meter, and three channels
rounded separately also give a wrong tint.

There is a second problem. An ordinary window on a Mac holds SDR colours. macOS treats them as such and converts them for
the display, so the number you draw is not the number that is sent.

### What was considered

| Way | Result |
|---|---|
| ArgyllCMS's own patch window | SDR only, and 8 bit as used here. **Not usable for HDR.** The SDR tool keeps it as a fallback |
| A custom 8-bit surface (`sdr` mode) | Kept for simple SDR readings. Not used for HDR |
| **A 10-bit PQ surface (`pq` mode)** | **Used for calibration** |
| A floating-point surface, where macOS makes the PQ code (`linear` mode) | Same readings. Kept as a cross-check |
| Apple's video path (`patch_video.swift`) | Half the light for the same request. Kept as a cross-check |

### What the program does

`patch.swift` draws with Metal, the Mac's graphics interface. From the wanted light to the pixel (code):

1. **Python makes the code.** It turns cd/m2 into a PQ signal and rounds it to a whole 10-bit code. 100 cd/m2 is 520 of
   1,023. This way the rounding happens where it can be seen, and the target is worked out from the rounded value.
2. **The number goes to the Swift program** as a fraction, 520/1023 = 0.5083.
3. **A tiny shader fills the patch** with that fraction. It returns the number as it is: no curve, no blending and no
   dithering.
4. **The surface has 10 bits a channel.** Its pixel format is `bgr10a2Unorm`: 10 bits each for blue, green and red, and 2
   unused. The graphics chip stores 0.5083 as 520 again. It is full range: 0 is black and 1,023 is the top.
5. **The surface is labelled.** Its colour space is `itur_2100_PQ`: "these numbers are BT.2020 colours in PQ".
6. **It asks for extended range** (`wantsExtendedDynamicRangeContent`), so that macOS does not cut it at SDR white. It
   attaches no HDR metadata, because metadata would switch on Apple's tone mapping.

For SDR there is `sdr10`: the same 10-bit surface with no label. Apple documents that such a surface is not colour-matched.
The program also makes the Mac's video table a straight line while it runs, and macOS puts the old one back when it ends.
The SDR tool checks the table at each patch and stops if it is not straight.

### After the drawing surface

From here on, macOS and the monitor are in charge.

| Stage | Is it 10 bit? | How it is known |
|---|---|---|
| The drawing surface | Yes, exact code | Code |
| macOS puts the windows together | Unknown. It rescales the level, so **the code that leaves is not the code that was drawn** | Inferred |
| Screen mode | 3840 x 2160, 60 Hz, HDR on | Recorded |
| Link | 10 bits, RGB (so no reduced colour resolution), full range, PQ | Recorded by macOS. Its meaning was inferred from the numbers in a settings file, and nobody has looked at the cable |
| Dithering by macOS or the graphics chip | Unknown. Others report that Macs do it. It is neither controlled nor detected here | Not tested |
| Inside the monitor, and the panel | Unknown. Several tables work on the colour on the way | Not tested in HDR |

**Dithering** means switching quickly between two steps to imitate one in between. The meter averages over time, so it
cannot tell dithering from a real step. For patches of one colour that does no harm.

Before a session, check that macOS still uses RGB. Its settings file also held limited-range YCbCr entries for
other display set-ups. No tool here checks this. `measure.py --link-format` only writes down what you type.

### How it was checked

* **Two drawing methods agree.** `pq` and `linear` read the same within 0.3 % (measured). In one this program makes the PQ code, in the
  other macOS does. So the program's PQ code is right.
* **Fine steps reach the screen in SDR.** One test showed nine neighbouring 10-bit greys, at two brightness levels. An 8-bit
  path would show them as two or three groups. The light rose at every one of the 16 steps, by at least 15 times the noise
  (measured). But the steps were uneven, so neither the 10-bit nor the 8-bit prediction fitted well and **the test's
  verdict was "inconclusive"**. It rules out a plain 8-bit path, not dithering.
* **The meter agrees with the target.** After calibration the errors are [small](../dell-up2718q/calibration.md). This does
  not prove the codes: the calibration would also hide a steady error of the source.

### Still not proven

* **Nobody has seen the codes on the cable.** A program on the Mac can only read the picture before macOS's last step.
* That the step test holds in HDR. It was run in SDR only.
* Whether macOS or the graphics chip dithers.
* Which HDR metadata macOS sends to the monitor.
* Whether macOS also converts colours to the display's own profile in HDR.

An HDR10 capture device would answer most of these. So would a second source whose output is known.

## macOS changes the light level

**Problem.** Asked for 100 cd/m2 in PQ, the monitor behaved as if it had been sent about 200.

**Why.** macOS takes PQ 100 as ordinary white (documented by Apple). It then places ordinary white where the monitor's
brightness slider in System Settings says. So the slider moves every HDR level:

| Slider | Ordinary white, as macOS records it | Light sent for a request of 100 |
|---|---|---|
| 0.5 | 50 cd/m2 | 50 |
| 0.807 | 183 | 183 |
| **0.83** | **201** | **201** |
| 1.0 | 400 | 400 |

The first two columns are recorded. The last is inferred, but five readings at these positions fit it within about 2 %
(measured). They show that the light follows the slider in proportion. That the factor is exactly white / 100 rests on
Apple's description.

**What was done.** The slider stays at 0.83 and the tools use a factor of 2.01 (`--host-scale`). For a level of 100 the
program asks for about 50, and the target is worked out from what should arrive.

**Tools.** `mac_display.swift` reads and sets the slider and the HDR switch from the command line. macOS has no public way to
do this for an external screen, so it uses private system functions (`DisplayServices` and `SkyLight`), which a later macOS
may drop. It waits 6 seconds after switching HDR. The slider exists only while HDR is on.

**The check.** The loop reads the slider and the HDR switch before it starts. It stops if HDR is off or if the slider is more
than 0.003 from the position that belongs to the factor (about 1 % of light). It does not move the slider, and it does not look
again during a run: leave it alone. To set it: `python calibration/patches/mac_display.py brightness 0.83`. The factor is for this monitor: macOS works it out for each display.

**Headroom** is how far above ordinary white macOS says it can go: 5.04 times at this setting, or a request of about 504.
Apple says that higher values may be cut off. In the readings the light kept rising beyond that. The loop asks for far
less.

## Two patch programs

**Problem.** Red, green and blue together gave about 1.6 times the light of white. Was it the patch program, macOS or the
monitor?

**What was done.** `patch_video.swift` draws the same patches by a different route. It makes a video frame, like a player
showing an HDR10 film, and gives it to Apple's video layer (`AVSampleBufferDisplayLayer`). The frame is 10-bit YCbCr with
full colour resolution, in limited range (black is 64, white 940), and carries BT.2020 and PQ labels. `compare_sources.py` then
read 12 patches in all three ways.

| Measured | `pq` | `linear` | Video |
|---|---|---|---|
| White, request 100 | 106.8 cd/m2 | 106.6 | 70.6 |
| White, request 200 | 138.0 | 138.0 | 106.8 |
| (Red + green + blue) / white, request 100 | 1.52 | 1.53 | 1.31 |
| The same, request 200 | 1.62 | 1.62 | 1.52 |

* The video route at 200 reads what Metal reads at 100. The likely reason is that it sends the requested level without the
  factor of two (inferred).
* At the same level sent, the colour error is the same (1.52 and 1.52). So **the patch drawing does not cause it.** A
  last step in macOS that all three share is not ruled out by this test.

**So:** the still patch program is the one to calibrate with. The video one is only for this comparison. Its conversion to
YCbCr can move a channel by about one 10-bit code, and it can only show PQ.

## The right screen and the patch

* **Which screen.** The program looks for a screen whose name contains `UP2718Q`, and stops with an error if there is none.
  It never falls back to the Mac's own screen. For another monitor pass its name as the second argument
  (`patch pq "NAME"`), or `--screen NAME` to `measure.py`. `mac_display.swift` looks for exactly one Dell screen by
  its maker number.
* **Window.** It has no border, fills the whole screen, sits above the menu bar and the Dock, and shows on every desktop.
  Everything outside the patch is black.
* **Patch size** is a share of the screen *area*. A 10 % patch is 1214 x 683 pixels, in the middle. It is worked out in real
  pixels, also on a scaled (Retina) display. There is no correction for overscan: switch it off in the monitor.
* **The mouse pointer is not hidden**, so move it away from the patch.
* **Staying on.** The tools run macOS's `caffeinate -d` meanwhile, so that the display does not sleep. The patch itself goes
  black 20 seconds after the last command, which spares the screen if a tool hangs.

The Python side talks to the window in plain text: `show R G B PERCENT`, `black`, `info`, `quit`. Each command is answered
with the headroom, the patch size and the state of the video table.

`lag_clock.swift`, a separate program for timing a screen's delay, also finds the screens this way. It draws ordinary
8-bit SDR and has no part in calibration.

## True Tone, Night Shift and profiles

These change the picture after the patch program has drawn it. The video table that the program can read does not show them, so
they have to be off. `mac_state.py --execute` asks macOS about True Tone, Night Shift, automatic brightness and the display
modes, saves the answers and lists what is not as it should be. It changes nothing. What macOS does not tell it, such as
the colour profile and the link format, you type in with `--note`. The loop does not run this check for you: it looks only at the HDR switch and the slider.

The profile stayed on the monitor's default one. Whether another profile changes HDR patches was not tested.

## Sending data to the monitor

**The calibration tools do not use the Mac's video output for messages.** The monitor's USB hub contains a bridge that
passes messages to its [DDC/CI](../glossary.md) address, `0x37`. That needs the monitor's USB cable, and no private macOS
interface. The Python package `hid` opens the bridge, with the `hidapi` library from Homebrew.

| Detail | Value | Why |
|---|---|---|
| Speed of the bridge's bus | 100 kHz | At 400 kHz about half of the 32-byte replies had a byte repeated. At 100 kHz 400 test replies were clean (measured) |
| Wait before reading a reply | 0.05 s | The DDC/CI standard gives the monitor about that long |
| One message | about 0.19 s with its reply (estimated) | 24 bytes of data in each |
| Checks | Checksum on every message and reply; a CRC over the whole block | |
| Tries | 3 | A repeated piece of data does no harm |
| Lock | One program at a time | Two would mix up their messages |

The other route is DDC/CI over the video cable. Apple has no public interface for it on Apple silicon. Tools such as
`m1ddc` use private functions named `IOAVService...`. This project has a small Python helper for them (`ioav.py`), made to
study firmware access over the video cable. The calibration tools do not use it, and it was not tried with them.

## The colorimeter

* **ArgyllCMS's `spotread`** reads it. It expects a person at a keyboard, so `measure.py` starts it in a pretend terminal,
  presses the space bar for each reading and picks the numbers out of the text.
* **The correction file (`.ccss`)** is needed because a colorimeter's filters do not see light as the eye does. The
  error depends on the kind of backlight. The file used here was made with a better instrument on another monitor of the
  same model. It is not included. [How to get one, and which](measure-your-monitor.md#correct-the-colorimeter).
* **Time.** A bright patch takes 0.2 to 0.4 seconds and a very dark one up to 6.5 (measured). The 3 seconds before each
  reading are for the monitor's backlight, which takes a moment to settle.

## Building the Swift programs

Apple's command line tools are enough (`xcode-select --install`), without the full Xcode. `measure.py` builds the patch
program at first use and again whenever its source changes. By hand:

```sh
cd calibration/patches
swiftc -O patch.swift -o build/patch
swiftc -O patch_video.swift -o build/patch_video
swiftc -O mac_display.swift -o build/mac_display
```

All of them compile with Swift 6.4. `patch.swift` and `patch_video.swift` give warnings about running code in parallel,
which a future Swift language mode will treat as errors.

The code asks for no special macOS permission, such as screen recording or keyboard access. It draws its own window and
never reads the screen.

## On Linux or Windows

| Part | Works elsewhere? | What to replace |
|---|---|---|
| The loop, the model, the data format | Yes, plain Python | Nothing |
| The simulated monitor | Should; tried on macOS only | It needs a C compiler named `cc` |
| Messages over USB | Should; `hidapi` exists for both | Nothing known. On Linux, permission to open the USB device |
| `spotread` | ArgyllCMS exists for both | The pretend terminal (`pty`) does not exist on Windows |
| `caffeinate -d` | No | Another way to keep the screen on |
| `patch.swift` | **No** | A program that shows 10-bit BT.2020 PQ and takes the same text commands |
| `mac_display.swift`, `mac_state.py` | No | That system's own HDR and colour settings |

The patch program is the real work. The new one must send the codes unchanged, or change them in a way you know. **Then find
`--host-scale` again.** It is 1 if the source sends exactly what is asked for. A calibration made with one source has not
been shown to hold for another.
