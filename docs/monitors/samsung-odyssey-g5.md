# Samsung Odyssey G5

The Samsung Odyssey G5 LC34G55T is a 34-inch ultrawide monitor with an MStar MST9U4 scaler chip. Two versions of its firmware, 1005.3
and 1012.1, can be read, menu text included, and both run in the emulator.

## Chip and parts

| Part | What is known |
|---|---|
| Scaler | MStar MST9U4 (code) |
| Panel | 34-inch panels from CSOT and AUO (inferred) |
| Flash chip, USB, LED drivers | Not known |

## Firmware

| Version | SHA-256 |
|---|---|
| 1005.3 | `2b4d489886939aa58533866b6ad29867cf95ccd3cd942b6f058acdb0cabc39c7` |
| 1012.1 | `08085c4091728a085145a4e9fbf8ebd8972257546872aa11e3acb68a1e966947` |

No [signature](../signatures.md) was found in either; the start-up code checks a checksum (code). The download is a ZIP file with the plain
image; an update from a USB stick looks possible (inferred).

## In the emulator

| Part | State |
|---|---|
| Start and main loop | Works, both versions |
| Buttons and menu | Start screens and the source list are recorded as working. No main settings menu |
| Control messages | Standard brightness is answered, both versions: 100 of 100 |
| Video source | Choosing HDMI is recorded as working |

**A changed copy runs too.** The board profile knows each version by the program's own checksum, so changed menu text and moved partitions
do not matter (tried with 1005.3). A changed program is not recognised, and the emulator says so when it loads it.

Not working yet, and not looked into:

* **A DisplayPort 4K source** stops 1005.3 at a register the emulator does not know.
* **A short run of button presses** produced no menu pictures.

## Local dimming

8 zones in the settings (code). Whether the product really dims them is not known.

## Menus and languages

| Version | Languages | Texts |
|---|---|---|
| 1005.3 | 15 | 884 |
| 1012.1 | 16 | 886 |

The menu is made of [drawn pictures](../osd/approaches.md#drawn-pictures), 452 of them (code). `mstarfw strings list` shows the texts.

## What the firmware tool does

`identify`, `check`, `extract`, `compare` and `strings` work. Byte patches are refused until somebody has reviewed the board. The firmware has its own
overdrive table, unlike the KTC, which shares the Dell's (code).

## What changed from 1005.3 to 1012.1

Compared function by function, with moved addresses ignored (code; where a function begins and ends was worked out here):

| | |
|---|---|
| Functions in 1005.3 | 4,660 |
| The same in 1012.1 | 4,555 (97.7 %) |
| Changed, removed, added | 99, 6, 7 |
| Standby program | 99.2 % of the 4,496 instructions that could be followed are the same |

* **New:** a 16th language, two texts, the name of one more CSOT panel, and a reworked routine for the refresh rate texts (100, 120, 165 Hz).
  Two more tables of 1,024 numbers are probably tone curves (inferred).
* **Not new:** the version marks of the chip maker's libraries and, as far as the code shows, the compiler.
* What an owner would notice is not known. Most of the 99 functions were not read.

## Other people's work

Stock firmware names the wrong input when a computer asks which one is shown. An owner repaired that for version 1006.0:
[what they did, and the fault in the emulator](../other-work/samsung-lc34g55t.md).

## Not known

* Which panel is in which unit.
* What the changed functions of 1012.1 do for the user.

> Other monitors are sold as Odyssey G5 too. They may have a different chip, so check the full model name and
> [the file itself](../start-with-your-monitor.md#1-identify-the-file).

## Best next step

Read the changed functions: with 97.7 % the same, the rest is a short list, and the refresh rate routine is the largest change. In the emulator, find what opens the main menu.
