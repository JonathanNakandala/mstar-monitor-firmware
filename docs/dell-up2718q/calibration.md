# Calibration

All figures are from one monitor, read with an i1Display Pro colorimeter and a correction file for
this monitor model (not this unit), a Mac as the source and a patch in the centre of the screen.

What was tried first and why it ended with a 3D table: [How the calibration was reached](calibration-story.md), with a
[picture of the attempts](calibration-story.md#the-attempts-one-by-one).

**Reading the numbers.** Errors are [delta E ITP](../glossary.md), written as *average / worst*. Lower is better. The
project's pass marks are 3 / 5 for greys and 5 / 10 for colours. Different rows used different test colours, so compare
them roughly. HDR rows count greys and colours of 4.5 cd/m2 and more that the panel can show
([the comparison](colour-table.md#a-computed-table-measured)); SDR rows count every test colour.

## Summary: stock and calibrated

Errors, *average / worst*, measured on the monitor. Lower is better.

| Mode | Greys | Colours | Darkest colours (below 4.5 cd/m2) | Black, cd/m2 | Peak white, cd/m2 | Patch size |
|---|---|---|---|---|---|---|
| Stock HDR Normal | 21 / 29 | 29 / 67 | not scored | not listed | 855 | 10 % |
| Stock HDR Vivid | 63 / 77 | 79 / 100 | not scored | not listed | 1,057 | 10 % |
| **HDR Reference, calibrated** | **0.8 / 1.1** | **1.8 / 3.5** | 2.9 / 7.4 | 0.38 | about 330 | 10 %; size makes no difference |
| **HDR Reference zoned, calibrated** | **1.9 / 5.4** | **3.5 / 8.1** | 6.4 / 16.8 | 0 | limited to about 850 | 25 % |
| HDR Pleasing | [not scored](#pleasing) | not scored | not scored | 0 | about 1,020 | 10 % |
| Stock SDR Standard | 11 / 19 | 18 / 39 | not scored | 0.32 | 331 | 10 % |
| SDR [CAL1, as stored](#the-cal1-preset) | 2.7 / 8.6 | 4.5 / 12 | not scored | not listed | 205 (as stored) | 10 % |
| *Pass mark* | *3 / 5* | *5 / 10* | *none set* | | | |

HDR is compared with what the BT.2020 PQ signal asks for, using P3 colours; SDR with Display P3. In the calibrated HDR rows
the colours are ones the panel can show. Highlights asked at 600 and 1,000 cd/m2 in Reference: 1.5 / 2.7 against the nearest the panel can show.

**Where the calibrated modes still miss:**

* Reference zoned: a grey of 820 cd/m2 reads 769, just over the limit. The other eight greys are at 2.6 or less.
* Reference zoned: signals above about 2,000 [get brighter than its limit](hdr-modes.md#reference-zoned), up to 1,048 cd/m2.
* Reference zoned fits 25 % patches. White on 10 % patches read 9 to 17 % too dark with a table close to this one.
* Very dark colours are the weakest part of both modes.
* Fully saturated P3 red, green, blue, magenta and yellow lie outside the panel and stay off whatever is done.
* Not measured: HLG, Pleasing's Natural and Vivid looks after the corrections, and screen evenness.

## Which colours are off

Each dot is one colour the monitor was asked for, at its place on a u'v' colour chart: white in the middle, pure colours at the
corners. **The bigger and darker the dot, the further off the colour was.** All modes use one scale and one target, the light the
BT.2020 PQ signal asks for. The number beside a dot is the worst one in the average.

The same maps for another monitor, whatever its chip: [Measure any monitor](../tools/measure-your-monitor.md).

**The first four charts read the same colours**, so they compare dot for dot. Dell's worst colour in Normal, a strong red, goes
from 67 to 3.3 in calibrated Reference.

![Six u'v' charts. HDR Normal and Reference before calibration have middle-sized dots everywhere and the largest at strong red, 67 and 63. HDR Vivid has very large dots everywhere, up to 100. Calibrated Reference has only tiny dots for the same colours, 3.6 at most; Reference zoned has small ones. Pleasing has middle-sized dots.](images/colour-error-by-mode.svg)

**Vivid and Pleasing are not faulty because their dots are big.** Both are meant to be brighter than the signal asks, and brightness is
part of the error. With brightness set aside (calculated from the same readings), another order appears:

| Colours, *average / worst* | Whole error | Colour alone | In plain words |
|---|---|---|---|
| HDR Normal | 29 / 67 | 25 / 67 | The colours themselves are wrong: nearly all are too pale. 15 of the 19 are also too dark |
| HDR Vivid | 79 / 100 | 13 / 29 | Mostly too bright: 2.2 to 4.1 times the light asked for. Its colours are closer than Normal's |
| Pleasing | not scored | 5.2 / 7.5 (4 colours) | 1.5 to 1.7 times the light asked for, with nearly the right colour |
| Reference | 2.7 / 3.6 | 2.3 / 3.6 | Both close |
| Reference zoned | 3.5 / 8.1 | 2.2 / 7.2 | Both close |

![Four u'v' charts with a line from each colour asked for to the colour read. In HDR Normal the lines are long and point towards the middle, longest for strong red. In HDR Vivid and Pleasing they are short, in Reference, for the same colours, hardly visible.](images/colour-error-without-brightness.svg)

**Squares cannot be repaired.** They mark colours outside what the panel can show, such as fully saturated P3 red, green and blue. A
few squares lie inside the triangle: very dark colours, for which the black of the steady backlight is already too bright.

By brightness, Reference is even except in the dark. Reference zoned is worst below 4.5 cd/m2. In HDR Normal the error is about the
same at every level read:

![Rows for HDR Normal, Reference and Reference zoned; columns for colours below 4.5, 4.5 to 50, 50 to 150 and above 150 cd/m2. Normal averages 28 to 31 where it was read, and was not read below 4.5. Reference averages 3.1 in the dark and 1.5 to 2.7 above. Reference zoned averages 6.5 in the dark and 3.1 to 4.5 above.](images/colour-error-by-mode-and-brightness.svg)

**What the maps do not cover:**

* **Two scores for Reference.** These colours were read a day after the calibration: greys 2.2 / 3.4, colours 2.7 / 3.6. The
  [summary](#summary-stock-and-calibrated) gives 0.8 / 1.1 and 1.8 / 3.5, from other test colours read right after it. Those
  stop well short of the corners, but include darker ones: the chart by brightness uses them.
* Reference zoned and Pleasing read other colours. Compare their pattern, not dot with dot.
* Reference zoned was read on patches of 25 % of the screen, all others on 10 %.
* Dell's modes and Pleasing were read with local dimming only, and Pleasing only in its Lively look. HLG was not read.
* Not drawn: black, colours below 0.4 cd/m2, and patches brighter than a mode can get, such as Reference's
  [highlights](#summary-stock-and-calibrated).

## Stock accuracy (measured)

| Mode | Greys, every test colour | Colours, every test colour | Greys, as for the calibrated modes | Colours, as for the calibrated modes | Compared against |
|---|---|---|---|---|---|
| HDR Normal | 17 / 29 | 36 / 84 | 21 / 29 | 29 / 67 | BT.2020 PQ, P3 colours |
| HDR Vivid | 53 / 77 | 82 / 108 | 63 / 77 | 79 / 100 | BT.2020 PQ, P3 colours |
| SDR Standard | 11 / 19 | 18 / 39 | | | Display P3 |

"As for the calibrated modes": only greys and colours of 4.5 cd/m2 and more that the panel can show.

* HDR Normal is visibly pink and too dark over much of its range; Vivid is 1.3 to 2.9 times too bright. Peak white is
  855 cd/m2 (Normal) and 1,057 cd/m2 (Vivid).
* SDR's brightness curve runs from about 2.3 near black to 1.8 near white instead of 2.2.
* The panel is wider than sRGB, so sRGB content looks over-saturated in Standard.

## The CAL1 preset

The test monitor's CAL1 slot holds a calibration to Display P3. Read at 205 cd/m2 white (seen, one unit, 137 patches):

| CAL1 compared against | Greys | Colours |
|---|---|---|
| Display P3 | 2.7 / 8.6 | 4.5 / 12 |
| sRGB | 2.7 / 8.6 | 15.5 / 35 |

**So CAL1 behaves as a Display P3 preset**, far closer than Standard. Another unit's slot holds whatever was loaded into
it.

**Where it comes from.** An early version of this project's [SDR tool](../tools/sdr-calibration.md) very probably made it. Comparing the files shows
that every stored table, the matrix and both levels are the same as in a preview of that tool. That tool's own log says "not saved",
and how the preview was stored afterwards was not written down. It is older than the
[correction of the tool's full scale](../tools/sdr-calibration.md#what-has-been-tried), so its lightest steps may be clipped (inferred).

**Measure in the slot you will load.** Standard applies per-unit factory white balance gains; a CAL slot applies only its
contrast (emulator, and it explains the CAL1 readings). A calibration worked out from Standard readings will be wrong in
a CAL slot.

## SDR settings and HDR

HDR Normal has a calibration of its own, separate from CAL1 and CAL2, so the two can differ. From the emulator:

* The menu's **Contrast** carries from SDR into HDR. Contrast stored in a CAL slot does not, nor do the CAL tables or the
  Custom Color gains.
* While in HDR the monitor still reports the SDR preset and brightness to a computer, so a tool may believe it is
  calibrating something it is not.
* Do not send contrast or gain messages while in HDR: they take effect and persist into SDR.

## Correcting SDR

[SDR calibration](../tools/sdr-calibration.md) is a program for this. Its present version has not calibrated the monitor: a new
Display P3 calibration made with it has not been saved in CAL1. SDR does not need the
[3D table](colour-table.md): red, green and blue light add up to white within 0.2 %, and mixed colours follow from the three channels ([measured](picture-pipelines.md#sdr-standard-preset)),
so three curves, a matrix and a final table can correct it. HDR needs the table because there the colours do not add up.

## What was changed

The changes run on [custom firmware](custom-firmware.md), in a mode called [HDR Reference](hdr-modes.md#reference):

* the backlight is held steady (no local dimming), so white tops out at about 330 cd/m2. Reference zoned keeps local dimming;
* the six-colour saturation stage is switched off and the colour strength lowered;
* [live calibration](live-calibration.md) loads a new colour matrix, curves and final tables into the running monitor
  until the readings pass;
* each Reference mode then got its own [3D table](colour-table.md#what-this-project-loads-instead). Under it sits a plain
  matrix, and the curves and final tables change nothing. **That is what is stored**, not the fitted curves.

What a matrix, curves and tables are: [Colour correction basics](../chip/colour-basics.md).

## Result (measured)

| HDR Reference | Greys | Colours |
|---|---|---|
| Fitted matrix, curves and final tables, no 3D table | 2.3 / 3.9 | 2.8 / 6.1 |
| A plain matrix and a [3D table](colour-table.md#a-computed-table-measured) | **0.8 / 1.1** | **1.8 / 3.5** |
| Without the table: ten fully saturated P3 colours, outside the panel | | 14.6 / 24.4 (best possible average: 9.3) |

The 3D table was checked with new colours after each correction. The highlight patches and one grey were the same each time.
The readings and the scripts are in `calibration/tables/`. For the rows without the table, the check
colours were not used to correct the run, but they had been used in building the tool's model. Black and greys up to 0.2 cd/m2
read the same with the table as without it.

### Pleasing

Pleasing is meant to look bright and lively, so it has no accuracy score. Its white is close to standard (x 0.312, y
0.328) and highlights bend instead of stopping hard. Dark blue is lifted much more than white. The figures are under
[HDR modes](hdr-modes.md#pleasing).

### Keeping it

The measurements were made with live data, which is lost at power-off. The same data is [stored in
flash](stored-calibration.md). After a power cycle all three modes looked right; they were not measured again.

## Limits

| Limit | Value | Kind |
|---|---|---|
| Panel colour range | 75 % of BT.2020, 95 % of P3 | computed |
| Black, steady backlight | about 0.37 cd/m2 | measured |
| White, steady backlight | about 330 cd/m2; brighter highlights are cut off | measured |
| Above 330 cd/m2, without a 3D table | hue drifts: a bright sky or skin highlight turns white | measured |
| Above 330 cd/m2, with one | the hue is kept, brightness stops at the peak | measured |

## Not covered

* **Other patch sizes in Reference zoned**: the same white changes with the size of the patch, so one calibration cannot
  fit all.
* Sources other than the Mac used here.
* Screen uniformity, warm-up and drift over time: not measured.
* [SDR](#correcting-sdr).
