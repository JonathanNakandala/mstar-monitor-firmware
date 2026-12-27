# What each monitor tells the computer (EDID)

An **EDID** is a small block of data that a monitor hands to a computer over the video cable: its name, the picture sizes and
refresh rates it takes, and what it can do with colour and HDR. The computer normally sends only what is listed there.

All values here come from the descriptions stored **inside each firmware file** (code). None was read from a real unit,
except that the Dell UP2718Q's DisplayPort description was [compared with a real one](../chip/inputs.md#what-the-monitor-tells-the-computer).

## What can differ on a real unit

The stored descriptions are templates. A firmware holds several for one monitor, and the one a computer gets can differ:

* **Which variant.** Settings such as HDR, two windows, FreeSync or the DisplayPort version pick between them. A row below
  combines all variants for one kind of input, so "none, 48 to 144 Hz" means that some variants offer it and some do not.
* **Changes made at run time.** The Dell writes a serial number and date into its copy, and uses a copy stored in its settings
  memory if that one is good. Samsung also writes into its copy, and HP can read one from a memory chip (code). The KTC and
  Cooler Master rewrite their tables before using them (emulator).
* **Claims, not measurements.** Peak brightness and refresh are what the maker wrote down.

## Picture sizes and refresh

"Main mode" is the first detailed timing, the one a computer usually prefers; several values are several variants. "Fastest
mode" is the highest refresh rate listed anywhere in them. "Refresh range" is the stated range of the input, and "FreeSync" is
AMD's separate block for [variable refresh](../chip/latency.md#freesync). "HDMI variable rate" is HDMI 2.1's own field.

<!-- begin generated: edid-modes -->

