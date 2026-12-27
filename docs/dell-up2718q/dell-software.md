# Dell's own software

What Dell's programs for this monitor contain, from reading their files. **None of them was run**, so what follows is
*code* unless it says otherwise.

| Program | Supports the UP2718Q | Worth knowing |
|---|---|---|
| Windows driver (2017) | Yes, with a mistake | A profile and a name, no code. [Below](#the-windows-driver) |
| Display Manager 1.56 (Windows) | Yes | Presets, brightness, inputs over the video cable |
| Display Manager 2.1 (Windows) | **No** | A library inside it does know the monitor, the program itself refuses it |
| UltraSharp Calibration Solution 1.6.2 and 1.6.7 | Yes | Loads SDR calibrations into CAL1 and CAL2. [Below](#the-calibration-program) |
| Firmware updater | Yes | [Below](#the-firmware-updater) |

None of them can choose between Smart HDR Normal and Vivid.

## The developer kit

Dell also published a software kit for programmers (Monitor SDK 2.0.0) that names the UP2718Q. Dell's documents and the
firmware agree on the outline (code and Dell's documents):

* It talks to the monitor through its **USB hub**, not over the video cable, and with its own message set rather than the
  standard [DDC/CI](../glossary.md) codes.
* A program must first ask for a session, and the firmware has an on-screen question, "Allow application to access
  monitor?". A menu setting decides whether it is shown; which way round was not settled.
* A session ends after 300 seconds without a message.

The firmware implements some of the kit's commands and not others. Nothing was run, and no message bytes are given here.

## The Windows driver

It contains no driver code. It gives the monitor a name, lists limits and installs one colour profile.

* **Six of its 16 hardware names are misspelled** (`InsMonitor` instead of `Monitor`), so Windows should never match them
  (inferred, not tried). They are the DisplayPort names for Smart HDR off, for 30 Hz and for two windows. In those states
  Windows would show a generic monitor and not use the profile.
* **The colour profile describes slightly wrong colours.** Profiles of this kind must store the primary colours converted
  to a standard white (D50). Dell stored them unconverted. For sRGB pictures in a program that uses the profile, the
  calculated error is 1.1 to 1.7 (delta E 2000) for pure red, green and blue: visible side by side, but small.
* It gives the refresh range as 50 to 86 Hz, while the monitor itself says 29 to 86.

A profile made from a measurement of your own monitor is better. The driver is not needed for the monitor to work.

## The calibration program

It measures with a colorimeter and stores curves and a colour matrix **in the monitor**, where they act for every source.

* SDR only: no HDR or PQ was found in it.
* There is no Display P3 target. It does have "custom" primaries, which might serve; not tried.
* One of its library functions, called `getUniformity`, **changes** the uniformity setting: it sends the "write" form of the
  message with no value, and the monitor takes the checksum as the value. The program itself does not use it. It is the best
  example of why [a name is not proof](control.md#why-care-is-needed).

## The firmware updater

* It erases the whole firmware **starting with the boot code**, then writes it back. There is no second copy. For about
  four of its five to six minutes, a power cut leaves a monitor that does not start (times estimated).
* It reads everything back and makes up to three complete attempts.
* It does not check which version or model it is overwriting.
* After a failed update, Dell's instructions say to unplug the monitor and try again. That gives up the one good state:
  switched on, stopped and still answering. **Leaving the power on and running the update again** looks safer (inferred).
  Whether an update can start on a monitor that no longer boots is unknown: the
  [USB hub needs the firmware](../how/write-faults.md#the-dangers).
* On this project's test monitor it would remove the loader and the start-up check. The custom menu itself lies beyond the
  area it writes and would stay in the chip, unused.
