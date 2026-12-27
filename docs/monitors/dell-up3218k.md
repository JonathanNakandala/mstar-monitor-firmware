# Dell UP3218K

The Dell UP3218K is a 32-inch 8K monitor with an MStar MST9U4 scaler chip, a relative of the UP2718Q but without HDR. Its firmware,
M2T102 and M2T204, can be unpacked and run in the emulator, and the menus of M2T204 are drawn.

## Chip and parts

| Part | What is known |
|---|---|
| Scaler | MStar MST9U4 (code). Whether the monitor has one or two is not known |
| Panel | LG Display (inferred from a code in the file) |
| USB hub | Microchip, USB ID `0424:274C`, the same as in the UP2718Q (inferred: Dell's own monitor software lists it, nobody read it from this monitor) |
| Flash chip | Not known. The emulator assumes 16 MiB, as on the UP2718Q |

## Firmware

Both versions are in one update package, 2,334,756 bytes each:

| Version | SHA-256 |
|---|---|
| M2T204 | `dc25f35062a591b723519e7b1387765e74191b0f537dbbb0b2874e370643a125` |
| M2T102 | `5b6a81d04eb86e426ba468d2578cec50b4a366da913daf3dad36f008b44728c5` |

This M2T102 is not the UP2718Q's, although it has the same number. Dell's program for Mac or Windows installs the update. No
[signature](../signatures.md) was found in the file (code). Dell's program seems to compare SHA-256 values instead (inferred).

What is special about these files (code, both versions):

| Place | What it is |
|---|---|
| Last four bytes | A checksum (CRC-32) of everything before it. Not a signature. Who checks it is not known |
| Trailer checksum | Not used: the field holds zeros |
| Partition `7777` | An unused row of the partition table, filled with `CC` |
| Partition `0881`, the start-up logo | Its length is not in the partition table but in a small header of its own |

## In the emulator

| Part | State |
|---|---|
| Start and main loop | Works, both versions |
| Buttons and menu | Work, menu pictures are drawn (M2T204) |
| Control messages | Standard brightness is answered, both versions |
| Video source | DisplayPort is accepted. There is no HDR in this firmware |
| Standby | The standby processor is not modelled |

**Brightness by message.** M2T204 answers in percent. M2T102 answers with the stored level and 255 as the highest value: 192 where
M2T204 answers 75 of 100. This is the firmware's own behaviour (code, emulator): while a bit in its settings is set, as it is after a
start, with an empty settings memory too, it reports the level as it is, and the 255 is written in the program. With the bit cleared by
hand in the emulator it answers 100 of 100. [What clears it in use is not known](../open-questions/other-monitors.md#when-does-the-up3218k-answer-brightness-in-percent).
A program should read the highest value and scale to it.

## Local dimming

No settings for it were found.

## Menus and languages

8 languages, 349 texts, 228 pictures (code).

## What the firmware tool does

`identify`, `check` and `extract` work, and unpacking and packing again gives the same file, on both versions.

You can change a text, a font or a picture in a copy and look at it [in the emulator](../osd/changing.md#example-rename-a-menu-entry). The
tool then updates the checksums, that of the whole file too. **Such a file is for the emulator only. Never flash it:** nobody has tested
a changed file on this monitor. The tool says so each time, there is no flash plan, and the flash tool refuses the file.

In **M2T204** the texts fill their place almost completely: renaming Color to Colour did not fit, by two bytes, and in this file the place cannot be made
larger. A word that packs smaller, such as one that the menu already uses, does fit. In M2T102 the same change works.

Its profile is read-only. What the reading commands [leave out](../tools/inspecting.md#what-is-left-out-and-how-you-see-it):

| Place | Grade |
|---|---|
| Partition `0109`, firmware of the secure processor | Copy protection |
| The one routine of the main program that loads it, 355 bytes | Copy protection |
| One place in each of the two standby banks, probably a key area | Precaution: a detector found it, nobody confirmed it |

Everything else in the main program can be read. If it holds more code for copy protection, that code is not marked.

## Not known

* What Dell's update program checks exactly, and what the start-up code checks.
* Who checks the checksum of the whole file: Dell's program, the monitor, or nobody.
* How the 8K picture is split over the chip or chips.

## Best next step

Find the code that reads the last four bytes of the file, in the firmware or in Dell's update program. That says what a changed file would
have to pass.
