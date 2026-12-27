# Overdrive

Overdrive is how a monitor hurries its pixels. A table in the firmware says how hard to push for each change of level. The
Dell UP2718Q loads such a table into the chip at start (code, emulator), and nearly every other firmware read here carries
the same one. **None of it was measured on a panel.**

## What it is

An LCD pixel takes several milliseconds to turn from one level to another, so moving edges smear. Overdrive asks for more
than is wanted, for one frame: to go from black to mid grey it drives a level above mid grey, and the pixel arrives sooner.
Too little leaves the smear. Too much overshoots, which shows as a bright or dark fringe behind moving things.

To know the change, something has to remember the last picture. On these chips the scaler does it: it keeps the previous
frame in memory and looks up each pixel's old and new level in the table (code).

## How the table is built

* **Two directions.** One side is the level in the previous frame, the other the level in the new one. The entry is the level
  to drive now.
* **33 by 32 points.** One step is 8 levels of the 256. The old level has points from 0 to 255; the new level from 0 to 248.
  The column for 255 is not stored, and the chip probably treats full white as fixed (inferred).
* **Between the points** the hardware probably blends the four nearest entries (inferred, from how the table is split in the
  chip's memory).
* **No change, no push.** Where old and new are equal, the Dell's entry is that level (code).
* **A strength.** A separate number says how much of the push to apply. The firmware changes this number, not the table.

## What the Dell's table does

![Two heat maps of the overdrive tables, Dell and Samsung. Rising changes are blue, falling changes red, and the strongest
pushes are upward from black and downward from white. The Samsung map has more of the darker colours.](images/overdrive-map.png)

Read it as: find the old level at the side and the new level along the bottom. The pale diagonal is "nothing changes". Above
it pixels get brighter and are driven higher still; below it they get darker and are driven lower. Samsung's is stronger
nearly everywhere.

![Three line charts of drive minus target, for changes starting at black, mid grey and white. From black the push peaks near
plus 73 for the Dell and plus 88 for the Samsung; from white it falls to about minus 110 and minus 125.](images/overdrive-lines.png)

The straight sloping parts are where the drive cannot go further: it is already 0 or 255, so those changes stay slow.

At full strength, in steps of 0 to 255 (computed from each file's table):

| | Dell UP2718Q | Samsung Odyssey G5 |
|---|---|---|
| Average push, getting brighter | +25 | +35 |
| Largest push up | +73 | +88 |
| Average push, getting darker | -30 | -41 |
| Largest push down | -110 | -125 |
| Brighter changes already at 255 | 95 of 496 | 153 of 496 |

A stronger table does not mean a stronger result: the strength number scales it, and Samsung's was not looked at.

## Which monitors share it

Compared byte for byte (code). The strength values come from reading each firmware; most were not looked at.

<!-- begin generated: overdrive-monitors -->

| Monitor | Overdrive table | Strength values the firmware uses |
| --- | --- | --- |
| Dell UP2718Q | the Dell's, which the rest are compared with | 3 (Normal) or 20 (Fast) (code) |
| Dell UP3218K | same as the Dell UP2718Q | Not looked at |
| KTC M27P20P | same as the Dell UP2718Q | 0, 22, 42 or 63, by menu level (code) |
| Cooler Master GP27U | same as the Dell UP2718Q | 0, 12, 25 or 56 by mode, or a percentage up to 63 (code) |
| Dough Spectrum One, ES07D03 | same as the Dell UP2718Q | A value limited to 0 to 63 (inferred) |
| Dough Spectrum One, ES07D02 | same as the Dell UP2718Q | Not looked at |
| LG 28MQ780 | same as the Dell UP2718Q | One byte is written; where it comes from is not traced |
| LG 27GP950 | same as the Dell UP2718Q | Not looked at |
| LG 27GL850 | same as the Dell UP2718Q | Not looked at |
| HP U28 4K HDR | same as the Dell UP2718Q | Not looked at |
| Samsung Odyssey G5 | **its own** | Not looked at |
| Dell S718QL (projector) | same as the Dell UP2718Q | Not looked at |

<!-- end generated: overdrive-monitors -->

One table in nearly every file, for panels of different makes, sizes and refresh rates, suggests that it is the chip maker's
default and that few makers tuned it (inferred). The Dough files hold it twice.

## Is it used?

| Monitor | What is known |
|---|---|
| Dell UP2718Q | Loaded once at start. Response Time picks strength 3 (Normal) or 20 (Fast) (code, emulator). After some signal changes overdrive is off when Normal is chosen (code). See [Latency](latency.md#response-time) |
| LG 28MQ780 | The same chip settings are written (code) |
| KTC M27P20P, Cooler Master GP27U, Dough | The firmware has several strength values or menu levels (code; which menu names them is inferred) |
| The others | The table is in the file. Whether it is loaded was not looked at |

The full scale of the strength is probably about 64, so Fast would apply about a third of Dell's table and Normal about a
twentieth (inferred).

## What the panel might do besides

A panel has a controller of its own between the scaler and the glass, and many apply overdrive there too. **Whether the
Dell's does is not known**: the controller was not identified. If it does, the table here is a second correction on top, and
its numbers are not the whole drive.

## Limits

* **One table for everything.** The Dell has no second table for HDR, another refresh rate or temperature, and nothing reloads
  it when the timing changes (code). A cold panel is slower, and nothing compensates.
* **Not measured.** How fast the pixels are, and where they overshoot, is unknown. A [public
  review](https://tftcentral.co.uk/reviews/dell_up2718q.htm) reports about 13 ms with Normal and 10 ms with Fast.
* **Not emulated.** The [emulator](../tools/emulator-coverage.md) keeps what is written to these registers and does no more.
* **Not changed.** No different table or strength was tried on a monitor:
  [open question](../open-questions/backlight-and-panels.md#overdrive-for-your-panel).

## Look at yours

```sh
poetry run mstarfw tables extract FILE --out overdrive --only overdrive_grid     # the table as CSV and JSON
poetry run mstarfw tables compare FILE1 FILE2                                    # which tables differ
poetry run python scripts/gen_overdrive_charts.py --dell FILE1 --other FILE2 --out charts
```

The last command draws the two pictures above from your own files. For a monitor other than the Dell add `--dell-name` and `--other-name`.
More on the first two: [Picture tables](../tools/picture-tables.md). [Other pictures for your monitor](../tools/draw-for-your-monitor.md).
