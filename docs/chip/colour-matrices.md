# Colour matrices in pictures

A colour matrix is nine numbers. Each output channel is a fixed mix of the three inputs, worked on amounts of light. Its
main use is to show a signal's colours on a panel whose red, green and blue are other shades. Where it sits among the
other steps: [Colour correction basics](colour-basics.md).

## What it does

The orange pixel of the [worked example](colour-basics.md#a-worked-example) is sRGB 230, 120, 40, on a panel with the
red, green and blue of Display P3.

| | Red | Green | Blue |
|---|---|---|---|
| Amounts of light the signal asks for, in sRGB shades | 0.797 | 0.190 | 0.017 |
| Amounts of the panel's own shades that give the same colour | 0.689 | 0.210 | 0.043 |

Sending the first row straight to the panel gives a deeper, redder orange. The matrix turns it into the second row. The
chart does the same for more colours (computed).

![Chart of colour positions with two triangles, the Display P3 one around the smaller sRGB one. Nine colours each move from a ring, where the panel would show them without a matrix, to a dot on or inside the sRGB triangle. The orange of the example moves from between red and yellow towards yellow. White and greys do not move.](images/matrix-moves.svg)

* **Greys stay put** because each row of this matrix adds up to 1: equal amounts in give the same equal amounts out.
* The corners of sRGB move furthest. Blue does not move, because P3 and sRGB share it.
* Every target is inside the panel's triangle, so every colour can be reached.

### Reading the pictures

* A point's **place is its colour** without its brightness. The axes are CIE 1976 u' and v'; equal distances are roughly
  equally visible. A dark and a light grey are the same point.
* A **triangle** joins a red, green and blue. Mixing them with amounts of zero or more gives only colours inside it.
* A **ring** is where a colour starts, a **dot** where it ends.
* The dots are painted with your screen's colours, to tell them apart. They are not the colours themselves.

## Matrices in firmware files

The [firmware tool](../tools/picture-tables.md) finds number tables in a firmware file. Run on the MStar scaler files at
hand, one or more versions for each monitor (read from the files):

| Monitor | Picture preset matrices | Matrices that decode video colour | Corner points of the panel |
|---|---|---|---|
| Dell UP2718Q | Standard, Game, Movie | Both kinds | Found |
| Dell UP3218K | Not found | ROM kind | Not found |
| Dell U2718Q | Not found | ROM kind | Found |
| Dell S718QL | Not found | 6 of the ROM kind, which is which is a guess | Found |
| LG 28MQ780 | Not found | Both kinds | Found |
| Samsung Odyssey G5 | Not found | Both kinds | Found |
| Cooler Master GP27U, KTC M27P20P, HP U28, Dough Spectrum One | Not found | Both kinds | Not found |

"Not found" means that the tool did not find the table in the form it knows, not that the monitor has none.

**Decoding matrices** (`rom_csc_`, `ycc_set_`) turn brightness and two colour differences (YCbCr) back into red, green
and blue, or the other way. They do not change the gamut. Both kinds hold the same values in every file that has them,
apart from the S718QL's. The `ycc_set_` values are the standard BT.601, BT.709 and BT.2020 conversions to within
rounding, plus, in most monitors, a plain gain for limited range.

### Dell's preset matrices

The UP2718Q file holds a small matrix for three picture presets. Standard's changes nothing. Game and Movie nudge
colours and leave greys almost exactly alone (computed from the file):

![Two charts, Game and Movie, with arrows drawn three times longer than true. In Game, orange, yellow and cyan move, red, green and blue stay. In Movie hardly anything moves. Greys do not move in either.](images/matrix-presets.svg)

What the monitor shows changes more than that (measured, 14 colours in each preset):

![Two charts of colours read in Standard and in Game or Movie. In Game, mixed colours such as orange, skin and dull red move towards the middle, while pure red, green and blue stay in place. In Movie the same happens and everything, white included, also shifts towards blue.](images/matrix-presets-measured.svg)

* **The presets work on signal values, not on amounts of light.** A matrix on signal values predicts the readings to 0.013 of
  full scale on average, one on light only to about 0.10. In Game, red alone gives 56 % of Standard's red; with full green and
  blue added, the red part is back at 100 %.
* **They also lower the colour strength.** After taking out the stored matrix, a pull towards grey is left, about the same in
  both presets. Which stage does it is not known; their six-colour settings differ from the other presets' (code).
* **Pure red, green and blue keep their shade and get darker**, because the panel cannot be pushed outside its own three colours.
* **Movie's white is bluish**, close to the 9300 K setting, and a quarter darker than Standard's.

### What the files say the panel is

Some files hold the red, green, blue and white points of a panel. With those and the signal's points, the matrix follows
by calculation. The charts show that textbook calculation for an sRGB signal (computed here). It is not a matrix taken
from the files. How a program uses its record was not checked here; the tool describes the Dell's as the target of an HDR
gamut matrix.

![Four charts, one for each distinct panel record: Dell UP2718Q, Dell U2718Q, Dell S718QL, and one shared by the LG 28MQ780 and Samsung G5. The first and the last describe panels much wider than sRGB, the U2718Q one close to sRGB, and the S718QL one that falls short of sRGB red, where the dot stops at the triangle's edge.](images/matrix-panels.svg)

A record is a number in a file, not a measurement. The UP2718Q's puts the green corner clearly inside the one
[read from the monitor](../dell-up2718q/colour-table.md#the-panels-own-primaries). The tool rates all these records
as likely, not exact.

## Stock and calibrated, on the Dell UP2718Q

| Mode | Colour matrix |
|---|---|
| Stock SDR Standard | The matrix stage is off |
| Stock HDR Normal | From the factory, different for each unit. It is not shown here |
| Stock HDR Vivid | Worked out by the monitor from what the source reports |
| HDR Reference and Reference zoned, [calibrated](../dell-up2718q/calibration.md) | A plain one, worked out from the panel's primaries, under a 3D table |

How the stages fit together: [Picture pipelines](../dell-up2718q/picture-pipelines.md) (partly inferred).

The loaded matrices below are worked out again by the same code as the calibration (`calibration/tables/`), from the
stored model of the panel. They were not read back from a monitor. Its primaries differ a little from the
[single readings](../dell-up2718q/colour-table.md#the-panels-own-primaries).

![Four 3 by 3 grids of numbers with row sums. The textbook BT.2020 to P3 matrix has rows adding to 1. The one from the panel readings is closer to doing nothing, with rows adding to 1.00, 0.95 and 0.95. The two loaded matrices have much larger diagonals and more negative entries, with rows adding to about 1.3 and 1.7.](images/matrix-reference.svg)

Three things are in the loaded matrix:

| Part | What it does | Why |
|---|---|---|
| The panel's primaries | Mixes a little so that BT.2020 numbers give BT.2020 colours, as far as the panel reaches | The plain job of a matrix |
| Unequal row sums | Sends a little less green and blue for a grey | The panel's own white is bluer than standard white (D65), so the matrix sets white too |
| Gain 1.35 or 1.8, saturation 1.3 | Makes everything larger and pushes colours away from grey | Stock's colour strength is held at 35 of 50, which takes colour away ahead of the matrix (inferred from the model); the 3D table in front is worked out with this matrix in place |

![Chart with the panel's triangle inside the BT.2020 triangle. Eight colours move from rings, where the panel would show the BT.2020 numbers as they are, out to dots, after the plain matrix. Small squares, the loaded matrix taken alone, lie further out still, several on the panel's edge. White does not move.](images/matrix-reference-colours.svg)

The squares are not what reaches the screen: the stages ahead of the matrix have already weakened the colours, and the
[3D table](../dell-up2718q/colour-table.md) corrects the rest. What the whole chain gives, measured:
[Calibration](../dell-up2718q/calibration.md).

## What a matrix cannot do

| It cannot | Because | What can |
|---|---|---|
| Change one colour and leave the others | The same nine numbers act on every colour | A 3D table |
| Bend a brightness curve | It only adds fixed shares | Curves |
| Work on signal values | Mixing shades is right only on amounts of light | A de-gamma curve before it |
| Show a colour outside the panel's triangle | It would need a negative amount of light, which is cut to zero | Nothing |
| Add light | An amount above full is cut off, which shifts the colour | Nothing; a tone curve can make room first |
| Undo processing ahead of it that mixes brightness and colour | The error differs from colour to colour | A 3D table |

## Draw the pictures yourself

```sh
poetry run python scripts/gen_matrix_charts.py --out out/matrix
poetry run python scripts/gen_matrix_charts.py FILE_A FILE_B --label "Monitor A" "Monitor B" --out out/matrix
```

`--label` names the sources, in the same order. The script needs the calibration extra
(`poetry install --with calibration`). The first command draws the pictures that need no firmware. A source can be your
own firmware file, or a folder written by `mstarfw tables extract`. A preset picture is drawn from the first source that
has preset matrices; a source without a table is named as not found. The tables are the maker's data:
[keep them to yourself](../safety.md#what-not-to-share).
[Other pictures for your monitor](../tools/draw-for-your-monitor.md).
