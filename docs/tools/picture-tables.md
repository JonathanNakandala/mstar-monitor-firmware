# Looking at a firmware's picture tables

A monitor's firmware holds the number tables that shape its picture: gamma curves, HDR curves, colour matrices, backlight curves and
overdrive. The [firmware tool](firmware-tool.md) finds them in the file of **any** MStar monitor of this kind and saves them
for other programs. You need only the firmware file, no monitor. The outputs below are real, shortened.

> Exported tables are the maker's data: [keep them to yourself](../safety.md#what-not-to-share). Nothing here changes a file.

## List them

```sh
poetry run mstarfw tables list FILE
```

For the KTC M27P20P (2.0.3A):

```text
id                                    offset   address type shape     found by    confidence
gamma_2.2                           0x152f50  0x356750 u16  256       anchored    exact
rom_csc_709_limited                 0x154966  0x358166 s16  3x3       signature   exact
overdrive_grid                      0x190968  0x394168 u8   33x32     signature   exact
  not found: preset_matrix_standard: ... was not found; Dell-only layout
```

| Names that begin with | What they are |
|---|---|
| `gamma_`, `degamma_` | Curves for SDR, and their reverse |
| `pq_`, `nits_to_pq` | The HDR10 curve ([PQ](../glossary.md)), stored in pieces |
| `tone_hlg`, `tone_log100`, `tone_log316` | HLG and two logarithmic camera curves |
| `rom_csc_`, `ycc_set_` | Matrices that turn video colour (YCbCr) into red, green, blue |
| `gamut_` | Corner points of colour spaces. `gamut_panel` describes the panel as the firmware sees it |
| `fald_` | From zone brightness to backlight level, for monitors with [zones](../chip/backlight.md) |
| `overdrive_grid` | How hard to push a pixel, by its old and new value |
| `preset_matrix_`, `six_axis_` | Dell's picture presets |
| `ln1p`, `exp`, `log_table` and others | Helpers for calculations |

**Confidence.** `exact`: the numbers match a known formula or a known pattern. `likely`: found from its place beside such a table.
`ambiguous`: could be something else, so check before you use it.

