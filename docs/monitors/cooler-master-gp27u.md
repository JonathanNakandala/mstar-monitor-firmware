# Cooler Master GP27U

The Cooler Master GP27U is a 27-inch 4K monitor with 576 backlight zones and an MStar MST9U4 scaler chip. Its firmware can be unpacked,
read and run in the emulator, menus included.

The firmware is very nearly the same program as the [KTC M27P20P](ktc-m27p20p.md)'s: the same
boot code, factory menu text and built-in sample descriptions (code). One maker probably built both (inferred).

## Chip and parts

| Part | What is known |
|---|---|
| Scaler | MStar MST9U4 (code) |
| Panel | Text in the firmware: `K270WD-UT1000Q2` (code) |
| Input chip | A separate chip in front of the scaler; [its program](../other-monitors.md#partition-010f) is part of the update (inferred) |
| Flash chip, USB hub, LED drivers | Not known |

## Firmware

| Version | Size | SHA-256 |
|---|---|---|
| V1.45 | 2,162,524 bytes | `b9695ae252f7963797476a2096e18065b877b72399ed77c1b5e24f4ecb3a947f` |

No [signature](../signatures.md) was found: the file and the start-up code use checksums only (code). The menus point to an update from a USB stick (inferred).

## In the emulator

| Part | State |
|---|---|
| Start and main loop | Works |
| Buttons and menu | Work, menu pictures are drawn |
| Control messages | Standard brightness is answered |
| Video source | DisplayPort 4K 60 Hz and HDMI are accepted. HDR is not modelled |
| Standby | The standby processor's own program runs too. Without a first signal it [stays awake](ktc-m27p20p.md#in-the-emulator), as on the KTC |

As on the KTC, [let a new run pass 30,000 ticks](ktc-m27p20p.md#in-the-emulator) before the first control message. The highest
brightness it answers with is 255, not 100.

## Local dimming

576 zones, 32 by 18. The settings for how fast zones change are rise 64, fall 246, as on the KTC (code).

## Menus and languages

* Main menu: Input Select, Picture Setting, Color Adjust, Gaming Setup, Advanced, System (code).
* The menu is made of [character cells](../osd/approaches.md#character-cells) (code).
* 16 tables of text; the language list has 12 entries (code).
* The texts suggest five overdrive levels and one set as a percentage (inferred).

## What the firmware tool does

The same as for the KTC: read, unpack, compare, show the dimming settings, change menu text in a copy. Byte patches are refused until
somebody has reviewed the board.

## Not known

* The flash chip, and how it can be reached from outside.
* Which differences to the KTC change the picture, and which are only names and menu rows.

> [!WARNING]
> The factory messages of this firmware can erase and program flash (code). Do not send them to a real monitor.

## Best next step

[Compare it](../open-questions/other-monitors.md#which-tables-did-the-maker-change) with the KTC firmware. What differs between two such close
programs is what each maker chose, and most of the KTC work carries over.
