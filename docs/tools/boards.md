# Board files

The same chip sits in many monitors. What differs is what it is connected to, and where the maker's program keeps things. A **board file** says that
for one monitor, as data. The emulator and the compiler have no monitor built in: they read it from there.

There are two kinds, tied together by the same name (id), such as `ktc-m27p20p`:

| | Emulator | Compiler |
|---|---|---|
| Folder | `emulator-rs/data/boards/` | `compiler/targets/boards/` |
| Answers | How do I recognise and run this firmware? | Where may code go, and which instructions may it use? |
| Unknown board | Refused. It never falls back to another one | Refused. You always name the board: `-maeon-board=ID` |

The firmware tool has two more files per monitor, about what may be read and changed: see
[The pieces of a board](add-monitor.md#the-pieces-of-a-board).

## What an emulator board file holds

| Group | Says |
|---|---|
| `identify` | Which bytes at which place show that a file is for this board |
| `flash` | Size of the chip, and what blank areas read as |
| `boot` | Where each part of the start-up begins |
| `registers` | A table beside it: what each hardware register answers |
| `interrupt`, `hooks` | Addresses in the maker's program: the timer, the main loop, delays |
| `devices`, `events` | Buttons, settings memory, video sources |
| `quirks` | Named work-arounds, for example HP's skipped signature check. They change the emulator's memory only |
| `stack` | Where the program's stacks lie, for `emu run --stack`. Known for the Dell UP2718Q only |
| `notes` | Where it all came from |

```sh
E=emulator-rs/target/release/emu
$E board list                      # all boards
$E board detect FILE               # which one fits this file
$E board events ktc-m27p20p        # which buttons and sources it knows
$E board validate my-board.json    # is the file well formed
poetry run mstarfw board status    # what each board still lacks
```

`emu` picks the board from the file. `--board ID` or `--board FILE` chooses one by hand.

Some monitors have a further file for [control messages](../start-with-your-monitor.md#4-try-control-messages) (`emulator-rs/data/ddc/`) or for
drawing menus (`emulator-rs/data/osd/`). `emu` picks them by the board. `--ddc-map` and `--osd-map`
give your own; a few menu files [must be named](../osd/tools.md) that way.

## How one builds on another

A board can say `extends` and then list only what is different:

* `dell-up2718q`
    * `dell-up2718q-update` (Dell's update file)
    * `ktc-m27p20p`, `cooler-master-gp27u`, `dough-spectrum-one`, `hp-u28`
    * `lg-28mq780`
        * `lg-27gp950`, `samsung-odyssey-g5`
* `dell-up3218k`
    * `dell-up3218k-m2t102`

`dell-s718ql` and `lg-27gl850` stand alone.

Three are not monitors:

| Board | For |
|---|---|
| `bare-aeon` | An empty machine for [small programs of your own](../start-with-your-monitor.md#without-a-monitor-or-a-firmware-file), tested with `emu bare` |
| `aeon-r2-generic` | The same machine for whole C programs: [`aeon-cc`](compiler.md#a-first-program) builds them and `emu run program.elf` runs them. It uses only instruction forms that all the counted firmware files have in common |
| `generic-mstar` | Guesses about the chip, for a firmware nobody has seen. Never chosen by itself |

The first two have a console and an exit port that no monitor has. A program built for them runs only in the emulator.

**Addresses are inherited too, and that is the trap.** An address in the Dell's program means nothing in LG's. A board that builds on another must say
`null` for each address it does not know. `null` means "not known", and the emulator then does without or stops; it does not guess. Buttons, sources,
quirks, stacks and extra devices are not inherited. The one exception is a file with the same program, byte for byte: Dell's update file gets the
buttons, sources and stacks of the full copy.

## Proven, chosen or guessed

Each group has a `status`:

| Status | Means |
|---|---|
| `measured` | Found in the firmware or seen when it ran |
| `proposed` | A sensible choice that nobody has confirmed |
| `learned` | Found by the emulator: with this answer the firmware goes on |
| `guess` | A guess about the whole chip family |

Rows in a register table have a grade of their own: `C` confirmed, `I` inferred, `U` unknown, and `bootstrap` for answers that only serve to get the
firmware started. "Measured" is about the **firmware**. Hardly any of it was measured on hardware:
[How far to trust the emulator](../how/emulator-trust.md).

## What the compiler adds

Three layers, so that a new monitor with a known chip needs only the last one:

| Layer | Example | Holds |
|---|---|---|
| Core | `aeon-r2` | The processor: instructions, registers, how functions call each other |
| Chip | `mst9u3`, `mst9u4`, `mst9u5` | Which optional parts of the processor this chip has |
| Board | `ktc-m27p20p` | Memory map, where new code goes, how well its instructions are known |

The board layer points to the emulator's file and repeats nothing from it.

```sh
poetry run python compiler/targets/targets_cli.py --list
poetry run python compiler/targets/targets_cli.py --target aeon-r2 --board ktc-m27p20p
```

The second one starts with what is only borrowed:

```text
warning: ktc-m27p20p: link inherited from dell-up2718q (unverified)
warning: ktc-m27p20p: memory_map inherited from dell-up2718q (unverified)
```

**Take these warnings seriously.** Where unused memory lies was worked out for the Dell. On another monitor the same place may be in use. For the same
reason the [compiler](compiler.md#boards-and-unconfirmed-instructions) refuses instructions that were not confirmed for your board unless you allow them.

`aeon-r2-generic` has a third kind of data here, a memory map for programs without firmware: `compiler/targets/README.md`.

## A board folder of your own

You do not have to change or rebuild the emulator to add a monitor. Put its files in one folder:

| File | Holds | Without it |
|---|---|---|
| `emulator.json` | The board file (required) | It is not a board |
| The register tables it names | What each register answers | It does not load |
| `ddc.json` | Where the firmware keeps its control messages | Message commands say what is missing |
| `osd.json` | The menu map | Menu commands say what is missing |
| `sources.json` | The video inputs | Input commands say what is missing |

```sh
$E run FILE --board my-boards/my-monitor --ticks 2000             # the folder itself
MSTAR_BOARDS=my-boards $E ddc FILE --board my-monitor --get-vcp 0x10   # or by name
```

The folder needs an id that no built-in board has. It cannot open protected parts of a firmware or refused registers, and it never
allows writing to a monitor: [the flash tool](flash-tool.md#the-tool-refuses-my-monitor) has its own list, in code.

## Making one

[Adding a monitor](add-monitor.md) drafts the files from a firmware and goes through filling them. What is there for each monitor today:
[the monitor pages](../monitors/index.md).
