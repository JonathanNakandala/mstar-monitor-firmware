# Draw these for your monitor

Many pictures on these pages show one Dell UP2718Q. The same programs draw most of them for other monitors.

Run the commands from the repository folder, after [Setting up](../setup.md). Scripts and maps also need
`poetry install --with calibration`. Pictures go to `out/`, which git ignores. Nothing here sends anything to a monitor.

| Picture | Works with | You need | Command |
|---|---|---|---|
| [Which colours are off](../dell-up2718q/calibration.md#which-colours-are-off) | **Any monitor**, whatever its chip | A colorimeter. A Mac, or another program that shows and reads colours | [Step by step](measure-your-monitor.md) |
| [Colour range](../chip/colour-basics.md#colour-ranges) against sRGB, P3 and BT.2020 | **Any monitor** | Its [EDID](../start-with-your-monitor.md#a-monitor-but-no-firmware-file), or red, green and blue as x,y | [1](#1-colour-range) |
| [What is where in the file](../architecture/file-format.md#files-compared) | Files with an MStar layout | A firmware file | [2](#2-map-of-a-firmware-file) |
| [Matrices of presets, the panel's corners](../chip/colour-matrices.md) | Files in which these tables are found: see below | A firmware file | [3](#3-colour-matrices) |
| [Overdrive](../chip/overdrive.md) | Files with the overdrive table | Two firmware files | [4](#4-overdrive) |
| [Which tables are the same](../monitors/compared.md) | Files whose tables can be read | Two or more firmware files | [5](#5-tables-that-files-share) |
| [Tone and brightness curves](../chip/tone-curves.md) | Made for the Dell; three of its eight pictures can come from another file | A firmware file | [6](#6-tone-curves) |

**Tried** with one update file each: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung Odyssey G5, HP U28 and Dough Spectrum One. All six
gave pictures 4 and 6, but the preset matrices were found in the Dell only and the panel's corners in the Dell and Samsung only. The
update file of the LG 28MQ780 was refused: it is not a plain flash image.

## 1. Colour range

```sh
poetry run mstarfw gamut --edid EDID.bin --label "My monitor" --out-dir out/gamut
poetry run mstarfw gamut --red 0.68,0.32 --green 0.265,0.69 --blue 0.15,0.06 --label "My monitor" --out-dir out/gamut-typed
```

An EDID holds what the monitor says about itself, which can be wrong. [More ways, and what the numbers mean](picture-tables.md#colour-ranges-of-a-panel).

## 2. Map of a firmware file

```sh
poetry run mstarfw map FILE --svg out/map.svg
```

[What it shows](inspecting.md#a-picture-of-the-file).

## 3. Colour matrices

```sh
poetry run python scripts/gen_matrix_charts.py FILE --label "My monitor" --out out/matrix
```

`matrix-presets.svg` and `matrix-panels.svg` come from your file, if it has the tables; the program says which it found. The other three
pictures need no firmware, and two of them describe the Dell's calibration.

## 4. Overdrive

```sh
poetry run python scripts/gen_overdrive_charts.py --dell FILE1 --dell-name "My monitor" --other FILE2 --other-name "Another" --out out/overdrive
```

`--dell` takes any firmware file. Without `--dell-name` the picture says "Dell UP2718Q".

## 5. Tables that files share

```sh
poetry run python scripts/gen_table_sharing.py --collect "My monitor=FILE1" "Another=FILE2" --out out/sharing.svg
```

Without `--out` it replaces the kept data and the picture on [Compared by subject](../monitors/compared.md).

## 6. Tone curves

```sh
poetry run python scripts/gen_tone_charts.py --dell FILE --dell-name "My monitor" --out out/tone
```

From your file come `tone-static-tables`, `tone-brightness-curves` and `tone-backlight-curves`, each only if its table is found. Without `--dell-name`
they say "Dell UP2718Q". The other five are about the Dell and the [custom menu](../dell-up2718q/custom-firmware.md).

## Only for the Dell UP2718Q

| Picture | Why |
|---|---|
| [Map of the settings memory](../dell-up2718q/eeprom.md) | Drawn from that page's list of addresses, which were found in the Dell's program |
| [Map of what may be written](flash-tool.md) | Follows the rules of a flash tool that takes no other model |
| [What the presets do](../chip/modes.md) | Readings of the Dell's own presets |
| [The attempts of the calibration](../dell-up2718q/calibration-story.md#the-attempts-one-by-one), [the 3D table](../dell-up2718q/colour-table.md) | Readings and tables of one unit |

Do not publish tables or pictures made from a maker's file without thought: [what not to share](../safety.md#what-not-to-share).
