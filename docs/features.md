# Features

What the tools and the custom firmware for MStar monitors can do, and whether each part works.

* **Works**: in use and tested.
* **Partly**: works with limits, or only in the emulator.
* **No**: not available.

"Dell" means the UP2718Q. "Others" means other MStar monitors; which ones is listed in [Firmwares](firmwares.md),
and monitor by monitor in [What works on which monitor](support.md).

## Tools

| Feature | Dell | Others |
|---|---|---|
| Identify and unpack an image | Works | Works |
| Rebuild an image byte for byte | Works | Works for all [the monitors here](monitors/index.md) |
| Change pictures, text and bytes in a copy | Works | Partly: menu text on [some of them](support.md#how-far-each-monitor-got), for the emulator only. Byte patches are refused until a board has been reviewed |
| [One web page](tools/inspecting.md#one-page-with-everything) with what the tool finds in a file (`report`) | Works | Works |
| List and export [picture tables](tools/picture-tables.md) (gamma, HDR curves, matrices, overdrive) | Works | Works |
| Read an EDID file, and [make a copy without the serial number](tools/inspecting.md#an-edid-you-can-share) | Works | Works. Not tried on a file saved from a monitor |
| Look up [control codes](control-codes/index.md) | Works: all known codes | Partly: the advertised list for six more monitors, answers for four |
| Boot in the emulator | Works | Partly: varies per model |
| Menus and buttons in the emulator | Works | Partly: some models |
| Compile C for AEON | Works | Partly: compiles for [most boards](tools/compiler.md#boards-and-unconfirmed-instructions). [Four small examples](other-work/index.md#try-it-with-your-own-file) ran inside Samsung, LG 27GL850, Dough and S718QL firmware, in the emulator only |
| Patch stock functions and compare in the emulator | Works | Partly: by hand, as in those four examples. The [patch kit](tools/compiler.md#writing-a-patch) and its list of stock functions are for the Dell only |
| Write C for the [standby processor](standby/index.md) | Partly: in the emulator only | Partly: two [examples](examples/index.md#the-standby-processor) need no firmware. Of a monitor's own program, the tool opens only files where it knows the key area |
| Find out what an unknown firmware needs to run (`emu discover`) | - | Partly: says how far it came and what to run next. [One example, step by step](examples/unknown-firmware.md) |
| Read the code in Ghidra | Works | Partly |
| Read the whole flash chip from a monitor | Works (USB, HDMI) | No |
| [Write flash](tools/flash-tool.md) on a monitor | Partly: experimental, one unit | No |
| Guide for [adding a new monitor](tools/add-monitor.md) | - | Partly: up to an emulator profile |

## On a Dell monitor

These are changes to the monitor's behaviour. See [custom firmware](dell-up2718q/custom-firmware.md) for what is
installed. Each is explained in the [Dell pages](dell-up2718q/index.md).

| Feature | State |
|---|---|
| Extra "Custom" menu | Works on the monitor |
| HDR modes Reference, Reference zoned and Pleasing | Works on the monitor, [measured](dell-up2718q/calibration.md) |
| HDR calibration with a colorimeter and the chip's 3D colour table, held in memory | Works on the monitor, lost at power-off unless stored |
| [Store that calibration in flash](dell-up2718q/stored-calibration.md) | Works on the monitor: written, there after a power cycle, all three modes checked by eye |
| Menu fixes, test patterns, HLG, HDR tone options, low latency, overscan off | Partly: installed, but tried in the emulator only |
| SDR local dimming, finer backlight steps | Partly: emulator only, cannot be installed |

The full list, feature by feature: [What it can do](dell-up2718q/capabilities.md).
