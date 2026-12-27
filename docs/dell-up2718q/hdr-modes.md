# The HDR modes of the Custom menu

The [Custom menu](../chip/modes.md#custom-menu) adds HDR modes on top of Dell's Smart HDR. They change the data the stock
[HDR pipeline](picture-pipelines.md#hdr-smart-hdr-normal-and-vivid) uses; limits on LED drive, power and heat stay stock's.

Stock HDR has two problems that a mode has to choose between (measured, see [calibration](calibration.md)):

* **Accuracy.** The same white in HDR Normal reads anywhere from 357 to 1,018 cd/m2 depending on how much of the screen it
  covers, because the backlight follows the picture. One correction cannot fit all sizes.
* **Punch.** Small bright highlights need that same backlight behaviour.

Stock Vivid shows the same effect: white on black, in cd/m2 (seen).

| Patch size | 1 % | 4 % | 10 % | 25 % | 50 % | 100 % |
|---|---|---|---|---|---|---|
| Vivid | 532 | 921 | 1,042 | 935 | 513 | 387 |

Small patches are held back by the way zones are lit, large ones by a limit on the total: all zones together may average
31 % of full drive (code).

Stock HDR Normal varies the same way. White at the signal's maximum, relative to a 10 % patch (858 cd/m2), seen:

| Patch size | 1 % | 4 % | 10 % | 25 % | 50 % | 100 % |
|---|---|---|---|---|---|---|
| HDR Normal | 0.33 | 0.75 | 1 | 1.20 | 0.74 | 0.42 |

**So an HDR reading means little without its patch size.** The white also tints a little with size. SDR does not vary.

So there is one mode for each aim.

| Mode | Built on | Backlight | Above its limit | Aim | On the monitor |
|---|---|---|---|---|---|
| Reference | HDR Normal | All zones equal | Cut off at 330 cd/m2 | Show what the signal says | Calibrated and measured |
| Reference zoned | HDR Normal | Local dimming | Cut off at about 850 cd/m2, up to signals of about 2,000 | The same with deep black | Calibrated for 25 % patches; one bright grey just over the limit |
| Pleasing | HDR Vivid | Local dimming, fast | Gentle roll-off | Bright, lively HDR | White and roll-off corrected and measured |

The brightness curves of these and of stock, as pictures: [Tone curves](../chip/tone-curves.md).

The menu also has a "Calibrated" entry, which is not used. The calibration of these three modes is [stored in
flash](stored-calibration.md). The choice of mode is not saved, but the stored data can name [one to start
in](stored-calibration.md#starting-in-a-mode); without that, every start is stock HDR. Choosing a mode whose Smart HDR
setting is not on switches that setting on, and stock does save that.

### White by patch size, all modes

![Five small charts of brightness against patch size. HDR Normal rises from 412 cd/m2 at 1 percent of the screen to 1,018 at 25 and falls to 357 at 100. HDR Vivid goes from 790 to 1,056 at 10 percent and down to 381. Reference zoned goes from 572 at 2 percent to 1,048 at 25 and 374 at 100. Reference is flat at 323 to 324. Pleasing goes from 859 through 1,008 at 10 percent to 366; a weaker white of 600 goes from 552 through 657 at 10 percent to 246](images/brightness-by-size.svg)

* **Every zoned mode is brightest at 10 to 25 %** and much darker on a full white screen. Only Reference, with its steady
  backlight, does not change.
* **Normal and Vivid were read 6 seconds after the patch appeared, the tables at the top of this page after 3.** From 10 % up both agree within 2 %.
  At 1 % the later reading is far higher: 790 instead of 532 in Vivid, 412 instead of 280 in Normal. Small patches were probably still
  getting brighter (inferred).
* **Reference, Reference zoned and Pleasing** were read with the stored calibration, at a signal of 4,000. The weaker white of Pleasing
  was read with an earlier matrix; white at 1,000 and 4,000 was the same with both, within 1 %.
* **Reference zoned goes above its limit** of about 850 at 25 % for this very strong signal: [see below](#reference-zoned).
* **Peak figures on other pages** are readings at 10 %: 855 and 1,057 cd/m2 at a signal of about 3,000, 862 and 1,056 here at the maximum.

## Reference

The backlight is held steady, at a level the stock power limit allows for a full white screen. White then tops out at about
330 cd/m2 at the standard white point, and reads the same from 2 % to 100 % of the screen (measured at about 200 cd/m2 within 0.5 %, and at a signal of 4,000 within 0.2 %). The
price is black: about 0.37 cd/m2 instead of 0, and no highlights above 330.

Below the limit the signal is followed exactly; above it, it is clipped. A roll-off would start bending well below the limit.
How accurate the mode is, and how its data gets there, is under [Calibration](calibration.md) and
[Live calibration](live-calibration.md).

## Reference zoned

The same data with [local dimming](../chip/backlight.md). Black reads 0, but the same white changes with its size. White
readings on the monitor with neutral correction tables and no limit, in cd/m2:

| Signal | 2 % patch | 10 % | 25 % | 50 % | 100 % |
|---|---|---|---|---|---|
| 330 | 157 | 242 | 288 | 274 | 158 |
| 2,000 | 558 | 863 | 1,026 | 641 | 367 |

The mode has a limit of its own, about 850 cd/m2: with Reference's 330 it would be darker than Reference. With the stored
calibration the limit holds up to a signal of 1,500, but not for the strongest signals. White on 25 % patches, in cd/m2:

| Signal, stored calibration | 100 | 300 | 620 | 820 | 1,000 | 1,500 | 2,000 | 2,500 | 3,000 | 3,500 | 4,000 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Read | 101 | 299 | 619 | 770 | 811 | 818 | 772 | 852 | 927 | 979 | 1,048 |

The cause is the bright end of the mode's 3D table. The stored data sets no separate cut-off, so the table does the limiting, and no patch
above 820 was used to build it. Worked out from the table alone, the signal dips and climbs at the same places. The light
stays at about what stock HDR Normal reaches (1,018), and stock's power limits still apply. A cut-off at 1,500 in the data
(`clip_nits`) was tried and not kept. White then stays at 829 from 1,500 to 4,000, but it cuts each channel off alone, so bright
colours change hue: a skin tone at 4,000 moved from x 0.450, y 0.353 to 0.361, 0.400, a yellowish green. The bright end of the table itself has to be rebuilt.

With its own [3D table](colour-table.md), measured on 25 % patches with colours the table was not built from: greys 1.9
average and 5.4 worst, colours 3.5 and 8.1 (delta E ITP). The limits are 3 / 5 and 5 / 10. Only the brightest grey is
over: 820 cd/m2 reads 769. Colours below 4.5 cd/m2 are off by 6.4 on average. Black reads 0. One calibration cannot fit
all patch sizes: white on 10 % patches read 9 to 17 % too dark with a table close to this one.

Setting **Backlight > Response** to Fast makes the zones follow moving highlights more quickly. In use it looked clearly
better than the stock response (by eye on one unit, not a measurement). The live calibration
build uses it automatically in this mode.

## Pleasing

Stock Vivid is brighter at the peak (1,057 against 855 cd/m2), less pink, and lets each backlight zone follow its brightest
point, so it was used as the base. What is changed (design; readings below):

| Stock Vivid | Pleasing |
|---|---|
| Content labelled as mastered at 4,000 cd/m2 is shown 3.4 times darker (10,000: 8.5 times) | Highlights are rolled off from the source's own peak; the rest is not darkened |
| Shows up to 2.9 times the light the signal asks for | **Look** keeps some of that boost: Natural (follows the signal), Lively (halfway, the default), Vivid (stock) |
| Takes the colour primaries of the *mastering display* as those of the signal when the signal cannot say BT.2020, as RGB over DisplayPort cannot (read in code) | Treats PQ as BT.2020 |
| Zone response slow or fast as the preset has it | Fast response |

Measured on stock Vivid, 10 % patch: a signal of 50 cd/m2 shows as 146, 200 as 401, 600 as 769 and 1,000 as 1,002. The
looks only take light away from this, so for content up to 1,200 cd/m2 none is brighter than stock Vivid. The look curves
are a fit from greys at one patch size.

White on the monitor **without calibration data**, 10 % patch, cd/m2:

| Signal | Natural | Lively | Vivid |
|---|---|---|---|
| 20 | 20 | 32 | 52 |
| 200 | 201 | 279 | 396 |
| 600 | 607 | 682 | 766 |
| 1,000 | 998 | 1,003 | 1,002 |
| 4,000 | not read | 1,062 | not read |

* From a Mac there is then no gentle roll-off: highlights stop hard at about 1,060, and coloured ones lose their hue
  above about 1,000. The built-in roll-off starts only when the source states a peak above 1,200; what the Mac states
  was not read.
* White is slightly purple, and strong dark colours are lifted more than white.

The [stored calibration](stored-calibration.md) has a colour matrix and a curve that correct the first two (Lively):

| | Without | With |
|---|---|---|
| White at a signal of 100, x y (goal 0.313, 0.329) | 0.304, 0.305 | 0.312, 0.328 |
| Signal of 1,000 | 1,003 | 913 |
| Signal of 4,000 | 1,062 | 1,018 |
| Skin at 1,800: share of its colour left | 14 % | 30 % |

* Highlights bend from about 660 cd/m2. Colours keep their hue up to about 1,000 and still fade well above that.
* A dark red shows 1.7 times the light asked for (white: 1.5). Blue is lifted most, 2.9 times at the lowest level read.
* These readings are of Lively. Natural and Vivid use the same matrix and curve and were not read with them.
* In this mode stock's colour strength dims the whole picture, white included. In HDR Normal it only changes colours.
* A full white screen is much darker than a small patch: 254 instead of 682 for a signal of 600.

## Stock metadata handling

A source sends figures describing how its content was mastered. When the stated peak is under 1,000 cd/m2, or the figures
contradict each other, stock replaces the whole block with defaults (code). HDR Normal ignores the figures altogether.
Pleasing keeps a copy of the source's own values before this happens.

### Which colour space stock Vivid assumes

HDR Normal ignores what the source says about its colours. Vivid takes the colours of the *mastering display* from the
source's metadata, unless the source flags BT.2020 in one particular way (emulator):

| Link and signal | Vivid assumes |
|---|---|
| HDMI flagged BT.2020 | BT.2020 |
| DisplayPort, YCbCr flagged BT.2020 | BT.2020 |
| DisplayPort, RGB (flagged BT.2020 or not) | The mastering display's colours |

RGB over DisplayPort is the usual computer link. With content mastered on a P3 display, Vivid then treats BT.2020 data as
P3 and colours come out less saturated (computed, not measured). Pleasing always treats PQ as BT.2020.

## If Windows HDR looks washed out

The report: on a Windows PC over HDMI, turning HDR on makes the whole picture pale and wrong. **Nobody here has seen that
PC or screen**, so this is a list of likely causes, ranked by judgement. None is confirmed.

| Likely cause | How sure |
|---|---|
| Windows shows the desktop as true sRGB in HDR. On this wide-gamut screen it was over-saturated before, so now it looks weak. That is correct behaviour | Inferred, from public sources |
| The monitor's own HDR is inaccurate: pink and too dark in Normal ([measurements](calibration.md#stock-accuracy-measured)) | Seen |
| The PC sends limited-range RGB and HDR ignores the range setting, so black is raised. The [custom menu](../chip/modes.md#custom-menu) has a fix | Emulator; that stock is wrong is inferred |
| A source that does not state its range is taken as full range | Emulator |
| Switching range while the signal stays up may not be picked up | Emulator |
| The menu's Input Color Format was set by hand and no longer matches the signal | Code |

Things to try, none of them risky:

1. In Windows and the graphics driver, note the colour format, range and bit depth being sent.
2. Compare RGB Full and RGB Limited on a dark HDR scene, switching HDR off and on after each change.
3. Compare the same PC over DisplayPort. If it looks the same, HDMI is not the cause.

The general advice, for any computer: [Best settings without custom firmware](best-settings.md#on-the-computer).
