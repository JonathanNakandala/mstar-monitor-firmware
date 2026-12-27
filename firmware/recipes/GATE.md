# gate.py: does a patch leave everything else alone?

    poetry run python -I firmware/recipes/gate.py PATCH.toml|RECIPE.json                 # quick
    poetry run python -I firmware/recipes/gate.py PATCH.toml|RECIPE.json --tier full
    poetry run python -I firmware/recipes/gate.py PATCH.toml --control                   # stock against stock

It runs stock and patched firmware through the same scenarios in the emulator. Everything must be equal but for what the patch
declares. It never talks to a monitor, and a pass is not permission to flash. What you need: [README](README.md#what-you-need), and
for a `.toml` once `compiler/patchkit/patch.py --setup`.

A `.toml` is built first, with the patch kit's comparison of single functions. A `recipe.json` beside it is used for its scenarios
and expectations. Small ones can go into the `.toml`:

    [gate]
    may_differ = ["gate_fald_quick/*/frames_sha256"]     # scenario/what is seen
    differ = ["dell_nine_walk/*"]                        # must differ

## Results

| Exit | Meaning |
|---|---|
| 0 | Pass |
| 1 | An unexpected difference, a write to flash or lasting memory, or a failed comparison of single functions |
| 2 | No conclusion |
| 3, 4 | An expected difference is not there |
| 5 | All equal, but **the changed code never ran** and was never read. That is not a pass |

For each scenario the report says if the changed bytes `ran`, were `read only` or `NEVER RAN`. A scenario in which they never ran only
shows that the patch disturbs nothing there. `WARNING untested code` means that the patch changes code of Dell's that no scenario
here reaches (`unrun_dell.json`).

## What runs

| Tier | Scenarios |
|---|---|
| `quick` | Five walks through menus and sources, a settings change that is saved, register writes in HDR, local dimming, one settings file |
| `full` | Every UP2718Q scenario in `emulator-rs/data/scenarios`, registers in HDR and SDR, all dimming scenes, every settings file |

## What is compared

Menu state and picture, control replies, every register write, the command queues to the scaler, the messages to the LED drivers,
every message on the settings memory's bus and what is stored, and every erase, write and status change of the flash.

Not compared: working memory, the refused security areas, and time.

## Two guards that a recipe cannot switch off

* **Flash** (`gate_flash.py`): any flash operation that stock does not do fails.
* **Lasting memory** (`gate_persist.py`): any new write to the settings memory, or a new value in the registers that protect it, fails.
  Exceptions are single, reasoned lines in `persist_allow.json`; today only the loader and the menu manager have some.

A patch that refuses messages stores something else than stock does. For that, a scenario names a `writes_as` file: the same session
without the refused messages. What the patch stores must be what stock stores for that session.

## Timing

A patch moves the code against the timer, and that alone changes the order of many register writes. So stock runs three times, with
the timer 3 instructions faster and slower. What differs between those runs is not judged and is listed under `noise`. If a scenario
still differs, stock runs twelve more times before the verdict.

**The price: a patch whose only effect looks like such a shift is not found.** Two more limits:

* The last value of one register (`0xa0007804`) is never judged. It holds the address of whichever access came last.
* Timing that these runs do not provoke shows up as a difference. To test for that, build a patch with the same hooks that do nothing.

## Stored results of stock

Stock is most of the work, so its results are kept in `.mstarfw/patch-gate/stock/` and used again. The key covers everything that they
depend on: the emulator, this code, the firmware file, the data, the scenario and the files it names. If you add something that a scenario
reads, `gate_cache.py` must know it; `tests/test_gate_cache.py` checks the list. `--no-cache` runs stock again. After a rebuild of
the emulator use `--setup`.

## Planted mistakes

A check is worth something only if it can fail. `gate_controls/` holds changes that are wrong on purpose:

| Control | Mistake | The gate must say |
|---|---|---|
| `broken_invalidate` | Every fifth redraw is lost | Exit 1 |
| `mmio_extra` | One register write too many | Exit 1 |
| `eeprom_extra` | One stored byte | Exit 1, lasting memory |
| `flash_erase` | One erased flash block | Exit 1, flash |
| `data_read.json` | One changed letter in a text that is read | Exit 1 |
| `data_unread.json` | One changed byte that nothing reads | Exit 5 |
| `boot_only` | None: a change that does nothing and runs only at the start | Exit 0 |

    poetry run python -I firmware/recipes/gate.py firmware/recipes/gate_controls/flash_erase/patch.toml

**Never write one of these to a monitor.** Run them again after a change to the gate.

## Whole flash images

`gate_images.py` makes the same comparison with a finished image of the flash tool, with the loader and the menu in it. It lists the
differences by device, and fails only on flash and lasting memory, because a menu is meant to change things. A full run takes hours.

## Other options

`--only SCENARIO ...`, `--jobs N`, `--trust` (adds the emulator's report on values that it had to invent; for information),
`--extra FILE.json` (adds other reports), `--control-skew N` (stock with a shifted timer in place of the patch; must pass).
