# Open questions

Things this project came across and did not follow to the end. Some could make another monitor better, some are only interesting.
They are here so that you can pick one up, not as a list of planned work.

Every question has a basis in a firmware that was read, in an emulator run or in a measurement. Where a page goes beyond that, it
says **guess**. How sure a fact is, is marked as on [the chip pages](chip/index.md#how-it-is-known).

## Where to look

| You have, or like | Look at |
|---|---|
| A monitor with many backlight zones (mini LED) | [Backlight and panels](open-questions/backlight-and-panels.md#backlight-and-local-dimming) |
| A fast, wide, OLED or otherwise different panel | [Other panels](open-questions/backlight-and-panels.md#other-panels) |
| A colorimeter | [Colour](open-questions/picture.md#colour) |
| A games console, or a phone with slow motion | [Latency and frame sync](open-questions/picture.md#latency-and-frame-sync) |
| Several computers on one monitor | [Inputs](open-questions/picture.md#inputs), [control messages](open-questions/other-monitors.md#control-messages) |
| Processors, compilers, emulators | [The chip](open-questions/chip-and-tools.md#the-chip), [emulator and compiler](open-questions/chip-and-tools.md#emulator-and-compiler) |
| Only a firmware file of another monitor | [Reading other firmware](open-questions/other-monitors.md#reading-other-monitors-firmware) |
| No monitor and no firmware | [Checking the simulator on other zone counts](open-questions/backlight-and-panels.md#checking-the-simulator-on-other-zone-counts), [things to try](start-with-your-monitor.md#without-a-monitor-or-a-firmware-file) |

## Good ones to begin with

These need only a computer, and give a result that others can use:

* [Compare the picture tables](open-questions/other-monitors.md#which-tables-did-the-maker-change) of your monitor's firmware with the
  Dell's.
* [Try dimming ideas](open-questions/backlight-and-panels.md#small-bright-objects) in the backlight simulator.
* [Compare an emulated menu with a photo](open-questions/chip-and-tools.md#are-the-emulated-menus-true) of the real one.
* [Read what your monitor advertises](open-questions/picture.md#what-your-monitor-advertises).

## Rules that apply to all of them

* Start with a file or the emulator. Each question names a first step that cannot harm a monitor.
* See [what did not work](how/what-did-not-work.md) first, so that you need not repeat it.
* **Do not raise LED current, power or brightness limits.** Nothing is known about what the parts can take, and the firmware's limits
  are the only protection found.
* **Do not send a message or write a register to see what it does.** [Why](dell-up2718q/control.md#why-care-is-needed).
* Leave signatures, keys and copy protection alone. [Safety](safety.md).
