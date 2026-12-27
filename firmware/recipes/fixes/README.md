# All fixes in one build

| | |
|---|---|
| What it changes | The faults of Dell's program that a user would meet, in one patch: the table below |
| Why | One description lets the patch kit lay out all new code together, so that nothing overlaps |
| How it was checked | Emulator only |
| In the installed menu C4 | The menu does the same after start-up, but for the start-up check and the logo guard. This build changes the program in flash; it was never written to a monitor |

| Part | Stock | With the fixes |
|---|---|---|
| [startup_check](../startup_check/README.md) | One bad stored byte stops every start | It starts |
| [ddc_checks](../ddc_checks/README.md) | Short and out-of-range messages are acted on | Refused |
| Factory reset (in `patch.toml`) | Erases both calibration slots, CAL1 and CAL2 | Keeps them, unless factory mode is on |
| [logo_guard](../logo_guard/README.md) | A damaged logo hangs the start | The logo is skipped |
| [standby_race](../standby_race/README.md) | Now and then the monitor never sleeps without a signal | It sleeps |
| [freesync_limit](../freesync_limit/README.md) | A FreeSync source is followed at any rate | From 49 to 62 Hz |

## Try it

    poetry run python -I compiler/patchkit/patch.py firmware/recipes/fixes/patch.toml
    poetry run python -I firmware/recipes/gate.py firmware/recipes/fixes/patch.toml
    poetry run python -I firmware/recipes/compare.py firmware/recipes/fixes/recipe.json
    poetry run python -I firmware/recipes/fixes/check_behaviour.py

`check_behaviour.py` starts from settings that it prepares itself: a bad byte in every picture record, and every way to a
factory reset. `patch.toml` holds copies of the blocks of `standby_race` and `freesync_limit`; `check.py` fails if a copy differs.

## Differences that are expected

* Other stored content in the `ddc_checks_*` sessions, because messages are refused. Each session names a `writes_as` session
  without those messages, and what is stored must be what stock stores for that.
* The number of draw records, 43 or 82, at the end of four sessions. Stock gives both, depending on timing.
* More writes of registers `0xa0001020` and `0xa0201ffc`: the logo guard reads the logo once more.
