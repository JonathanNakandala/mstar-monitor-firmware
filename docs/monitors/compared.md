# Monitors compared, subject by subject

The same questions asked of each firmware file: chip and panel, backlight, picture, menus, updates, buttons and sound. Most
of it was read from the makers' update files. **Only the Dell UP2718Q was tried as a real monitor.**

*Seen* means on a real monitor, *emulator* means seen when the firmware ran in the [emulator](../tools/emulator.md), *code*
means read in the file, and *inferred* is a conclusion that could be wrong ([more](../chip/index.md#how-it-is-known)).
"Unknown" and "not looked at" mean just that.

## Monitor family map

![Map of the monitors by scaler chip. MST9U4: the Dell UP2718Q, joined to the Dell UP3218K, a relative without HDR, and to the KTC M27P20P, which is close to it. The KTC and the Cooler Master GP27U run nearly the same program and share their backlight curves. The LG 28MQ780 and 27GP950 share backlight curves and panel corner points. Dough Spectrum One, Samsung Odyssey G5 and HP U28 have no closer relative stated. MST9U5: LG 27GL850. MST9U3: Dell S718QL and, inferred, Dell U2718Q. Chip unknown: Dell XPS One 2720.](images/family-map.svg)

Find your monitor, then read the pages of what it is joined or framed with: that work is the most likely to help. Every
monitor has [a page](index.md), except the Dell U2718Q ([an unknown firmware, step by step](../examples/unknown-firmware.md))
and the XPS One 2720 ([older chips](../firmwares.md)). If yours is not on the map,
[read the chip name in its file](../chip/family.md#how-to-recognise-the-chip-in-a-firmware) first.

Being close is about the files. It does not show that the boards are alike: **Dell's addresses and patches do not work on
relatives**, and only the Dell UP2718Q has been written to. [The grid below](#chip-makers-default-or-the-makers-own) compares
the picture tables pair by pair, and also shows single tables that monitors in different frames share.

## What the differences teach

* **One program, many settings.** Every monitor here with dimming settings carries the same kind of settings block, filled
  in differently. Zone counts run from 8 to 576. The number in the file is a setting: it does not prove how many groups of
  lights the product has or dims.
* **The KTC and Cooler Master are tuned to light zones quickly** (rise 64, against 244 or 246 elsewhere; a smaller number is
  faster). How dimming uses these numbers: [Backlight and dimming](../chip/backlight.md).
* **The overdrive table is nearly universal.** Only Samsung carries its own. So the table was probably not tuned for each
  panel (inferred): see [Overdrive](../chip/overdrive.md).
* **A panel name in a file is not proof.** Several firmwares hold a long list of panels, or the same leftover default name.
* **A signature is the exception.** Only the Dell and HP files carry one, and only HP's start-up code was found to check it.

## Chip maker's default or the maker's own

A table that is the same in monitors of different makers probably came with the chip maker's software. One that differs was
probably set for the product (both inferred).

![Grid of fourteen kinds of picture table against eleven monitors. Video decoding, gamma, HDR curves and the final Vivid table are the same wherever they were found, and overdrive everywhere but in the Samsung. Backlight curves and panel corner points come in several versions. The brightness curve, preset matrices and six-colour settings were found in the Dell UP2718Q only.](images/table-sharing.svg)

* **Probably defaults:** video decoding, gamma, the HDR curves, the final table and, except on Samsung, overdrive.
* **Probably chosen for the product:** the backlight curves and the panel's corner points. In an unknown firmware, look at these
  first. Some are shared all the same: KTC and Cooler Master have the same backlight curves, and the two LG the same curves and
  corner points. Single matches also occur between makers: Dell's Vivid curve is LG's, Samsung's is HP's, and Samsung has LG's
  corner points. Such values may be defaults that were left in (a guess).
* **Not found** means that the [firmware tool](../tools/picture-tables.md) did not recognise the table, not that there is none. The Dell
  S718QL has decoding tables of another kind, and a Vivid backlight curve that is a flat line, which is not counted.

`scripts/gen_table_sharing.py` draws the grid, also [from your own files](../tools/draw-for-your-monitor.md#5-tables-that-files-share).

## Chip and panel

Sizes, resolutions and refresh rates are those each [monitor's page](index.md) gives for the product. They were not read from the
files. For what each file tells a computer, see [EDIDs](edids.md).

<!-- begin generated: screen -->

| Monitor | Chip | Panel named in the firmware | Size and resolution | Panel refresh |
| --- | --- | --- | --- | --- |
| Dell UP2718Q | MST9U4 | none; LG Display (inferred, from the update file name) | 27 inch, 3840x2160 | 60 Hz |
| Dell UP3218K | MST9U4 | none; LG Display (inferred, from a code in the file) | 32 inch, 8K | unknown |
| KTC M27P20P | MST9U4 | `K270WD-UT1000Q1` (code) | 27 inch, 4K | unknown |
| Cooler Master GP27U | MST9U4 | `K270WD-UT1000Q2` (code) | 27 inch, 4K | unknown |
| Dough Spectrum One, ES07D03 | MST9U4 | `LM270WR8` (code) | 27 inch, 4K | up to 144 Hz |
| Dough Spectrum One, ES07D02 | MST9U4 | `LM270WQB` (code) | 27 inch, 1440p | up to 280 Hz |
| LG 28MQ780 | MST9U4 | not identified: a list of many (code) | 28 inch, 2560x2880 | unknown |
| LG 27GP950 | MST9U4 | not identified: a list of many (code) | 27 inch, 4K | 144 to 160 Hz |
| LG 27GL850 | MST9U5 | not identified: a list of many (code) | 27 inch, 1440p | 144 Hz |
| HP U28 4K HDR | MST9U4 | BOE `M280DCA` (code) | 28 inch, 4K | unknown |
| Samsung Odyssey G5 | MST9U4 | type text `32A4AF0EK` (code); CSOT and AUO 34-inch panels (inferred) | 34 inch, 3440x1440 | unknown |
| Dell S718QL (projector) | MST9U3 | none looked for | projector | unknown |

<!-- end generated: screen -->

## Backlight

The zones and filter values are read from each file (code). "Rise" and "Fall" set how fast a zone brightens and dims; the
thresholds decide when a change counts as large. Weights say how much neighbouring zones share. A *statistics grid* is how
finely the picture is measured, which is not always the number of zones. No dimming settings were found for the Dell UP3218K
and the S718QL.

<!-- begin generated: backlight-grid -->

| Monitor | Zones | Picture statistics grid | LED driver |
| --- | --- | --- | --- |
| Dell UP2718Q | 24x16 (384 zones) | 24x16 | 24 chips of 16 outputs, part unknown (emulator) |
| Dell UP3218K | none found | - | unknown |
| KTC M27P20P | 32x18 (576 zones) | 128x72 | unknown |
| Cooler Master GP27U | 32x18 (576 zones) | 128x72 | unknown |
| Dough Spectrum One, ES07D03 | 16x1 (16 zones) | 16x1 | unknown; lit from the edge (other people's notes) |
| Dough Spectrum One, ES07D02 | 32x1 (32 zones) | 32x1 | unknown; lit from the edge (other people's notes) |
| LG 28MQ780 | 6x4 (24 zones) | 6x4 | `NT50510A` named (code) |
| LG 27GP950 | 32x2 (64 zones) | 32x2 | `NT50510A` named (code) |
| LG 27GL850 | 6x4 (24 zones) | 6x4 | `NT50510A` named (code) |
| HP U28 4K HDR | 8x1 (8 zones) | 8x16 | unknown |
| Samsung Odyssey G5 | 8x1 (8 zones) | 24x40 | unknown |
| Dell S718QL (projector) | none found | - | laser light source |

<!-- end generated: backlight-grid -->

<!-- begin generated: backlight-time -->

| Monitor | Rise | Fall | Thresholds | Spread filter | Filter weights | Strength at start |
| --- | --- | --- | --- | --- | --- | --- |
| Dell UP2718Q | 246 | 246 | 20/54 | 5-point blur | 92,48,34,0,0 | 0 |
| KTC M27P20P | 64 | 246 | 20/54 | ring | 128,255,255,255,255 | 255 |
| Cooler Master GP27U | 64 | 246 | 20/54 | ring | 128,255,255,255,255 | 255 |
| Dough Spectrum One, ES07D03 | 244 | 246 | 20/54 | ring | 0,0,255,255,255 | 255 |
| Dough Spectrum One, ES07D02 | 244 | 246 | 20/54 | ring | 0,0,255,255,255 | 255 |
| LG 28MQ780 | 246 | 246 | 20/54 | 5-point blur | 92,48,34,0,0 | 255 |
| LG 27GP950 | 246 | 246 | 20/54 | 5-point blur | 92,48,34,0,0 | 255 |
| LG 27GL850 | 244 | 246 | 20/54 | ring | 255,255,255,255,255 | 255 |
| HP U28 4K HDR | 244 | 246 | 20/160 | ring | 255,255,255,255,255 | 255 |
| Samsung Odyssey G5 | 244 | 246 | 20/54 | ring | 0,255,255,255,255 | 255 |

<!-- end generated: backlight-time -->

## Picture and windows

The overdrive column compares the table in each file byte for byte (code). The HDR column is what the descriptions inside the
file claim (code), which is not a measurement: [EDIDs](edids.md). The windows column is from [Several inputs at
once](../chip/windows.md#monitors-compared); "layouts" means the program could place that many pictures, not that a menu offers
them.

<!-- begin generated: picture -->

| Monitor | Overdrive table | HDR in its EDIDs | Two or more pictures |
| --- | --- | --- | --- |
| Dell UP2718Q | the Dell's, which the rest are compared with | PQ, peak 1015 cd/m2 | PIP and PBP: 2 (code) |
| Dell UP3218K | same as the Dell UP2718Q | none | PIP and PBP (texts) |
| KTC M27P20P | same as the Dell UP2718Q | PQ, peak 1015 cd/m2 | 2 (inferred) |
| Cooler Master GP27U | same as the Dell UP2718Q | PQ, peak 1207 cd/m2 | 2 (inferred) |
| Dough Spectrum One, ES07D03 | same as the Dell UP2718Q | PQ, peak 718 cd/m2 | Layouts for 4 (code); menu unknown |
| Dough Spectrum One, ES07D02 | same as the Dell UP2718Q | PQ, peak 718 cd/m2 | unknown |
| LG 28MQ780 | same as the Dell UP2718Q | PQ, peak 295 cd/m2 | Layouts for 4 (code); menu unknown |
| LG 27GP950 | same as the Dell UP2718Q | PQ, peak 604 cd/m2 | Not looked at |
| LG 27GL850 | same as the Dell UP2718Q | unknown | Not looked at |
| HP U28 4K HDR | same as the Dell UP2718Q | PQ, peak 436 cd/m2 | Layouts for 4 (code); texts name a two-way split |
| Samsung Odyssey G5 | **its own** | PQ, no peak given | PIP and PBP (texts) |
| Dell S718QL (projector) | same as the Dell UP2718Q | PQ, no peak given | Not looked at |

<!-- end generated: picture -->

## Menus and control messages

"Control codes it lists" counts the codes in the list a monitor gives of itself when a computer asks (code). A listed code
may do nothing: [Control codes](../control-codes/index.md). How each menu is made: [How monitors make their
menus](../osd/approaches.md#which-monitor-uses-which-and-how-that-is-known).

<!-- begin generated: menus -->

| Monitor | Menu made of | Menu languages | Control codes it lists |
| --- | --- | --- | --- |
| Dell UP2718Q | drawn pictures (seen) | 8 (code) | 36 |
| Dell UP3218K | drawn pictures (emulator) | 8 (code) | 31 |
| KTC M27P20P | character cells (emulator) | 21 text tables (code) | 23 |
| Cooler Master GP27U | character cells (emulator) | 12 in the language list (code) | 23 |
| Dough Spectrum One, ES07D03 | character cells (emulator) | 16 text tables (code) | 33 |
| Dough Spectrum One, ES07D02 | character cells (emulator) | unknown | 33 |
| LG 28MQ780 | drawn pictures, probably (inferred) | no text tables found (code) | 23 |
| LG 27GP950 | unknown | unknown | 23 |
| LG 27GL850 | unknown | unknown | 24 |
| HP U28 4K HDR | character cells, a guess | 94 text tables, shown poorly (code) | 47 |
| Samsung Odyssey G5 | drawn pictures (emulator) | 16 (code) | 24 |
| Dell S718QL (projector) | not worked out | 10 (code) | 30 |

<!-- end generated: menus -->

## Updates and signatures

Details: [Signature checking](../signatures.md#monitor-by-monitor). "None found" is not "none exists".

<!-- begin generated: updates -->

| Monitor | How it is updated | Signature in the file | Checked at start |
| --- | --- | --- | --- |
| Dell UP2718Q | Dell's program for Mac or Windows | Yes, checked by the update program (code) | Checksum only (code) |
| Dell UP3218K | Dell's program for Mac or Windows | None found (code); the program seems to compare SHA-256 values (inferred) | Not looked at |
| KTC M27P20P | USB stick (inferred, from menu texts) | None found (code) | Checksum; no signature check found (code) |
| Cooler Master GP27U | USB stick (inferred, from menu texts) | None found (code) | Checksum; no signature check found (code) |
| Dough Spectrum One, ES07D03 | The maker's Windows program | None found (code) | Not looked at |
| Dough Spectrum One, ES07D02 | The maker's Windows program | None found (code) | Not looked at |
| LG 28MQ780 | USB stick looks possible (inferred) | None found (code) | Checksum; no signature check found (code) |
| LG 27GP950 | unknown | None found (code) | Not looked at |
| LG 27GL850 | unknown | None found (code) | Checksum; no signature check found (code) |
| HP U28 4K HDR | HP's program, through the USB hub (inferred) | **Yes**, RSA-2048 | **Signature** (code) |
| Samsung Odyssey G5 | USB stick looks possible (inferred) | None found (code) | Checksum; no signature check found (code) |
| Dell S718QL (projector) | USB disk (code) | None found (code) | Not looked at |

<!-- end generated: updates -->

## Buttons and sound

A *key code* is a value the [emulator's board file](../tools/boards.md) sends for one button. It is not always the number of buttons
on the case. A firmware that names several audio chips does not say which one is on the board.

<!-- begin generated: buttons-sound -->

| Monitor | Buttons | Sound |
| --- | --- | --- |
| Dell UP2718Q | 6 (code) | Line-out (seen), level fixed, mute (code, emulator) |
| Dell UP3218K | 6 (inferred, from the match with the UP2718Q) | unknown |
| KTC M27P20P | 7 key codes in the emulator's board file | Mute code (code); menu texts about sound (inferred) |
| Cooler Master GP27U | 7 key codes in the emulator's board file | Mute code (code) |
| Dough Spectrum One, ES07D03 | 6 key codes (emulator) | Lists the volume code (code); the rest unknown |
| Dough Spectrum One, ES07D02 | 6 key codes (emulator) | unknown |
| LG 28MQ780 | Remote-control style keys (emulator) | Possible audio chips listed: `NTP7515`, `ALC4020`, `ALC5629` (inferred) |
| LG 27GP950 | unknown | Possible audio chips listed: `NTP7515`, `ALC5629` (inferred) |
| LG 27GL850 | unknown | Possible audio chips listed: `NTP7515`, `ALC5629` (inferred) |
| HP U28 4K HDR | unknown | unknown |
| Samsung Odyssey G5 | 6 key codes, power not among them (emulator) | unknown |
| Dell S718QL (projector) | unknown | unknown |

<!-- end generated: buttons-sound -->
