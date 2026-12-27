# The live HDR calibration loop

Shows patches, reads them with a colorimeter, works out better colour data, sends it to the monitor and repeats. The guide
is [Calibration tools](../../docs/tools/calibration-tools.md).

```sh
export PYTHONPATH=calibration
poetry run python -m liveloop loop --mode reference                                          # only prints the plan
poetry run python -m liveloop loop --mode reference --ccss METER.ccss --out RUN --execute    # does it
```

Without `--execute` nothing is opened. With it, commands that change something ask for the phrase `WRITE HDR`. The monitor must
be unlocked by hand: Custom > Live calibration, hold SELECT for 3 seconds. Nothing here writes flash or the settings memory.

## Commands

| Command | What it does |
|---|---|
| `loop` | The whole calibration |
| `first` | 7 patches with nothing switched, then with one test switch at a time |
| `compare` | 12 patches for every test switch |
| `status`, `settings` | What the monitor holds and shows |
| `set NAME VALUE`, `stock` | One HDR row of the menu, or all of them to stock |
| `send FILE.hdr2 [--table reference=FILE]` | Saved data, with 3D tables if named |
| `drop` | Forget the sent data |
| `switches [NAME ...]` | Test switches by hand; without a name, all off |
| `cube test`, `send`, `use`, `status`, `build` | The monitor's 3D table |
| `table build`, `check` | A 3D table that the computer applies to the patches |

`loop`, `first`, `compare` and `table check` first look at the Mac: HDR must be on for the monitor and its brightness slider
must be where `--host-scale` was found.

## Options of the measuring commands

| Option | Meaning |
|---|---|
| `--mode reference\|zoned` | Which mode |
| `--ccss FILE`, `--out FOLDER` | The meter's correction file; a new folder for the results |
| `--host-scale 2.01` | How many times the light asked for macOS sends |
| `--slider 0.83` | The slider position that factor belongs to. Needed with another factor |

More options of `loop`:

| Option | Meaning |
|---|---|
| `--peak`, `--window` | Brightness limit (330; zoned 850) and patch size (10 %; zoned 25 %) |
| `--base FILE`, `--sequence N`, `--start MODE` | A block whose other modes are kept, and two fields for storing it |
| `--switches`, `--strength` | Test switches kept in the data |
| `--hold`, `--hold-strength` | The same, set by message and not in the data |
| `--grey-weight 12` | Weight of a grey against a colour |
| `--minutes N` | Start no new patch after N minutes |
| `--resume RUN` | Go on from an earlier run |
| `--check-seed N` | Repeat the final colours of an earlier run |

Exit codes: 0 passed, 3 not passed, 1 stopped, 2 wrong command.

## The model

`stock_path.json` holds the model of one monitor's HDR path. `python -m liveloop.stock_fit` fits it again to the 677 published
readings and prints how well it does; `--leave-out` also predicts each run from the others, `--write` replaces the file.
