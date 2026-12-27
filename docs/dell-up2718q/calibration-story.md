# How the calibration was reached

How accurate the Dell UP2718Q is as sold, what was tried first **without** a 3D colour table, why that was not enough, and what
the table brought. For the current figures only, see [Calibration](calibration.md); for the programs, [Calibration tools](../tools/calibration-tools.md)
and [Calibrating from a Mac](../tools/calibration-on-a-mac.md).

**Conditions.** One monitor, an i1Display Pro with a correction file for this model (not this unit), a Mac as the source, a patch in
the centre of the screen. Errors are [delta E ITP](../glossary.md), *average / worst*, lower is better. HDR patches cover 10 % of the
screen unless a table says otherwise. The goal was 3 / 5 for greys and 5 / 10 for colours. The steps used different test colours, so
compare them roughly. HDR figures count greys and colours of 4.5 cd/m2 and more that the panel can show.
[The attempts in two pictures](#the-attempts-one-by-one).

## As sold

| Mode | Greys | Colours | Peak white, cd/m2 | Compared with |
|---|---|---|---|---|
| HDR Normal | 21 / 29 | 29 / 67 | 855 | BT.2020 PQ, P3 colours |
| HDR Vivid | 63 / 77 | 79 / 100 | 1,057 | The same |
| SDR Standard | 11 / 19 | 18 / 39 | 331 | Display P3 |

The HDR rows are scored like the calibrated results (5 greys, 19 colours; [comparison](colour-table.md#a-computed-table-measured)).
The SDR row counts every test colour. Counted that way, with dark colours and colours the panel cannot show, HDR Normal reads
17 / 29 and 36 / 84, and Vivid 53 / 77 and 82 / 108.

HDR has three separate faults:

* **Tint.** White in HDR Normal is pink (x 0.307, y 0.294 instead of 0.313, 0.329).
* **Brightness depends on the picture.** The backlight follows the content, so the same white reads 357 to 1,018 cd/m2 depending on
  its size.
* **Colours do not add up.** Red, green and blue shown one by one give up to 1.7 times the light of white, which contains all three.

SDR has none of the last two. There red, green and blue add up to white within 0.2 %.

## First try: correct the tint only

The first correction kept Dell's backlight behaviour and brightness and used the simple tools: a 3 x 3 colour **matrix** and
one **curve** per channel.

| | Stock HDR Normal | Corrected |
|---|---|---|
| Tint error of greys, average | 13.4 | 1.3 |
| Brightness of greys against stock | 1 | 0.98 to 1.04 |

Greys were solved, colours were not. Red, green and blue together gave 1.69 times the light of white at a low signal and 0.95 times
at a high one. The backlight, which reacts to colour, was the first suspect; it turned out
[not to be the main cause](../how/what-did-not-work.md#blaming-the-backlight-for-colours-that-do-not-add-up). **An error that changes with the level and the colour cannot be taken
out by one matrix.** The next step made the backlight steady, so that at least one thing stopped changing.

## Second try: steady backlight, matrix and curves

[HDR Reference](hdr-modes.md#reference) lights all zones equally. The same white now reads the same at any size, within 0.5 %. The
price is a white of about 330 cd/m2 and a black of 0.37 instead of 0.

| Step | Greys | Colours |
|---|---|---|
| Matrix and curves, corrected from readings | 4.4 / 9.5 | 6.5 / 24.5 |
| Two of Dell's colour settings changed as well, and a better model of the monitor | 3.3 / 5.5 | 6.6 / 17.1 |
| Starting from the best tables the model could find, then corrected | **2.3 / 3.9** | **2.8 / 6.1** |

The two settings are the *six-colour* saturation stage, switched off, and the colour strength, lowered. They brought red + green +
blue from 1.61 to 1.26 times white: better, but still not 1.

The last row passes. It was still not good enough:

| What was left | Reading |
|---|---|
| Fully saturated P3 colours, ten patches, outside what the panel can show | 14.6 / 24.4, where 9.3 on average is possible |
| Highlights above 330 cd/m2 change colour | At a signal of 1,000, blue sky and skin turn **white**, and orange shifts towards another hue |
| More rounds of correction | Hardly helped. A matrix and curves had reached their limit |

### Why it could not go further

* **Dell's processing splits the picture into brightness and colour ahead of the matrix** and treats them differently (worked out from
  a fit to the readings). A matrix treats every colour by the same rule, so what helps one colour hurts another.
* **A curve sees one channel.** Above the peak each channel stops by itself. In a bright blue sky, red, green and blue all end up
  at the top, and that is white. Keeping the hue means looking at all three together.

## Why the 3D table

The chip has a [3D table](colour-table.md) that replaces each colour by another, on a grid of 17 x 17 x 17 points. Dell loads one that
changes nothing. It looks at the whole colour, which is just what was missing.

It was tried without risk first: the **computer** replaced each test colour the way a table would, and the monitor kept its matrix.
After one correction the colours read 0.8 / 2.6 on the same patches. (One bright grey was far off, because the matrix used for that
test was too weak.) So the panel was able to do it.

Then the monitor's own table had to be understood, because nothing documents it. A few [test tables](colour-table.md#what-the-tests-showed),
each changing one thing, showed what its three axes are and where in the picture path it sits. A wrong guess here would have
ruined the result. In a computer model with 900 P3 colours:

| | Average error, computed |
|---|---|
| Matrix and curves only | 8.3 |
| 3D table, each grid point set to its own best value | 3.7 |
| 3D table, points chosen so that colours *between* them come out right | 1.5 |

## Result

Measured with the tables now stored in the monitor. Under each table is a plain matrix; the fitted curves of the second try
are not used:

| | Reference | Reference zoned |
|---|---|---|
| Backlight | Steady | Local dimming |
| Patch size | 10 % | **25 %** |
| Greys | **0.8 / 1.1** | **1.9 / 5.4** |
| Colours the panel can show | **1.8 / 3.5** | **3.5 / 8.1** |
| Dark colours, below 4.5 cd/m2 | 2.9 / 7.4 | 6.4 / 16.8 |
| Highlights of 600 and 1,000 cd/m2, against the nearest the panel can show | 1.5 / 2.7 | not measured |
| Colours outside the panel | 12.3 / 34.2 | 10.5 / 14.3 |
| Black, cd/m2 | 0.38 | 0 |

The highlights keep their hue now and stop at the peak.

**Pleasing** has no table and no accuracy score. It has a matrix and a curve, because its aim is a bright, lively picture. White at a
signal of 100 went from x 0.304, y 0.305 to 0.312, 0.328, and highlights bend gently instead of stopping hard
([figures](hdr-modes.md#pleasing)).

**SDR** was not part of this work. An early try with a [separate tool](../tools/sdr-calibration.md) very probably made the
[calibration now in CAL1](calibration.md#the-cal1-preset). SDR colours add up, so a matrix and curves should be enough.

## The attempts one by one

The error after each attempt, in the order they were tried (measured, one unit). Each row is scored by the rule above, so
some differ from what the tool printed on the day. Rows in Reference zoned use 25 % patches.

![Reference: nineteen attempts. Greys average falls from about 21 as sold to 4.4 with the first matrix and curves and 0.8 at the end; colours from about 29 to 6.5 and 1.8. Changed Dell settings, curves adjusted ahead of a table and a refitted table with lifted black did not help.](images/calibration-journey.svg)

![Reference zoned: ten attempts, all with a 3D table. Greys average goes from 4.7 to 1.9 and colours from 5.7 to 3.5; one step that used readings from tables with lifted black was worse.](images/calibration-journey-zoned.svg)

**Reading the pictures:**

* Rows with different test colours are not patch for patch. Rows 17 and 18 of Reference are **the same table** read with
  other colours: greys 1.2 / 1.6, then 0.8 / 1.2. So a small step between two rows may be nothing.
* The last change in Reference helped only colours below 4.5 cd/m2 (4.3 / 15.5 to 2.9 / 7.4), which these scores leave out.
* Some tables lifted black: one read 5.4 cd/m2 instead of 0.37. A score without the darkest patches does not show that, so black has
  to be read by itself.
* In Reference zoned the result has a better average grey than row 9 and a worse worst one: one bright grey is just over the
  pass mark.
* The backlight model that decides which zoned colours the panel can show was fitted to the last readings of that mode.

**Not in the pictures**, because there is no score under the same rule:

| Attempt | What came of it |
|---|---|
| [Correct the tint only](#first-try-correct-the-tint-only) | Greys' tint solved, colours not |
| Test each of Dell's settings for how well colours add up | Lower colour strength helped; switching off the six-colour stage alone did not |
| Switch off Dell's brightness curve as well (computed, not run) | Worse |
| Reference zoned before a table | Read with white and a few colours only, not comparable |
| Let the computer do the table's work | Colours 0.8 / 2.6, corrected on the same patches: it showed what was possible |
| One run that lost a reply from the monitor | Stopped, readings dropped |
| Pleasing | No accuracy target: [HDR modes](hdr-modes.md#pleasing) |

The scores, with the run and date of each, are in `calibration/tables/journey.json`; `python -m tables.journey` draws the
pictures from it.

## What the table is good and bad at

| Good | Bad |
|---|---|
| Corrects each colour by itself | Only 17 steps per axis. Everything from 0.5 to 4 cd/m2 falls within about one and a half of them, so **dark colours stay the weakest part** |
| Keeps the hue of highlights above the peak | Cannot make colours the panel does not have |
| Sits ahead of the menu, so a bad table never hides the menu | Has to be measured for one mode. Each Reference mode has its own |
| One table corrects several of Dell's stages at once | Takes about 95 seconds to send over USB. After that it can be [stored in flash](stored-calibration.md) |

Limits that remain in **Reference zoned**:

* One bright grey is just over the goal: 820 cd/m2 reads 769.
* It fits 25 % patches. On 10 % patches white read 9 to 17 % too dark, measured with an earlier table close to this one and not
  repeated. No table can fix that, because the table does not know how large a bright area is.
* Dark, strong colours are off the most.

**Not known:** how well it holds for other sources than the Mac, across the screen, on another unit, or after months.

## If you want to do this on another monitor

1. **Measure first, with several patch sizes.** If the same white changes with its size, no calibration fits until the backlight is held
   steady.
2. **Check whether red, green and blue add up to white.** If they do, a matrix and curves are enough. If not, look for processing that
   can be switched off, then for a 3D table.
3. **Test the idea in the computer** before changing the monitor: replace the test colours instead of loading a table.
4. **Check with colours that were not used for the correction**, and look at black, dark colours and highlights separately. An average
   hides them.
