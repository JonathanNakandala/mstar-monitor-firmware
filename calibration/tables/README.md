# How the 3D tables were made

The two published tables of the Dell UP2718Q (HDR Reference and Reference zoned) are built here from the recorded readings. What
the table is: [The 3D colour table](../../docs/dell-up2718q/colour-table.md).

```sh
export PYTHONPATH=calibration
poetry run python -m tables score reference                  # the published scores, from the readings
poetry run python -m tables build reference                  # builds the table and prints its numbers
poetry run python -m tables build reference --out reference.table
```

The last one writes the 29,664 bytes the monitor takes. It needs the unpacked application of your own firmware file (`--app`,
default `private/aeon_main_app.bin`), because the order of the entries comes from stock's own table. Replace `reference` by
`zoned` for the other table.

**With these readings the result is the same, byte for byte, as the tables behind the published figures** (checked on one Mac with
NumPy 2.5 and SciPy 1.18). The solver is sensitive to rounding: a difference in the last digit of its input moved many entries of
the zoned table by up to 0.1 % of full scale. So expect such small differences on another machine.

The pictures of the colour pages in `docs/` are drawn from these readings:

```sh
poetry run python -m tables.figures
poetry run python -m tables.windows      # white by patch size in each HDR mode
poetry run python -m tables.journey      # the error after each attempt, from the scores in journey.json
poetry run python -m tables.errormaps    # which colours are off in each HDR mode; --check compares with docs/
```

**For any monitor:** `python -m tables.yourmaps` draws the error maps from your own readings, no firmware needed:
[Measure any monitor](../../docs/tools/measure-your-monitor.md).

## Your own monitor

These tables fit one monitor. For another one, build, measure, and build again with the new readings:

```sh
poetry run python -m tables measure reference --table reference.table --seed 7                       # only prints the plan
poetry run python -m tables measure reference --table reference.table --seed 7 --ccss M.ccss --out RUN7 --execute
poetry run python -m tables score reference --run RUN7/run.json
poetry run python -m tables build reference --only --run RUN7/run.json --out next.table
```

`measure` reads 87 patches (about 9 minutes). It checks the Mac's HDR switch and slider, asks for `WRITE HDR`, and writes the
monitor's working memory only. Take another seed each time, so that the colours are new. Without `--only` your readings are added
to the recorded ones. `measure` is new: it has run only against the simulated monitor.

## The readings

| File in `readings/` | Content |
|---|---|
| `model.json` | 677 readings in 17 sets, each with its matrix, curve and final tables: what the stored model was fitted to |
| `reference.json` | 408 readings through 7 tables, and 87 through the published one |
| `zoned.json` | 151 readings (31 without a table, 120 through 2 tables), and 87 through the published one |

The 87 check readings were not used to build the table they check. Their P3 colours are new ones. Not new are the 10 highlight
patches, one grey (`between3`) and three bright greys of the zoned set: the builder had readings of the same patches through
earlier tables.

Rounds whose table changed the lowest brightness plane are left out of `zoned.json`: they lifted black, which also changed what the
backlight did.
