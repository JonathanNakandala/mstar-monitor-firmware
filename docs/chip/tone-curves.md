# Tone curves

A tone curve says how bright a screen shows each brightness that the content asks for. It matters for HDR, where a film can
ask for far more light than the screen gives. The Dell UP2718Q fits it one way at stock and others in
[this project's HDR modes](../dell-up2718q/hdr-modes.md).

| Label | Meaning |
|---|---|
| Code | Computed from the source of the menu, or read in the program |
| Model | A model fitted to readings of one unit |
| Measured | Read from the screen of one Dell UP2718Q with a colorimeter |
| Inferred | A conclusion from indirect evidence |

## Asked for and shown

A film made for 1,000 cd/m2 on a screen that gives 330 cannot be shown as it is. **Clipping** follows the film exactly up to
330 and shows everything brighter as 330, so detail in highlights is lost. A **roll-off** starts below the peak and bends
gently: highlights keep their differences, and pay for it by being a little darker than asked before the peak. Both axes
are logarithmic. The picture is a computed example with the standard roll-off of BT.2390, not a monitor's curve.

![Line chart, asked against shown brightness from 10 to 1,000 cd/m2. A dashed straight line is content shown as asked. The clipped line follows it to 330 and then turns flat. The rolled-off line leaves it at about 180 and bends smoothly into 330.](images/tone-idea.svg)

## Clipping one channel or all three

A blue sky asks for 200, 400 and 600 cd/m2 of red, green and blue ([the basics](colour-basics.md)). Cutting each channel off
by itself keeps red at 200 and brings green and blue to 330: another colour, paler and greener. Scaling all three by the same
factor, 330/600, gives 110, 220 and 330: the same colour, darker. That is called keeping the hue.

![Three groups of bars for red, green and blue with a swatch each. Asked for: 200, 400, 600, a light sky blue. Each channel cut off alone: 200, 330, 330, a greyish teal. All three scaled alike: 110, 220, 330, the same blue as asked, darker.](images/tone-hue.svg)

## Curves held in firmware files

[`mstarfw tables extract`](../tools/picture-tables.md) finds tables in a firmware file. **A table in a file is not proof that
the monitor uses it.** The curve that fits HDR to the Dell's screen is not one of them: the program computes it while it
runs ([stage C](../dell-up2718q/picture-pipelines.md#side-by-side)), and it was not found as a table in any file.

### Static tone tables

Three curves of 513 points turn an amount of light into a signal, the way a camera does: HLG and two logarithmic curves.
Each matches its formula (code). Whether the Dell uses them is not known. A fourth static table of the same group,
`lut1_static`, is not drawn; its use is not known either.

![Line chart with three curves from input 0 to 1. All rise steeply from black and flatten towards 1; the curve for a range of 316 to 1 lies highest, HLG in the middle, the 100 to 1 curve lowest.](images/tone-static-tables.svg)

### 16-point brightness curves

The `default` curve is a straight line and changes nothing. The `lift` curve lies slightly below that line in the darker half
and well above it in the brighter half. The Dell's HDR Normal runs a brightness curve that lifts the picture, and Vivid's
changes nothing (code, emulator). That this table is Normal's curve is inferred, and the finder marks it `ambiguous`. Where
the 16 points sit along the input is inferred from the default being a straight line.

![Line chart from 0 to 255. The dashed default is the diagonal. The lift curve runs just under it up to about the middle, then jumps above it and reaches full scale before the input does.](images/tone-brightness-curves.svg)

### Backlight output curves

These are not tone curves for pixels: they turn the level measured in a backlight [zone](backlight.md) into how hard the zone
is lit. The Dell loads Vivid's from the program. For Normal, the monitor loads a curve of its own from its
[settings memory](../dell-up2718q/eeprom.md), written at the factory, so the one in the file is not what a monitor uses
(emulator).

![Line chart from 0 to 255. The Vivid curve rises steeply and is at full scale a little past the middle of the input. The Normal curve in the file rises about half as fast, levels off near four fifths and reaches full scale only at full input.](images/tone-backlight-curves.svg)

### The same tables in other firmware

| Table | Same bytes as the Dell UP2718Q | Another table | Not found |
|---|---|---|---|
| `tone_hlg`, `tone_log100`, `tone_log316`, `lut1_static` | KTC M27P20P, Cooler Master GP27U, LG 28MQ780, LG 27GP950, Samsung Odyssey G5, Dough Spectrum One, HP U28 | None | Dell UP3218K, U2718Q, S718QL |
| Brightness curve, `default` | The seven above and Dell U2718Q | None | Dell UP3218K, S718QL |
| Brightness curve, `lift` | None | None | All ten others |
| Vivid backlight curve | LG 28MQ780, LG 27GP950 | KTC and GP27U share one; Samsung and HP share one | Dough, Dell UP3218K, U2718Q. The S718QL match is a flat line, not counted |
| Normal backlight curve | None | KTC and GP27U share one; the two LG share one; Samsung; HP | Dough, Dell UP3218K, U2718Q, S718QL |

One file of each monitor was read: Dell UP2718Q M2T102, UP3218K M2T204, U2718Q M2B102, S718QL M0R006, KTC 2.0.3A, GP27U
1.45, LG 28MQ780 3.03, LG 27GP950 4.4.0, Samsung 1012.1, Dough ES07D03 108 and HP 1.0.4.0. "Not found" means that the tool
found none, not that there is none. Many backlight matches outside the Dell are marked `ambiguous`.

## The Dell at stock and reconfigured

| | Stock HDR Normal | Stock HDR Vivid | Reference | Reference zoned | Pleasing |
|---|---|---|---|---|---|
| Built on | | | Normal | Normal | Vivid |
| Highlights | Follow the zones | Content above 1,200 darkened as a whole | Clipped at 330 | Clipped at about 850, up to signals of about 2,000 | Rolled off from the source's peak |
| Source's stated peak | Ignored | Used | Ignored | Ignored | Used |

The rows are from [HDR modes](../dell-up2718q/hdr-modes.md).

### What the menu's code changes

The modes change the first table of the HDR path. Everything after it, including stock's own tone curve, still acts, so
these lines are **what is passed on, not what the screen shows** (code). In the Reference modes the
[3D table](../dell-up2718q/colour-table.md) then makes up for the stages behind.

![Two log-log charts. Top: stock Normal passes everything on; Reference zoned follows it and turns flat at 850, Reference at 330. Bottom, content mastered at 4,000: stock Vivid lies lowest, a straight line reaching 1,200 only at 4,000. The three Pleasing looks lie above it and bend into 1,200 from about 1,000; Vivid look highest, then Lively, then Natural.](images/tone-code.svg)

* Stock Vivid divides by the mastering peak when that is above 1,200, which darkens the whole picture. Pleasing does not.
* Pleasing rolls off only when the source states a peak above 1,200. With a lower one it clips at 1,200.
* The Lively and Natural looks take light away to offset the boost that stock Vivid adds later. They are a fit to greys, not a
  calibration.
* The stored calibration has its own curve for Pleasing, which is not in these lines.

### What the screen shows

White, as read from one unit (measured), with the stored calibration on the three changed modes. **Read each panel with its patch
size**: in every mode but Reference, [the same white changes with the size of the patch](../dell-up2718q/hdr-modes.md#white-by-patch-size-all-modes).

![Six small charts of white asked for against white read. HDR Normal, 10 % patch, runs a little under the as-asked line, bends at about 800 and reaches 855 for a signal of 3,000. HDR Vivid, 10 % patch, runs far above the line, meets it at 1,000 and is flat at about 1,060. Reference, 10 % patch, lies on the line and stops at about 330. Reference zoned, 25 % patch, lies on the line up to about 600, is flat at about 820 from 1,000 to 1,500, falls to 772 at 2,000 and climbs to 1,048 at 4,000; that part is marked as a known fault. Pleasing with Lively lies above the line up to 600; on a 10 % patch it reaches 1,010 at 4,000, on a 25 % patch it is flat at about 900 from 1,500. The sixth chart shows the bright end of Reference zoned on linear axes.](images/tone-measured.svg)

* **Stock Normal is darker than asked**: 66 to 95 % of the request up to 800 cd/m2, least at 300. It then bends gently instead of
  clipping.
* **Stock Vivid is far brighter than asked**: 50 shows as 146 and 200 as 401. From 1,200 it clips at about 1,060.
* Both stock curves were read with a Mac. Vivid reacts to the peak a source states, so another source can give another curve.
* **Reference follows the signal** and stops at its limit.
* **Reference zoned has a fault above 1,500**, in [its 3D table](../dell-up2718q/hdr-modes.md#reference-zoned).
* **Pleasing** was read on two patch sizes, which are not joined. The readings without calibration data, and Natural, are in
  [HDR modes](../dell-up2718q/hdr-modes.md#pleasing).

### Stock Normal in the model

The [model of the monitor](../tools/colour-without-a-monitor.md) has stock's tone curve and brightness curve as fitted
numbers. For greys it gives this share of the panel's full light (model, one unit, order of the stages inferred). The
factory matrix, the final tables and the moving backlight are not in it, so it is no picture of what stock Normal shows.

![Log-log chart of share of full light against cd/m2 into stock's tone curve. Two lines rise together from 0.15 cd/m2. With the brightness curve, the line is a little lower in the shadows and higher above about 100, ending near 0.6 at 1,100; without it the end is near 0.4.](images/tone-stock-model.svg)

## Draw them from your own file

```sh
poetry run python scripts/gen_tone_charts.py --dell FILE
```

`--tables FOLDER` takes a folder that `mstarfw tables extract` wrote, and `--out FOLDER` draws somewhere else. No monitor is
needed. The readings behind the chart of white are in `calibration/tables/readings`. New ones, as CSV files of
`calibration/patches/measure.py`, replace one mode's readings of one patch size and redraw it:

```sh
poetry run python scripts/gen_tone_charts.py --take zoned 25 FILE.csv
```

`--scale` is the factor from the brightness asked of the Mac to the brightness in the signal (2.01 here).

Three of the pictures show the maker's tables as read from your file
([what not to share](../safety.md#what-not-to-share)).
The titles say Dell also for another maker's file. [Other pictures for your monitor](../tools/draw-for-your-monitor.md).
