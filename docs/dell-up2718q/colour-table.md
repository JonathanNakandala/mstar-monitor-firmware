# The 3D colour table

A colour on a screen is three numbers: how much red, green and blue. A **3D colour table** takes all three together and
answers with three new ones. The Dell UP2718Q's chip has such a table. Dell loads it with values that change nothing.
This project loads it with a correction measured with a colorimeter.

"3D" means the three numbers, used as the three directions of a cube. It has nothing to do with 3D pictures.

## What it can do that a matrix and curves cannot

A [matrix and curves](../chip/colour-basics.md) apply the same rule to every colour. A curve sees one channel; a matrix
mixes the three in fixed shares. A table can treat one colour differently from all others.

Take a bright blue sky that asks for 200, 400 and 600 cd/m2 of red, green and blue, on a screen that gives 330 at most
per channel.

| What handles it | Red, green, blue sent on | Result |
|---|---|---|
| A curve for each channel, each stopping at 330 | 200, 330, 330 | The balance changed: the sky turns paler and greener |
| A table | 110, 220, 330 | The same balance, less light: still the same blue |

A table cannot list every colour, so it lists a **grid** of them: 17 steps for each of the three numbers, 4,913 points.
A colour between grid points gets a blend of the outputs around it.

## What Dell does at stock

**Dell's table changes nothing.** Each grid point answers with itself, to within 1 part in 65,536.

| Question | Answer | How it is known |
|---|---|---|
| Where the values come from | A fixed table stored in Dell's program. When the monitor loads its HDR data, it hands that table to the chip | Code: the table was read from the program of the Dell update file (M2T102) |
| When it is loaded | With the other HDR data: Smart HDR Normal and Vivid, on an HDR signal | Code; the emulator sees the same values in both |
| When it is not | SDR, in every preset, CAL1 and CAL2 included | Code, emulator |
| Is the stage running in HDR? | Yes: a changed table shows on the screen | Seen |