| Monitor | Input | Main mode | Fastest mode | Refresh range | FreeSync | HDMI variable rate |
| --- | --- | --- | --- | --- | --- | --- |
| Dell UP2718Q | DisplayPort | 1920x2160 at 60 Hz; 3840x2160 at 30 Hz; 3840x2160 at 60 Hz | 3840x2160 at 60 Hz | 29 to 86 Hz | none | - |
| Dell UP2718Q | HDMI | 1920x2160 at 60 Hz; 3840x2160 at 30 Hz; 3840x2160 at 60 Hz | 3840x2160 at 60 Hz | 29 to 86 Hz | none | none |
| Dell UP3218K | DisplayPort | 3840x2160 at 60 Hz | 3840x4320 at 60 Hz | 24 to 75 Hz | none | - |
| KTC M27P20P | DisplayPort | 3840x2160 at 60 Hz | 3840x2160 at 160 Hz | 48 to 160 Hz | 48 to 160 Hz | - |
| KTC M27P20P | HDMI | 3840x2160 at 60 Hz | 3840x2160 at 160 Hz | 48 to 160 Hz | 48 to 160 Hz; none | 48 to 160 Hz; none |
| Cooler Master GP27U | DisplayPort | 3840x2160 at 60 Hz | 3840x2160 at 160 Hz | 48 to 160 Hz | 48 to 160 Hz | - |
| Cooler Master GP27U | HDMI | 3840x2160 at 60 Hz | 3840x2160 at 160 Hz | 48 to 160 Hz | 48 to 160 Hz; none | 48 to 160 Hz; none |
| Dough Spectrum One, ES07D03 | DisplayPort | 1920x2160 at 60 Hz; 3840x2160 at 60 Hz | 3840x2160 at 144 Hz | 48 to 144 Hz; 48 to 76 Hz | 48 to 144 Hz; none | - |
| Dough Spectrum One, ES07D03 | HDMI | 1920x2160 at 60 Hz; 3840x2160 at 60 Hz | 3840x2160 at 144 Hz | 40 to 144 Hz; 48 to 144 Hz; 48 to 76 Hz | 48 to 144 Hz; none | 48 to 144 Hz; none |
| Dough Spectrum One, ES07D02 | DisplayPort | 1280x1440 at 60 Hz; 2560x1440 at 60 Hz | 2560x1440 at 280 Hz | 48 to 280 Hz; 48 to 76 Hz | 48 to 240 Hz; none | - |
| Dough Spectrum One, ES07D02 | HDMI | 1280x1440 at 60 Hz; 2560x1440 at 60 Hz | 2560x1440 at 280 Hz | 48 to 255 Hz; 48 to 76 Hz | 48 to 240 Hz; none | 48 to 280 Hz; none |
| LG 28MQ780 | DisplayPort | 1280x2880 at 60 Hz; 2560x1440 at 60 Hz; 2560x2880 at 60 Hz | 2560x2880 at 60 Hz | 59 to 61 Hz | none | - |
| LG 28MQ780 | HDMI | 1280x2880 at 60 Hz; 2560x1440 at 60 Hz; 2560x2880 at 30 Hz; 2560x2880 at 60 Hz | 2560x2880 at 60 Hz | 59 to 61 Hz | none | none |
| LG 27GP950 | DisplayPort | 3840x2160 at 60 Hz | 3840x2160 at 160 Hz | 40 to 60 Hz; 48 to 120 Hz; 48 to 144 Hz; 48 to 160 Hz; 48 to 60 Hz; 60 to 120 Hz; 60 to 144 Hz | 48 to 120 Hz; 48 to 144 Hz; 48 to 160 Hz; 60 to 120 Hz; 60 to 144 Hz; none | - |
| LG 27GP950 | HDMI | 3840x2160 at 30 Hz; 3840x2160 at 60 Hz | 3840x2160 at 144 Hz | 30 to 60 Hz; 48 to 120 Hz; 48 to 144 Hz; 60 to 120 Hz; 60 to 144 Hz | 48 to 120 Hz; 48 to 144 Hz; 60 to 120 Hz; 60 to 144 Hz; none | 48 to 120 Hz; 48 to 144 Hz; 60 to 144 Hz; none |
| HP U28 4K HDR | DisplayPort | 3840x2160 at 60 Hz | 3840x2160 at 60 Hz | 30 to 60 Hz | 40 to 60 Hz | - |
| HP U28 4K HDR | HDMI | 3840x2160 at 60 Hz | 3840x2160 at 60 Hz | 30 to 60 Hz | 40 to 60 Hz | none |
| Samsung Odyssey G5 | DisplayPort | 1720x1440 at 60 Hz; 3440x1440 at 100 Hz; 3440x1440 at 60 Hz | 3440x1440 at 165 Hz | 50 to 100 Hz; 50 to 165 Hz; 50 to 75 Hz; 60 to 165 Hz | 60 to 165 Hz; none | - |
| Samsung Odyssey G5 | HDMI | 1720x1440 at 60 Hz; 3440x1440 at 100 Hz; 3440x1440 at 60 Hz | 1720x1440 at 165 Hz | 50 to 100 Hz; 50 to 165 Hz; 50 to 75 Hz | 60 to 100 Hz; none | none |
| Dell S718QL (projector) | HDMI | 3840x2160 at 30 Hz; 3840x2160 at 60 Hz | 3840x2160 at 60 Hz | 24 to 120 Hz | none | none |

<!-- end generated: edid-modes -->

The same values as a picture, read from the firmware files (code). **An EDID is what a monitor tells a computer, not what its panel can do.** A bar
shows the rates the monitor says it takes, not rates that were tried.

