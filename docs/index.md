# MStar monitor firmware

Notes and tools for reverse engineering and changing the firmware of Dell, KTC, Cooler Master, Dough, Samsung, LG and HP monitors built on
**MStar** scaler chips such as the MST9U4. The
[scaler](glossary.md) is the main chip of a monitor: it receives the video signal, draws the menus and drives the panel.

| Chip | How far it was studied | Monitors |
|---|---|---|
| **MST9U4** | In depth, on one real Dell UP2718Q. The others from their firmware files only | [Dell UP2718Q](dell-up2718q/index.md), Dell UP3218K, KTC M27P20P, Cooler Master GP27U, Dough Spectrum One, Samsung Odyssey G5 LC34G55T, LG 28MQ780, LG 27GP950, HP U28 |
| **MST9U3** | A little, from firmware files only | Dell S718QL projector, Dell U2718Q (chip inferred) |
| **MST9U5** | A little, from part of a flash copy only | LG 27GL850 |

What works on each: [Firmwares](firmwares.md). Older MStar chips and chips of other makers, such as Realtek, are not covered.
[Which chip does a monitor have?](tools/inspecting.md#step-2-which-chip-and-what-is-on-the-board)

This is an independent reverse engineering project. It is not connected with MStar, MediaTek or any monitor maker, and it
contains **no firmware**: you bring your own copy.

> [!WARNING]
> **Provided as is, without warranty, at your own risk.** Writing firmware can leave a monitor dead, and getting it back may need a
> chip programmer and opening the monitor. Read [Safety](safety.md) first.

It is published as a record of what was done and as a starting point for work on other monitors.

![The Dell's menu, open at the added Custom page](dell-up2718q/images/custom-menu.png)

*The Dell UP2718Q's own menu with a page added by this project: the column on the right. Drawn by the [emulator](tools/emulator.md) running the
monitor's firmware with the project's code in it. Not a photograph.*

## What you can do with it

| You want to | Go to |
|---|---|
| Start with a monitor of your own, whatever its make | [Start with your monitor](start-with-your-monitor.md) |
| Get a short answer to a common question | [Common questions](questions.md) |
| Set up a Dell UP2718Q well, without flashing anything | [Best settings](dell-up2718q/best-settings.md) |
| Learn something about a monitor that has no firmware file | [A monitor, but no file](start-with-your-monitor.md#a-monitor-but-no-firmware-file) |
| See how right the colours of any monitor are, whatever its chip | [Measure any monitor](tools/measure-your-monitor.md) |
| Draw the pictures of these pages for another monitor | [Draw these for your monitor](tools/draw-for-your-monitor.md) |
| Try something with no monitor and no firmware file | [What works without one](start-with-your-monitor.md#without-a-monitor-or-a-firmware-file) |
| Look inside a firmware update file | [Firmware tool](tools/firmware-tool.md) |
| Find out whether a firmware is for an MStar chip | [Inspecting a firmware](tools/inspecting.md) |
| See what is known about one monitor | [Other monitors](monitors/index.md) |
| Follow one unknown firmware from download to emulator | [An unknown firmware, step by step](examples/unknown-firmware.md) |
| Get another monitor running in the emulator | [Adding a monitor](tools/add-monitor.md) |
| Make a first small change to a copy | [A first patch](tools/first-patch.md) |
| Know how data gets in and out, and how fast | [Transfers and speeds](architecture/transfers.md) |
| Run firmware on your computer, without a monitor | [Emulator](tools/emulator.md) |
| Write C code for the monitor's main processor | [Tutorial](examples/first-function.md), [Compiler](tools/compiler.md) |
| Copy from small, tested changes | [Examples](examples/index.md) |
| Write C for the small processor that is awake in standby | [Examples for it](examples/index.md#the-standby-processor), [Changing the program](standby/changing.md) |
| Try backlight dimming settings without a monitor | [Backlight simulator](tools/backlight-simulator.md) |
| See the whole monitor in one picture, and how its parts work together | [How it all fits together](architecture/index.md#how-it-all-fits-together) |
| See what the chip can do and which modes you can select | [The chip](chip/index.md) |
| See how the on-screen menus work, and change them | [On-screen menus](osd/index.md) |
| See what works today, and for which monitors | [Features](features.md), [What works on which monitor](support.md), [Firmwares](firmwares.md) |
| Know how often a monitor's memories can be written | [Memory wear](chip/memory-wear.md) |
| Look up a control code | [Control codes](control-codes/index.md) |
| See everything the custom firmware can do, and how far each part is | [What it can do](dell-up2718q/capabilities.md) |
| Know whether your monitor could run changed firmware at all | [Signature checking](signatures.md) |
| Know what it takes to flash safely | [Making flashing safe](recovery.md), [The flash tool](tools/flash-tool.md) |
| Change HDR behaviour, calibrate, or control the monitor from a computer | [Dell UP2718Q](dell-up2718q/index.md) |
| See why the calibration ended up with a 3D table | [How the calibration was reached](dell-up2718q/calibration-story.md) |
| Learn about the subjects, or find other people's projects | [References](references.md) |
| Find something nobody has worked out yet | [Open questions](open-questions.md) |
| Judge how well something is known | [How it was checked](how/index.md) |
| Avoid mistakes that were already made here | [What did not work](how/what-did-not-work.md) |

## Where to start

1. [Set up your computer](setup.md).
2. [Get a firmware file](firmwares.md#getting-a-firmware-file) and [put it in the right folder](firmware-files.md).
3. Try the [firmware tool](tools/firmware-tool.md) on it.

Words that may be new are in the [glossary](glossary.md). All command options are in the
[command reference](reference/index.md).

## How sure is this?

Most of this was worked out by reading code and running it in an emulator. Pages say when something was **measured** on a
real monitor, or **predicted** by a model. An emulator result is not a measurement.

## Licence

Apache License 2.0. The changes to LLVM carry LLVM's own licence, Apache 2.0 with LLVM exceptions; the emulator may also be
used under the MIT licence.
