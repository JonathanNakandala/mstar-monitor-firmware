# Dough Spectrum One

The Dough (Eve) Spectrum One is a 27-inch gaming monitor with an MStar MST9U4 scaler chip. Its firmware versions ES07D02, ES07D03 and
ES07DC9 can be read, and run in the emulator, main menu included.

It was sold with two panels: 1440p at up to 280 Hz (`ES07D02`) and 4K at up to 144 Hz (`ES07D03`, `ES07DC9`). Many firmware
versions are public, which makes it good for comparing. The **Spectrum Black** is a different monitor that appears to have a Realtek chip.

## Chip and parts

| Part | What is known |
|---|---|
| Scaler | MStar MST9U4 (code) |
| Panel | Texts in the firmware: `LM270WQB` (ES07D02), `LM270WR8` (ES07D03, ES07DC9) (code) |
| Flash chip | W25Q128JV, 16 MiB (from other people's notes, inferred) |
| USB hub | VL822 (from other people's notes, inferred) |
| Backlight | At the edge (from other people's notes, inferred) |

## Firmware

13 update images were read. The start of each SHA-256:

| Series | Versions |
|---|---|
| ES07D02 | 101 `5f0a7bf92119`, Beta01 (1167) `e319da9490df` |
| ES07D03 | 102 `d0fecef0580f`, 104 `62027f7e2b1f`, 105 `536d94f761d8`, 106 `199bb51c3d31`, 107 `ccf83898548c`, 108 `136d982c65f8`, Beta01 (1149) `bf394e15b209`, Beta02 (1169) `ac2299e193b0`, Beta 03 `d9be1e1c7aad` |
| ES07DC9 | 100 `435b473e32b2`, 101 `0b5d8350af99` |

No [signature](../signatures.md) was found in the images (code). The packages hold a Windows program that writes the scaler, and separate updaters for the USB chips.

## In the emulator

| Part | State |
|---|---|
| Start and main loop | Works |
| Buttons and menu | The main menu can be read, with a work-around in the emulator |
| Control messages | Works on all 13 images: `emu ddc IMAGE --get-vcp 0x10`. Several messages one after another only with ES07D03 Beta 02 and Beta 03; the others then [restart themselves](../tools/ddc-check.md#other-monitors) in the emulator. [Which codes answer](../control-codes/monitors/dough-spectrum-one.md) |
| Settings memory | Works (tried with ES07D03 Beta 03): an empty one is filled with the maker's defaults, and changes are kept over a restart |
| Video source | **Not working yet:** a DisplayPort 4K source stops ES07D03 107 at a register the emulator does not know. Not looked into |

**The button `code_fe` acts as a power button** (code, emulator): the firmware masks all interrupts, switches parts off and then waits in
a jump to itself. The emulator has no standby for this board, so the run ends there as "stuck". Tried with ES07D03 107 and ES07D02 101.

The 107 and ES07D02 101 images were run here; that the main menu opens is recorded for all 13.

**Settings memory.** The settings are in a small memory chip outside the scaler. Its place and the start-up routine come from the
[dough_es07d03_firmware](https://github.com/niklas389/dough_es07d03_firmware) project. In the emulator, with ES07D03 Beta 03:

* The firmware takes a chip that is empty (all `FF`) and writes its defaults into it.
* A brightness set by a message, and a change made in the menu, were saved and were still there after a restart.
* No real monitor's memory was used, so nothing is known here about the factory's values in it.

`emu serve` does this with `"effects":{"devices":true}` and `"osd":"off"`; load again with `"keep_eeprom":true` for the restart. The other 12 versions were not tried.

## Local dimming

The number of zones in the settings depends on the version (code):

| Image | Zones |
|---|---|
| ES07D03 107 | 16 (16 by 1) |
| ES07D02 101 | 32 (32 by 1) |

Whether the product really dims them is not known. The other versions were not looked at.

## Menus and languages

The menu is made of [character cells](../osd/approaches.md#character-cells). 16 tables of text (code). `mstarfw` finds them but shows wrong
letters, because the order of the letters in this firmware's font is not known.

## Several inputs at once

The layout code of ES07D03 108 has proper rectangles for three and four windows (code). Whether the menu offers them is not known:
[monitors compared](../chip/windows.md#monitors-compared).

## What the firmware tool does

`identify`, `check`, `extract` and `compare` work. Changing menu text does not, for the reason above. Byte patches are refused until somebody has
reviewed the board.

## Not known

* The order of the letters in the font.
* What changed between the versions.
* How the Windows program reaches the flash, and whether its route would help as a way back.

## Other people's work

> [!WARNING]
> **Do not send the control message `D6` (power mode) to this monitor.** An owner reports that it locks the menu, and that this stays after a
> power cut. In the emulator the stock firmware does lock its buttons.

An owner of the 4K model publishes [notes and patches](https://github.com/niklas389/dough_es07d03_firmware), some of them tried on a real monitor, and
[tools](https://github.com/niklas389/dough-monitor-tools). Another project [keeps the packages](https://github.com/BruhChacho/dough-monitor-firmware-archive)
and rebuilds part of one version. They are not part of this project. Several patches were run in the emulator here:
[what they repair, and what could be seen](../other-work/dough-es07d03.md).

## Best next step

Compare two neighbouring versions, such as ES07D03 106 and 107, with `mstarfw compare`: the maker's release notes say what to look for. For the
menu, work out the letter order from a word you can see on the screen.