![Bars per monitor and input from 24 to 280 Hz. The ranges of the two Dell monitors and the HP lie below 90 Hz, the LG 28MQ780's is only 59 to 61. KTC, Cooler Master, Dough, LG 27GP950 and Samsung have at least one range up to 144 Hz or more, nearly always with a FreeSync range. The Dell S718QL states 24 to 120 Hz but lists no mode above 60. The LG 27GL850 is marked as not found](images/refresh-ranges.svg)

* **Several bars of one colour** are several variants of the description, not several settings at once. Variants with no FreeSync are not drawn;
  the table has them.
* **Marks are not all modes.** Only the main modes and the fastest one were kept.
* **A mark outside the bars** is a mode that the stated range excludes: 280 Hz on the Dough ES07D02's HDMI input, whose range ends at 255.
* An input without a row has no description under the monitor's own name in the file.

## HDR and colour

"Traditional HDR" and PQ are two of the ways of coding HDR video. Black is the darkest level claimed. None of these files
offers HLG, the broadcast kind.

<!-- begin generated: edid-hdr -->

| Monitor | Input | HDR curves | Peak / average / black, cd/m2 | Wide colour | Bits per colour |
| --- | --- | --- | --- | --- | --- |
| Dell UP2718Q | DisplayPort | PQ, traditional HDR; none | 1015 / 400 / 0.045; not given | BT.2020; not listed | 10 |
| Dell UP2718Q | HDMI | PQ, traditional HDR; none | 1015 / 400 / 0.045; not given | BT.2020; not listed | 12 |
| Dell UP3218K | DisplayPort | none | not given | not listed | 10 |
| KTC M27P20P | DisplayPort | PQ, traditional HDR | 1015 / 658 / 0.17 | BT.2020 | 10 |
| KTC M27P20P | HDMI | PQ, traditional HDR | 1015 / 630 / 0.19 | BT.2020 | 12 |
| Cooler Master GP27U | DisplayPort | PQ, traditional HDR | 1207 / 854 / 0.2 | BT.2020 | 10 |
| Cooler Master GP27U | HDMI | PQ, traditional HDR | 1207 / 818 / 0.23 | BT.2020 | 12 |
| Dough Spectrum One, ES07D03 | DisplayPort | PQ, traditional HDR; none | 718 / 718 / 0.064; not given | BT.2020; not listed | 10 |
| Dough Spectrum One, ES07D03 | HDMI | PQ, traditional HDR; none | 718 / 718 / 0.064; not given | BT.2020; not listed | 10, 12 |
| Dough Spectrum One, ES07D02 | DisplayPort | PQ, traditional HDR; none | 718 / 718 / 0.058; not given | BT.2020; not listed | 10 |
| Dough Spectrum One, ES07D02 | HDMI | PQ, traditional HDR; none | 718 / 718 / 0.058; not given | BT.2020; not listed | 10 |
| LG 28MQ780 | DisplayPort | PQ; none | 295 / 295 / 0.3; not given | BT.2020; not listed | 8, 10 |
| LG 28MQ780 | HDMI | PQ; none | 295 / 295 / 0.3; not given | BT.2020; not listed | 8, 12 |
| LG 27GP950 | DisplayPort | PQ; none | 604 / 400 / 0.1; not given | BT.2020; not listed | 10 |
| LG 27GP950 | HDMI | PQ; none | 604 / 400 / 0.1; not given | BT.2020; not listed | 8, 12 |
| HP U28 4K HDR | DisplayPort | PQ, traditional HDR | 436 / 436 / 0.0001 | BT.2020 | 10 |
| HP U28 4K HDR | HDMI | PQ, traditional HDR | 436 / 436 / 0.0001 | BT.2020 | 12 |
| Samsung Odyssey G5 | DisplayPort | PQ; none | not given | BT.2020; not listed | 10 |
| Samsung Odyssey G5 | HDMI | PQ; none | not given | BT.2020; not listed | 8, 12 |
| Dell S718QL (projector) | HDMI | PQ, traditional HDR; none | not given | BT.2020; not listed | 12 |

<!-- end generated: edid-hdr -->

## HDMI link

TMDS is the older way of sending HDMI, FRL the faster one of HDMI 2.1. "Compression" is Display Stream Compression as announced
in the HDMI block; no file offers it. DisplayPort's speed and compression are announced outside the EDID, so the descriptions
say nothing about them.

<!-- begin generated: edid-link -->

| Monitor | Highest TMDS clock | HDMI 2.1 rate (FRL) | Compression (DSC) | 4:2:0 |
| --- | --- | --- | --- | --- |
| Dell UP2718Q | 600 MHz | none | not offered | yes |
| KTC M27P20P | 1200 MHz | 48 Gbit/s | not offered | yes |
| Cooler Master GP27U | 1200 MHz | 48 Gbit/s | not offered | yes |
| Dough Spectrum One, ES07D03 | 600 MHz | 48 Gbit/s | not offered | yes |
| Dough Spectrum One, ES07D02 | 600 MHz | 48 Gbit/s | not offered | yes |
| LG 28MQ780 | 600 MHz | none | not offered | yes |
| LG 27GP950 | 600 MHz | 48 Gbit/s | not offered | yes |
| HP U28 4K HDR | 600 MHz | none | not offered | yes |
| Samsung Odyssey G5 | 600 MHz | none | not offered | yes |
| Dell S718QL (projector) | 600 MHz | none | not offered | yes |

<!-- end generated: edid-link -->

## Monitors without a row

* **LG 27GL850.** Its file holds a table of descriptions for a whole line of LG monitors. Which of them this monitor serves is
  not known.
* **Dough, other versions.** ES07D02 and ES07D03 (which ES07DC9 also uses) are covered.

The Dough, KTC and Cooler Master descriptions sit in the program of a separate [input
chip](../other-monitors.md#partition-010f) that is part of the update.

## Curiosities found on the way

* **Sample descriptions everywhere.** Blocks named `MStar Demo` and `FREESYNC70-40` come with the chip maker's software
  (inferred). The same ones are in nearly every file here; the LG 28MQ780 and 27GP950 have none.
* **Other products' leftovers.** The Dell UP3218K also holds a `DELL UP2715K` description. HP's file has an `HP Z43`.
  Samsung's has two other Samsung models and a sample for another maker's monitor. The KTC and Cooler Master share a whole set,
  down to a Philips monitor and a test block named `PG27P5U`. Dough's have Philips and Sony TV descriptions.
* **Wrong checksums.** Each 128-byte block ends in a byte that makes the sum of all its bytes a multiple of 256. Some blocks in the LG 27GL850's table
  fail this in their second half. It probably gets put right when a block is used (inferred).
* **Ranges that exclude their own modes.** Many blocks list a timing outside the range they state, often 24 or 30 Hz modes below a
  48 Hz minimum. The Dell lists 24 Hz below its stated 29 Hz. Computers generally cope.
* **A clock nothing can send.** The KTC and Cooler Master HDMI descriptions state a highest TMDS clock of 1200 MHz, twice
  what HDMI allows for that way of sending. Probably a slip of the maker (inferred).
* **Half pictures.** Some fastest or main modes are half as wide or half as high as the screen (1720x1440 on the Samsung,
  3840x4320 on the Dell UP3218K). They are probably for two-window use or for a picture sent in two halves (inferred).
* **Odd line rates.** Several blocks give the same number as lowest and highest line rate. Taken literally that rules out their
  own modes. It looks like a habit of the tool that made them (inferred).

## Read one yourself

**From a firmware file**, with no monitor:

```sh
poetry run mstarfw edid list FILE            # every description in the file
poetry run mstarfw edid dump FILE --index 0 --output d.bin   # save one as a .bin file
```

**From a monitor**: a computer already has it. On Linux it is the file `/sys/class/drm/card*-*/edid`; copy it, then:

```sh
poetry run mstarfw edid read monitor-edid.bin
poetry run mstarfw edid read monitor-edid.bin --share for-others.bin
```

A description from your own monitor can hold its serial number. `--share` writes a copy without it:
[what it removes](../tools/inspecting.md#an-edid-you-can-share). Share that copy, not the original.