**"Not found" is not "not there".** The tool looks for about 90 tables in the forms seen so far. A monitor can store one in another form, or
calculate it while running. The tool reports the Dell's [3D table](../dell-up2718q/colour-table.md#what-dell-does-at-stock)
as built while running: the list sent to the chip is, but its values are stored in the program. The other way round, a
table in the file may never be used. How many were found in which firmware: [What works on which monitor](../support.md#the-firmware-tool-by-firmware).

## Save them

```sh
poetry run mstarfw tables extract FILE --out out/tables
```

```text
wrote 142 files for 68 tables to out/tables; 22 not found, 0 skipped
```

Each table becomes a `.csv` for a spreadsheet and a `.json` with its place in the file. Curves also show the ideal value beside the
stored one:

```text
index,input_fraction,raw_u16,value_fraction_of_full_scale,reference_value
1,0.00392156863,12,0.000183823529412,5.07705190066e-06
2,0.00784313725,25,0.000382965686275,2.33280046661e-05
```

`references/` holds the standard curves (PQ, HLG, BT.709) for comparison. `--only gamma_2.2` takes one table, `--format` also
writes `cube` and `npy`.

## Export for colour programs

```sh
poetry run mstarfw picture export FILE -f html -f cube -f icc -f clf --out-dir out/pictures
```

For the Dell UP2718Q this wrote, together with `-f json`, 102 files for 79 tables:

| Format | Files | Holds | For |
|---|---|---|---|
| `html` | 1 | A report with drawings of the tables | **Begin here**: open it in a browser |
| `cube` | 34 | Curves | Video and photo programs |
| `clf` | 62 | Curves and matrices | Programs that read the Common LUT Format |
| `icc` | 4 | A colour space's corner points with one gamma curve | Colour management |
| `json` | 1 | Everything, overdrive too | Your own scripts |

* `--mode reliable` leaves out the `ambiguous` ones. `--only` picks tables by name.
* **The ICC file is not a calibration.** It says what the firmware's numbers say. To know what your screen shows,
  [measure it](calibration-tools.md).

## Compare two monitors

```sh
poetry run mstarfw tables compare FILE_A FILE_B
```

Dell UP2718Q against KTC M27P20P:

```text
in both: 61 tables (59 identical, 0 scaled, 2 different, 0 shape differs)
  fald_vivid_output                different  max 0.5216 mean 0.3004
  fald_normal_output               different  max 0.9882 mean 0.5049
only in A: small_table, gamut_panel, dlc16_lift, select_table_set0_r, ...
only in B: gamma_1.8, gamma_2.0, gamma_extra1, degamma_1.8, degamma_2.0, ...
```

| Pair | In both | Identical | Different |
|---|---|---|---|
| Dell UP2718Q, KTC M27P20P | 61 | 59 | Both backlight curves |
| KTC M27P20P, LG 28MQ780 | 62 | 60 | Both backlight curves |
| KTC M27P20P, Samsung Odyssey G5 | 62 | 59 | Both backlight curves, overdrive |

So nearly everything comes from the chip maker's common software (inferred), and a difference is worth a look: it
may be something this monitor's maker chose. Nothing in the files proves that, for the backlight curves either. Tables that are the same everywhere may be samples that the monitor does not use. The overdrive grid is shared but used:
the Dell loads it at start ([Overdrive](../chip/overdrive.md)).

## Compare several in one report

`simulators/picture-viewer` draws the tables of
up to eight firmwares over each other. `FILE_A` and the others are your own firmware files:

```sh
simulators/picture-viewer/bin/picture-viewer build -f FILE_A FILE_B FILE_C --label Dell KTC "Cooler Master" --out out/compare.html
```

```text
wrote out/compare.html (456761 bytes) for 3 firmware(s)
```

Open the file in a browser. It needs no network. "What differs" comes first; for these three it begins:

```text
[C] 86 tables across 3 firmwares: 59 identical in every firmware, 2 present everywhere but different, 25 missing from at least one firmware.
[U] fald_vivid_output reads differently (largest difference 0.5216): {Dell}; {KTC, Cooler Master}; the finder confidence is
    ambiguous, so this is not established as a real difference between the firmwares.
```

`[C]` is certain, `[I]` is inferred, `[U]` is not known. Below it are the curves with their distance from the nearest standard curve, the colour
triangles, the matrices and the overdrive grid.

No firmware at hand? `simulators/picture-viewer/examples/sample_report.html` compares three made-up monitors.

| Works | Does not |
|---|---|
| Any file `mstarfw tables list` can read. Run on the Dell UP2718Q, KTC M27P20P and Cooler Master GP27U | Say what the screen shows: it compares stored numbers |
| `export` writes the tables of several firmwares at once, `validate` checks a table file | 3D colour tables |

## Colour ranges of a panel

`mstarfw gamut` compares a panel's red, green and blue with sRGB, Display P3, Adobe RGB and BT.2020 and draws the
[two diagrams](../chip/colour-basics.md#colour-ranges). It needs no monitor and no firmware file. This is how the
published pictures are made, from the Dell UP2718Q's measured primaries:

```sh
poetry run mstarfw gamut --red 0.6757,0.3171 --green 0.2065,0.7155 --blue 0.1433,0.063 \
    --label "Dell UP2718Q, measured" --out-dir out/gamut
```

```text
standard       covered u'v'  covered xy  area ratio u'v'  area ratio xy
sRGB / BT.709  99.1          99.8        130.4            147.9
Display P3     95.3          94.8        103.9            109.0
Adobe RGB      99.2          99.8        111.8            109.6
BT.2020        75.7          78.2        75.7             78.2
```

It writes `chromaticity.svg` and `white-points.svg`, and does not replace files that exist.

| The primaries come from | Option | What they are |
|---|---|---|
| Typed values | `--red`, `--green`, `--blue`, as CIE 1931 x,y; `--white` is optional | Whatever was measured or read from a data sheet |
| An EDID file | `--edid FILE.bin` | What the monitor reports about itself, in steps of 1/1024. Only these bytes of the file are used |
| A firmware file | `--firmware FILE` | What the program assumes (`gamut_panel`). Found in the Dell UP2718Q's program; not in the KTC M27P20P or Cooler Master GP27U |

White does not change the coverage. It is marked in the pictures when given or read. `--diagram white` draws the white
picture without any panel.

## Going on

| You want to | Read |
|---|---|
| Know what the chip does with the tables | [Colour and HDR blocks](../chip/colour.md), [Picture pipelines](../dell-up2718q/picture-pipelines.md) |
| See them drawn | [Colour matrices](../chip/colour-matrices.md), [Tone curves](../chip/tone-curves.md), [Overdrive](../chip/overdrive.md) |
| See what the program loads while it runs | [Emulator](emulator.md) |
| Change one in a copy | [A first patch](first-patch.md) |
