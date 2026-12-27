# Faults in the stock firmware

Faults in Dell's firmware M2T102, with the fix this project made for each. **None was provoked on
a real monitor**: they were read in the code or reproduced in the [emulator](../tools/emulator.md). The fixes have been
tested in the emulator; being installed is not the same as having been seen to work.

The "start-up check" runs at every start. Fixes "in the menu" are part of the [Custom menu](../chip/modes.md#custom-menu):
they are on by default, but act only once the menu has loaded, 30 seconds or more after power-on.

| Fault | What you would see | How it is known | Fix |
|---|---|---|---|
| One stored picture setting out of range | The monitor no longer starts | Emulator | Installed: start-up check puts the value back in range |
| "No signal" sometimes loses the request to sleep | The message stays on and the monitor never enters standby | Emulator: 37 of 2,401 runs | In the menu |
| Short or malformed control messages are acted on | Random settings change | Emulator | In the menu: refused |
| Some out-of-range control values are accepted, one of which drives the backlight past its normal limit | Wrong picture or too much light. [One of them, step by step](../examples/find-and-fix.md) | Code, emulator | In the menu: refused |
| One colour temperature value leaves stray memory as colour gains, and saves it | Wrong colours after every restart | Emulator | In the menu: refused |
| A factory reset erases the CAL1 and CAL2 calibrations | Calibration lost | Code | In the menu: kept, unless factory mode is on |
| A source that claims FreeSync is followed at any rate | Panel driven outside anything it is known to accept | Code | In the menu: only 49 to 62 Hz ([FreeSync](../chip/latency.md#freesync)) |
| A damaged boot logo stops start-up | The monitor hangs at power-on | Emulator | Built, **not installed** |
| HDR ignores whether an RGB source uses limited range | Raised black and dim white with such a source | **Inferred** that stock is wrong here | In the menu |
| Other damaged menu data can stop start-up | The monitor hangs at power-on | Emulator | None |
| One damaged bit in a stored settings byte | The monitor ignores all control messages | Emulator | None on the monitor |
| Another damaged bit in the same byte | The monitor stays in standby | Emulator | None on the monitor |
| The Adobe RGB blue is stored as 0.006 instead of 0.06, probably a typing error | In HDR mode, for a source that says it sends Adobe RGB: pure green about 12 % too strong. Rare | Code, calculated | None |
| The hours-used counter shown is 16 bits wide | It starts again from 0 after 65,536 hours | Emulator | None |
| HDR inherits hue and saturation from some presets | Colour shifted in HDR | Code | None in stock HDR: see [this](index.md#things-that-catch-people-out) |

How the first two were found: [Testing patches](../how/patch-testing.md#thousands-of-starts).

If the picture is wrong after a control message, choose a preset on the monitor (Color > Preset Modes) or use Color > Reset
Color. A factory reset also undoes it but erases CAL1 and CAL2.

## The standby race

With no signal, the monitor counts down and then asks itself for standby by setting a flag. A separate routine that checks
the input again every few seconds cleared that flag without looking. When both fell into the same moment, the request was
lost. The fix keeps the request while the no-signal state lasts. With two windows (PIP, PBP) and both sources gone, the
same race remains.

## Factory mode changes settings

[Factory mode](factory-mode.md) is Dell's service state. Entering it writes these settings: Smart HDR off (seen on the monitor too), Uniformity
Compensation off, and Auto Select off. Note your settings for these three, the preset and PIP/PBP before. Putting them
back through the normal menu, then switching the mains off and on, left no stored byte different (emulator, 11 starting
states; CAL1, CAL2, Custom Color and a live HDR signal were not tried).

## Related behaviour

These are choices more than faults, but catch people out:

* Some HDMI video formats are [trimmed at the edges](overscan.md) (overscan): interlaced ones, and 480, 576 or 720 lines sent as YCbCr.
  The Custom menu can turn that off.
* HLG is [read as PQ](hlg.md).
* HDR Vivid darkens content labelled above 1,200 cd/m2 ([HDR modes](hdr-modes.md#pleasing)).

More faults with control messages, two of them seen on the monitor: [Control message check](../tools/ddc-check.md#dell-up2718q).
