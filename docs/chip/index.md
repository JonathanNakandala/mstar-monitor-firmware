# The chip

What the scaler chip can do, as far as it has been worked out. Most of this is for the **MST9U4 in the Dell UP2718Q**; what
other monitors' firmware shows is [at the end](#in-other-monitors). No public document for the chip is known to exist.
The chip vendor's software for related chips helped to [make sense of the firmware](../how/index.md), but a feature counts here only when a
shipping firmware touches it.

The whole monitor in one picture: [How it all fits together](../architecture/index.md#how-it-all-fits-together).

The chip as a machine:

| Page | What it covers |
|---|---|
| [The processors](processors.md) | The three processors, the instruction set, how they talk |
| [Start-up, interrupts and timing](running.md) | Boot stages, interrupts, timers, main loop, watchdog, debug interfaces |
| [Memory map](memory.md) | Where flash, DRAM, registers and caches sit |
| [How often can it be written?](memory-wear.md) | Wear of the flash and of the settings memory, and what it means for scripts |
| [Registers](registers.md) | How they are addressed, which banks do what, how much is understood |
| [Picture hardware](picture-hardware.md) | Frame memory, panel link and timing, backlight link |
| [Pins, buses and outside parts](pins.md) | Supplies, fan, buttons, I2C, flash, USB hub |
| [Chip family and open questions](family.md) | MST9U3, U4 and U5, and what is not known |

Looking for something else:

* To choose a setting, go to [Selectable modes](modes.md).
* Where each stage sits in the picture is under [Picture pipelines](../dell-up2718q/picture-pipelines.md).
* What is installed on the test monitor is under [Custom firmware](../dell-up2718q/custom-firmware.md).

## How it is known

| Word | Meaning |
|---|---|
| Seen | Observed or measured on the Dell test monitor |
| Emulator | The firmware does it in the [emulator](../tools/emulator.md); no monitor showed it |
| Code | Read in the firmware |
| Inferred | A conclusion from indirect evidence, such as driver code for another MStar chip |

"Custom menu" is [this project's menu](modes.md#custom-menu). "Service menu" is Dell's factory menu, which can overwrite the
factory calibration.

## Features

Stock means Dell's own firmware.

| Feature | What it does | Dell stock | Choose it in | How it is known |
|---|---|---|---|---|
| [Frame buffer sync](latency.md#how-the-output-follows-the-input) | Ties the 60 Hz output to the input | Used | Automatic | Code |
| [Low latency sync](low-latency.md) | Another sync method that may shorten the delay | Never used | Custom menu | Emulator |
| [FreeSync following](latency.md#freesync) | Panel follows the source's frame rate | Present, never advertised | Only by overriding the computer | Code; not tried |
| [Refresh above 60 Hz](latency.md#refresh-rate) | Faster panel | Not used; at most a few Hz more would fit the panel link at 10 bits | Nowhere | Code and arithmetic |
| [Overdrive](overdrive.md) | Speeds up pixel changes | Used, two strengths | Stock menu | Code |
| [3D colour table](../dell-up2718q/colour-table.md) | Remaps any colour | Loaded with data that changes nothing | Custom menu (test tables) | Seen |
| [Colour matrix and curves](colour.md#blocks) | Corrects colour and brightness | Used in HDR and some presets | Stock presets, Custom menu | Seen |
| [HDR tone curve](colour.md#blocks) | Fits HDR to the screen | Used | Stock Smart HDR, Custom menu | Seen |
| [Six-colour adjustment](colour.md#blocks) | Hue and strength of six colours | Used in HDR and some presets | Stock menu | Seen |
| [HLG](../dell-up2718q/hlg.md) | The broadcast kind of HDR | Present, not used (HLG is read as PQ) | Custom menu | Emulator |
| [Uniformity compensation](colour.md#uniformity-compensation) | Evens out the screen | Used in two presets | Stock menu; Custom menu keeps it in HDR | Code |
| [Sharpness and scaling](colour.md#blocks) | Resizes and sharpens | Used | Stock menu | Code |
| [Dynamic contrast](colour.md#blocks) | Curve and backlight follow the picture | Present, switched off | Code only | Code |
| [Local dimming](backlight.md) | Backlight zones follow the picture | Used in HDR | Stock Smart HDR; Custom menu | Seen |
| [Steady backlight](backlight.md#steady-or-zoned) | All zones equal | Used in SDR | Automatic in SDR; Custom menu in HDR | Seen |
| [Pixel compensation](backlight.md#switched-off-by-dell) | Brightens pixels over dimmed zones | Present, switched off | Custom menu | Emulator |
| [Backlight heat fallback](backlight.md#limits-and-heat) | Lowers the backlight after long heavy use | Used | Automatic | Code |
| [Two windows (PIP, PBP)](inputs.md#two-windows) | Shows two inputs at once | Used | Stock menu | Code |
| [HDMI and DisplayPort receivers](inputs.md#video-inputs) | Video input | Used | Stock menu | Seen (DisplayPort), code |
| [HDMI 2.1, compressed video (DSC)](inputs.md#video-inputs) | Higher rates | Not seen | Nowhere | Code |
| [USB switching](inputs.md#usb-and-sound) | Moves USB devices with the input | Used | Stock menu | Code |
| [Test patterns](modes.md#custom-menu) | Full-screen and window colours | Used by the factory self-test | Custom menu, service menu | Emulator |
| [Standby and wake](power.md) | Sleeps with no signal | Used | Stock menu (Monitor Sleep) | Code |
| [Watchdog](running.md#watchdog) | Restarts a hung processor | Switched off | Nowhere | Code |

**Looked for and not seen** in Dell's use of the chip: noise reduction, "super resolution", motion interpolation and
backlight strobing. That is not proof that the chip lacks them: code for noise reduction is there, but switched off and never reached
(emulator). Whether the picture is dithered has not been worked out.

## In other monitors

These come from reading other makers' firmware (more on [Other monitors](../other-monitors.md)). None was tried on a
monitor, and a text or a setting in a firmware does not prove the product uses it.

| Seen in | What it shows |
|---|---|
| Cooler Master GP27U, KTC M27P20P | 576 backlight zones, with zones set to light much faster than the Dell's; timing for a panel driven as two halves; updates from a USB stick; sound-mute code |
| LG 28MQ780 | HDMI 2.1 and USB-C input descriptions, no FreeSync offered; four-window layouts; updates from a USB stick |
| Samsung Odyssey G5 | Menu logic and input descriptions for 100 Hz and above |
| Dough Spectrum One | Sold as a 4K 144 Hz monitor on this chip |

So the Dell's 60 Hz limit comes from its panel and link, not from the chip family. Whether the chip in the Dell would
accept another maker's settings is **not tried**.
