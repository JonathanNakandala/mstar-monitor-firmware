# Other people's fixes, in C

Four faults that owners of other monitors found and fixed, with a short C version written for this project for each. The
[pages about their work](../../docs/other-work/index.md) link to the projects and explain the faults.

**Emulator only.** The change is made in the emulator's memory. No firmware file is written and nothing is sent to a monitor. None of these
versions has been on a real one.

| Files | Monitor and firmware | The fault |
|---|---|---|
| `samsung_shown_input.c`, `samsung_test.c` | Samsung LC34G55T, 1005.3 | The monitor names the wrong input when a computer asks |
| `lg_all_inputs.c`, `lg_test.c` | LG 27GL850-B, V3.3 | Messages are heard only on the input that is on the screen |
| `dough_menu_flag.c`, `dough_test.c` | Dough Spectrum One ES07D03, Beta 03 | "The input menu is open" stays set after the menu is left |
| `s718ql_no_signal.c`, `s718ql_test.c` | Dell S718QL projector, M0R005 | A bright blue screen when there is no signal |
| `check.py` | | Builds the C, runs stock and changed firmware, prints both |

The first file of each pair is the change. The second is only for the test: it prepares the situation and calls the firmware's own routine.

You need the [emulator and the compiler](../../docs/setup.md), and the [firmware file](../../docs/firmware-files.md) of that monitor:

```sh
poetry run python examples/other-peoples-fixes/check.py samsung FILE     # seconds
poetry run python examples/other-peoples-fixes/check.py lg FILE          # seconds
poetry run python examples/other-peoples-fixes/check.py dough FILE       # about a minute
poetry run python examples/other-peoples-fixes/check.py s718ql FILE      # about a minute
```

FILE is the firmware itself. Samsung's download is a ZIP: unpack it first and give the `.bin`.

`--patches FOLDER` with the `patches/` folder of the Dough project also runs seven of its patches, in about five minutes. `--emu` and
`--tools` say where the emulator and the compiler are, if not in the usual place, or [two variables](../../docs/setup.md#tools-you-already-have) do.

Every address is for exactly the version named. The script checks the old bytes before it changes anything, so another version is refused
where they differ.
