# Other small programs

Programs for particular jobs. None of them talks to a monitor.

Run everything from the repository root, after [setting up](../setup.md).

## calplan

`calplan` plans how a changed calibration of the Dell UP2718Q would be written to its **EEPROM**, the small memory that
keeps settings and calibration. It checks the old and the new data, puts the writes in an order that is safe to interrupt,
and prints the plan. It **writes nothing** and has no code that could.

```sh
(cd emulator-rs && cargo build --release --locked -p calplan)
emulator-rs/target/release/calplan hdr --current OLD --target NEW
emulator-rs/target/release/calplan cal --slot 1 --current OLD --target NEW
```

`hdr` is for the factory's HDR tables: `OLD` and `NEW` are files of 3,978 bytes. `cal` is for the CAL1 or CAL2 preset: the
first 13,888 bytes of each file are used. Such files hold data of one monitor: keep them to yourself.

| Option | Default | What it does |
|---|---|---|
| `--current FILE` | none, required | What the monitor holds now |
| `--target FILE` | none, required | What it should hold |
| `--slot 1\|2` | none, required with `cal` | CAL1 or CAL2 |
| `--restore` | off | Plan the way back to older data |

The answer is one line of JSON: the number of bytes, the EEPROM pages touched, the most writes any one page gets, and each
write as a place and bytes. Data that does not pass the checks is refused, with exit code 2:

```text
refused: HDR record 0x05: not exactly one record with a good check
```

There is no `--help`. Only the refusal has been tried, with files of zeros.

## hw-census

`hw-census` counts things about a firmware, to compare monitors: which **registers** (the chip's switches and counters)
were used in an emulator run, which telling words the program holds, and which calls set up the screen.

```sh
(cd emulator-rs && cargo build --release --locked -p hw-census -p emu-cli)
B=emulator-rs/target/release
mkdir -p private/census
$B/emu trace YOUR_DUMP --steps 30000000 --bus private/census/bus.jsonl
$B/hw-census regs --out-dir private/census dell=private/census/bus.jsonl
$B/hw-census strings --out private/census/strings.tsv dell=APPLICATION_FILE
$B/hw-census static --out private/census/static.tsv dell=LISTING_FILE
```

`dell` is a name you choose, to tell monitors apart in the tables. Give several `NAME=FILE` pairs to put them side by side.
`APPLICATION_FILE` is the unpacked main program ([`mstarfw extract`](../reference/mstarfw.md#extract)). `LISTING_FILE` is a
text listing of its instructions, with the address first on each line.

| Command | Option | Default | What it does |
|---|---|---|---|
| `regs` | `--out-dir DIR` | none, required | Where the three tables go |
| `regs` | `--banks FILE` | built-in names | Your own names for the groups of registers |
| `strings` | `--out FILE` | none, required | The table of words |
| `static` | `--out FILE` | none, required | The table of calls |

`regs` writes `soc4_register_census.tsv`, `soc4_panel_bytes.tsv` and `soc4_panel_decode.tsv`. Each command overwrites its
files. There is no `--help`: a wrong command prints the usage. `regs` was run on a short trace of the Dell, `strings` and
`static` only on tiny made-up files.

## link_info.py

On a Mac, [`calibration/patches/link_info.py`](calibration-on-a-mac.md) reads what macOS says about the cable link: the
resolution, the refresh rate and, if macOS reports it, how colour is sent.

```sh
poetry run python calibration/patches/link_info.py             # only prints what it would run
poetry run python calibration/patches/link_info.py --execute   # runs two commands that read and change nothing
```

| Option | Default | What it does |
|---|---|---|
| `--execute` | off | Run `system_profiler` and `ioreg`. Without it nothing is run |

Only the form without `--execute` has been tried. Whether macOS reports the colour format at all was not checked.

## Programs for work on the project itself

These serve tests of the emulator and the compiler. They are listed so that nothing is a surprise.

| Program (in `emulator-rs/crates/`) | What it is for |
|---|---|
| `guess-probe` | Changes one of the emulator's assumptions at a time and records what the Dell's program does differently |
| `emu-fuzz` | Feeds the emulator random buttons and messages: [its notes](https://github.com/JonathanNakandala/mstar-monitor-firmware/blob/main/emulator-rs/docs/fuzz.md) |
| `patchcore` | The core of the patch builder, compared against the Python one |
| `aeon-forms` | Makes test instructions for the [compiler](compiler.md)'s instruction table |
| `aeon-score`, `binlint` | Check compiled code before it is used: [Compiler](compiler.md) |