So Dell corrects no colour with this table. At stock, colour is corrected elsewhere, mainly by these
([side by side](picture-pipelines.md#side-by-side)):

| Mode | What corrects colour | Where it comes from |
|---|---|---|
| HDR Normal | A colour matrix and a final table | Measured at the factory for each unit, kept in the [settings memory](eeprom.md) |
| HDR Vivid | A colour matrix and a final table | The matrix is worked out from what the source reports; the final table is from the factory |
| SDR CAL1, CAL2 | Curves, matrix and final table | The stored [calibration slot](calibration.md#the-cal1-preset) |

What that gives when measured is under [the comparison](#a-computed-table-measured).

## How it works

| Property | Value | How it is known |
|---|---|---|
| Grid | 17 x 17 x 17 points | Code |
| The three axes | Brightness (Y), blue difference (Cb), red difference (Cr), with the BT.601 weights. Not red, green, blue | Seen: [test tables](#what-the-tests-showed) |
| Range of the stored numbers | Y: 16 to 235, Cb and Cr: 16 to 240 with 128 in the middle, all times 256 | Code |
| Size of a value | 16 bits for each of the three. How many the hardware uses is not known | Code |
| Order in memory | Eight banks, chosen by whether each of the three grid indexes is odd or even. Inside a bank the first axis changes slowest (a few points at the edge are out of order). With padding 4,944 entries | Code |
| Size | 29,664 bytes as 16-bit words | Code |
| How it reaches the chip | The program writes the table into a list in memory, which the chip then fetches by itself | Code |
| What switches it on | No separate switch for the stage was found. A bit of the HDR block decides whether the table is loaded | Inferred |
| Between grid points | Not known. Straight-line blending is assumed and works well enough | Inferred |
| Where it sits | After the HDR tone curve, before the colour matrix and the menu | Inferred from a fit; the menu part is seen |

Eight banks mean that the eight grid points around any colour are each in a different bank, so the chip can read all of
them at once (inferred).

The custom firmware does not write the chip itself. It gives stock's own loading code another table to load.

## What the tests showed

The custom menu has built-in test tables that each change one thing. All of this was **seen on the monitor**, in stock HDR
with a steady backlight.

| Test table | Change | What happened | So |
|---|---|---|---|
| 1 | First value x 0.8 | White gave half the light; colours kept their hue | The first value is **brightness** (Y) |
| 2 | Second value x 0.8 around the middle | Greys unchanged; blue lost most | The second is the **blue colour difference** (Cb) |
| 3 | Third value x 0.8 around the middle | Greys unchanged; red lost most | The third is the **red colour difference** (Cr) |
| 4 | A step down in brightness above the middle | Every bright grey dropped by the same amount *in PQ signal*, whatever the light it lost | For greys the table's scale is close to PQ. [Where it sits](#where-the-table-sits) says why |

* The table takes effect in stock HDR Normal; the test rows apply only while the menu's HDR row is Stock.
* **The menu is added after the table**: test table 1 darkens the picture and not the monitor's own menu. A wrong table
  therefore cannot hide the menu that turns it off.

## Where the table sits

Two more tables were sent, each with narrow dips at a few grid levels only. The colours at which a dip shows tell where the
table looks them up. With 74 and 36 patches (seen; the rule is a fit to them):

1. The light of each channel is coded by a power of 1/2.2.
2. Its brightness is taken with the **BT.601 weights**, although the signal is BT.2020.
3. Stock's tone curve is looked up on that brightness, and all three channels are scaled alike.
4. The table is looked up with the Y, Cb and Cr of the result.

For greys, the tone curve and the coding together come close to a PQ scale, which is what test 4 shows. With this rule
the model of the monitor predicts runs it was not fitted to within 2.1 on average (delta E ITP, computed).

### The panel's own primaries

What the panel can show at all sets the limit for any table. Read in HDR by shutting two of the three final tables, which
leaves one panel colour alone (seen, one unit), as x, y:

| Red | Green | Blue |
|---|---|---|
| 0.6757, 0.3171 | 0.2065, 0.7155 | 0.1433, 0.063 |

They are the same at five levels, and two channels together give the sum of the two alone within 0.3 %.
Drawn against sRGB, Display P3 and BT.2020: [colour ranges](../chip/colour-basics.md#colour-ranges).

## What this project loads instead

Each of the two Reference modes has its own set of data. It **replaces** Dell's factory matrix and final table, which do
not add to it:

| Part | In the stored calibration |
|---|---|
| 3D table | Worked out from readings. It does the correcting |
| Colour matrix | A plain one, worked out from the panel's primaries |
| Curves and final tables | Change nothing |
| Two switches | Six-colour block off, colour strength 35 |

The table is built by `calibration/tables/` from the readings stored beside it: a model of the monitor predicts what each
input would look like, the readings correct the model, and a solver picks the grid points so that colours **between**
them also come out right. Its lowest brightness level stays as Dell has it, because computed values there lifted and
tinted black. More: [how the tables were made](../tools/calibration-tools.md#the-3d-tables),
[how the calibration was reached](calibration-story.md), [stored in flash](stored-calibration.md). You can
[rebuild it without a monitor](../tools/colour-without-a-monitor.md).

For a grey, the table acts as a curve. Above the panel's peak it stops rising.

![Line chart. Dell's table is a straight line from 0 to 100 %. The Reference table runs below it for dark greys, above it in the middle, and stays near 75 % at the top. The zoned table lies close to or below Dell's line and also flattens at the top.](images/colour-table-greys.svg)

For colours, most grid points move by up to about one and a half grid steps. This is one brightness level of the grid:

![A grid of 17 by 17 points, blue difference across and red difference up. Arrows in the middle area show where the calibrated table sends each point; most point away from the centre, and they are longest towards the lower left and at the right edge.](images/colour-table-slice.svg)

Arrows that point away from the centre make colours stronger; the grey point in the middle hardly moves.

## A computed table, measured

Average / worst [delta E ITP](../glossary.md), lower is better; about 1 is just visible. One unit, patches of 10 % of the
screen, the same meter and the same formula. Every row is scored by one rule: greys and colours of 4.5 cd/m2 and more that
the panel can show.

| Set-up | Greys | Colours | Readings (greys, colours) | Black, cd/m2 |
|---|---|---|---|---|
| Dell's HDR Normal | 21 / 29 | 29 / 67 | 5, 19 | not listed |
| Reference mode before calibration (steady backlight, factory matrix and final table) | 24 / 48 | 32 / 63 | 5, 19 | not listed |
| Reference, matrix and curves, no table | 2.3 / 3.9 | 2.8 / 6.1 | 6, 37 | 0.37 |
| **Reference, matrix and 3D table** | **0.8 / 1.1** | **1.8 / 3.5** | 5, 27 | 0.38 |

![Bar chart of the same four set-ups. The first two have average errors above 20; the two calibrated ones are below 3, with the 3D table lowest.](images/colour-stages.svg)

**What can be compared, and what cannot:**

* The first two rows read the same colours. The last two read other ones, so the rows are not patch for patch. The first
  two were read a day or two before the others.
* Other pages give Dell's HDR Normal as 17 / 29 and 36 / 84. Those count every test colour, also dark ones and
  [colours the panel cannot show](calibration.md#limits). The rows here are scored from the saved readings by the
  calibrated rows' rule. The readings of the first two rows are in
  `calibration/tables/readings/hdr-modes.json`; those of the third are not in the repository.
* The rows without and with the table are two different set-ups, not one added on the other. The table does not sit on
  top of the fitted curves.

**Most of the improvement does not need the table.** A matrix and curves, with the steady backlight and the two switches,
take the average from over 20 to under 3. The table does the last part: greys from 2.3 to 0.8, colours from 2.8 to 1.8,
and the worst colour from 6.1 to 3.5. The Reference mode by itself, without correction data, is no better than stock.

Without any correction, colours land far from where they were asked. With the table they land close:

![Two u'v' colour charts. Left, nothing corrected: long lines join each asked colour to the colour read. Right, matrix and 3D table: almost every dot sits inside its ring.](images/colour-chromaticity.svg)

The left chart is from readings with a neutral matrix, curves and final tables, so that the panel's own colours show.
Saturated targets the panel cannot show (squares) stay off in both.

Dark colours stay the weakest, because only a few grid steps cover them:

![Scatter chart of error against asked brightness, from 0.6 to 1,000 cd/m2. Errors above 4 occur almost only below 3 cd/m2; brighter greys and colours are mostly between 0.5 and 3.5.](images/colour-error-by-brightness.svg)

More from the same runs (seen, one unit, with colours the table was not built from):

* **Black is read every time.** 0.38 cd/m2 with the table, 0.37 without: test colours that stop at about 0.4 cd/m2 do not
  show a lifted black.
* A grey of 0.7 cd/m2 is very slightly green-yellow.
* **Dark signals are looked up lower in the table than the rule says.** 20 dark patches read through tables that dip at
  single brightness planes showed it, and the table allows for it. On 27 dark colours the error is 2.9 on average, 7.4
  at worst.
* [Reference zoned](hdr-modes.md#reference-zoned) has a table of its own, because local dimming changes the light.
* Highlights of 600 and 1,000 cd/m2 in sky blue, skin and orange kept their hue and stopped at the panel's peak.
* Sending the table took about 95 seconds.
* It is held in working memory and lost at power-off. It can be [stored in flash](stored-calibration.md).

## Open questions

| Question | State |
|---|---|
| How does it blend between grid points? How many bits does it use? | Unknown. Straight-line blending was assumed and works well enough |
| Does it work in SDR? | Not tried. Stock does not load it there, and [SDR does not need it](calibration.md#correcting-sdr) |
| Can Pleasing have one? | Not in the installed build |
| Would the table do better on top of fitted curves? | Not measured through to a result |
