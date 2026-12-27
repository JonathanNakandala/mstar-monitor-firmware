# Colour without a monitor

The colour tools can be tried on a computer alone. Each stand-in shows that a program works or that a sum comes out. **None
of them shows that a real monitor behaves that way.**

## What stands in for what

| Simulation | What it is | What it is not |
|---|---|---|
| Fake monitor and meter, `liveloop/fake.py` | The firmware's own C code for receiving data, compiled for your computer, in front of an invented panel | The panel. Its colours, black, curves and "mixing" are made up |
| Model of the picture path, `liveloop/stock_path.py` | The order of the stages and numbers fitted to readings of one Dell UP2718Q | Read from the chip. The order is inferred; it misses a reading by 2.4 delta E ITP on average |
| `table build` | Works out a correction table that the *computer* applies to the test colours, and predicts the result with the model | The monitor's own 3D table |
| `calibration/tables/` | Rebuilds the two published 3D tables from the recorded readings, and scores those readings | A new measurement |
| `calibration/sdr` `simulate` | A pretend monitor and meter for the whole SDR procedure | The Dell's behaviour |

## What you need

| Command | Python environment | C compiler | Firmware file | Meter or monitor |
|---|---|---|---|---|
| `tables score` | Yes | No | No | No |
| `tables build` without `--out` | Yes | No | No | No |
| `tables build --out FILE` | Yes | No | Yes (`--app`) | No |
| `tables.figures` | Yes | No | No | No |
| `liveloop table build` | Yes | No | No | No |
| The loop against the fake monitor | Yes | Yes | No | No |
| `sdr simulate` | Yes | No | No | No |

Set up as in [Setting up](../setup.md), with `poetry install --with calibration`, then:

```sh
export PYTHONPATH=calibration
```

No command on this page opens a monitor or a meter.

## Score and rebuild the published tables

```sh
poetry run python -m tables score reference
```

```text
reference, delta E ITP
  greys                5 patches   average  0.82   worst  1.1
  colours             27 patches   average  1.80   worst  3.5
  dark                27 patches   average  2.90   worst  7.4
  highlights          10 patches   average  1.51   worst  2.7
  outside the panel    9 patches   average 12.34   worst 34.2
```

`score zoned` does the same for Reference zoned. `build` works the table out again from the readings; it takes about a
minute for Reference.

```sh
poetry run python -m tables build reference
```

```text
408 readings of 7 runs; 0 points held back by the monitor's rule
largest change of Y, Cb, Cr: 0.229, 0.151, 0.111
```

Writing the file the monitor takes (`--out`) needs the unpacked program of your own Dell firmware file, because the order
of the entries comes from Dell's table: [how the tables were made](calibration-tools.md#the-3d-tables).

The pictures on [The 3D colour table](../dell-up2718q/colour-table.md) are drawn from the same readings (about 2 minutes):

```sh
poetry run python -m tables.figures --out out/figures
```

## Colour ranges and whites

`mstarfw gamut` works out how much of each colour standard a panel's primaries cover, and draws the diagrams. It needs
only the numbers: [colour ranges of a panel](picture-tables.md#colour-ranges-of-a-panel).

## A table the computer applies

```sh
poetry run python -m liveloop table build --out out.npz
```

```text
out.npz: 17x17x17, axes gamma22, fitted, tetrahedral; the model alone
predicted on 67 colours it was not fitted to, delta E ITP average/worst: all 0.59/3.5, greys 0.41/1.1, colours 0.67/3.5; 95 % under 1.8
```

These are **predictions of the model**, not readings, and lower than what a monitor gives. `--size`, `--axes`, `--method`
and `--interpolation` show what a coarser or differently spaced grid would lose. `table check out.npz` prints only the
plan; reading through it needs the monitor and a meter.

## The whole loop against the fake monitor

This needs a C compiler. The program below uses the loop's own classes with the fake monitor and meter. Save it as
`try_loop.py` in the repository folder:

```python
import sys
import tempfile
from pathlib import Path

from liveloop import fake
from liveloop.link import Link, format2
from liveloop.loop import Log, Loop

out = Path(sys.argv[1])
out.mkdir(parents=True)
library = fake.build(Path(tempfile.mkdtemp()))
monitor = fake.Monitor(library, "reference", path=fake.made_up_path()).arm()
log = Log(out / "readings.jsonl")
loop = Loop(Link(monitor), fake.Meter(monitor), log, format2.block({}), "reference", check_seed=1)
result = loop.run()
log.close()
print(result.verdict, "after", len(result.rounds), "rounds; usable:", result.usable)
```

```sh
poetry run python try_loop.py out/try
```

```text
pass after 3 rounds; usable: True
```

It takes a few seconds. `out/try` then holds `readings.jsonl`, the data of each round and the best one. The folder must
not exist yet. A linker warning about alignment on a Mac can be ignored. **A pass here shows that the loop works, not that
a real monitor behaves this way.**

To see what the loop would ask of a real monitor, without opening one, leave out `--execute`:

```sh
poetry run python -m liveloop loop --mode reference
```

It lists the colours of a round and ends with `DRY RUN: nothing opened, nothing sent.`

## SDR

```sh
poetry run python -m sdr simulate
```

The whole procedure, backup, calibration, save and restore, on a pretend monitor. It ends with
`simulated: old calibration restored, every byte as before`. What it prints and what has been tried:
[SDR calibration](sdr-calibration.md#try-it-without-a-monitor).

## Tests

```sh
poetry run pytest calibration firmware/livecal
```

The tests with the simulated monitor compile the monitor's C files from `firmware/`. They are skipped where those are
missing.

## Going on

| You want to | Read |
|---|---|
| Understand matrix, curves and tables first | [Colour correction basics](../chip/colour-basics.md) |
| Run the real thing | [Calibration tools](calibration-tools.md) |
