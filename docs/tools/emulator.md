# Emulator

`emu` (`emulator-rs/`, written in Rust) runs the firmware of an MStar monitor, such as one with an MST9U4, on your computer. You can boot it, plug in a
pretend video source, press the buttons, look at the menus and send it messages. Nothing is ever sent to a real device.

| Page | What it answers |
|---|---|
| This page | What can I do with it, and how do I start? |
| [What it emulates](emulator-coverage.md) | Which parts of the monitor are there, which are not? |
| [Menu emulation](../osd/emulation.md) | How do the menus get on my screen, and for which monitors? |
| [Backlight simulator](backlight-simulator.md) | What would the backlight zones do with a picture? |
| [How far to trust it](../how/emulator-trust.md) | What was checked against a real monitor? |

## Start here

[Build it](../setup.md#required), then boot a firmware. A boot takes about a second.

```sh
E=emulator-rs/target/release/emu
$E boot firmware.bin
```

```text
board: dell-up2718q-update (auto-detected, 4 identity checks matched)
stage2   entry at icount        11039  pc 0x01000100
prefix   entry at icount     67324393  pc 0x00200100
app      entry at icount     68349997  pc 0x0029dd5b
```

Those are the [boot stages](../chip/running.md#boot-stages), with how many instructions it took to reach each. Then try:

| Goal | Command |
|---|---|
| Let it run for 9 seconds of monitor time with a 4K 60 Hz source | `$E run firmware.bin --ticks 9000 --signal dp4k60` |
| Ask it for its brightness, as a computer would | `$E ddc firmware.bin --get-vcp 0x10` |
| See its menus | [Menu emulation](../osd/emulation.md); [pictures it made](../dell-up2718q/menu-map.md#the-custom-menu) |

One tick is one millisecond of the monitor's time, not of yours: those 9 seconds took under 4.

**Built somewhere else?** Name the program itself in `EMU_BIN`: `export EMU_BIN=/path/to/emu`. `mstarfw`, patchkit, the examples and the tests then use it.
Without it they look in `emulator-rs/target/release/`. `poetry run mstarfw doctor` prints the one it found.

## What you can do

| Feature | What for | Command |
|---|---|---|
| **Boot** | See whether a firmware or a changed copy starts, and where it stops | `boot`, `run` |
| **Buttons and menus** | Press buttons, get pictures of the menu, or use a live window | `keys`, `osd window` |
| **Video sources** | Plug, unplug and change sources: size, rate, HDR10, HLG, FreeSync | `source`, `run --source` |
| **Control messages** | Send [DDC/CI](../glossary.md) messages and read the replies. [Checking how well a firmware follows the rules](ddc-check.md) | `ddc` |
| **Saved settings** | Start with chosen settings, such as Smart HDR off (Dell UP2718Q) | `--settings` |
| **Standby processor** | Run the [8051](../chip/processors.md#the-standby-processor-8051) program's test scenarios | `pm` |
| **EDID** | See which [EDID](../glossary.md) the monitor would present (Dell UP2718Q) | `edid` |
| **Save and go back** | Keep the whole machine in a file and continue from it | `snapshot`, `restore` |
| **Look inside** | Stop or log when a memory address or register is used; record what ran; call one function | `watch`, `trace`, `call` |
| **Step through it** | Connect a debugger: breakpoints, single steps, registers | [Debugger](debugger.md) |
| **Find mistakes in a patch** | Checks for forgotten cache flushes, stack use and a stuck program | `run --dcache`, `run --stack`, `--watchdog` |
| **Automate** | Drive it from another program ([example in Python](../examples/index.md): `examples/script-the-emulator/`), or run test files with expected results | `serve`, `test` |
| **New monitors** | Find out what an unknown firmware needs in order to boot | `discover`, `board` |
| **Your own program** | Run an AEON program without any firmware ([details](boards.md#how-one-builds-on-another), `emulator-rs/docs/bare_runner.md`) | `bare`, `run program.elf` |

All commands and options: [emu in the command reference](../reference/emu.md), or `$E help COMMAND`. Longer descriptions of
single parts are in `emulator-rs/docs/`.

`poetry run mstarfw emu run image.bin` does a longer run with a summary, on full 16 MiB images only.

## Finding faults

| Tool | What it does | Where |
|---|---|---|
| Fuzzer | Feeds random and guided key presses, control messages, video sources and board events to a firmware, keeps the inputs that reach new code, and saves each failure as a test that can be replayed. It finds inputs, not proof that there are none left | `emulator-rs/docs/fuzz.md` |
| Calling-convention checker | `emu bare --abi-check` reports where a compiled function breaks the rules for passing values and keeping registers | `emulator-rs/docs/abi_check.md` |
| [Trust report](../how/emulator-trust.md#a-report-for-one-patch) | Says which parts of a run rested on modelled or guessed hardware | `emulator-rs/docs/trust_report.md` |
| Flash model | Keeps writes to a pretend flash chip and can cut the power part-way ([what it showed](../how/patch-testing.md#cutting-the-power-during-a-write)) | `emulator-rs/docs/spi_flash_model.md` |

Two helpers save time. `emu serve` and `emu test` drive one session from another program or a test file
(`emulator-rs/docs/serve.md`). A **snapshot cache** keeps the machine after a boot, so repeated runs skip it; it
changes no result (`emulator-rs/docs/snapshot_cache.md`).

## Windows

The emulator and the menu window build and run on Windows 11, using Rust's MSVC toolchain and the Visual Studio C++
tools. A menu walk drew pictures identical to the Mac's (seen on one laptop). The full test suite does not pass there:
mostly tests that assume Unix file paths. Building is as on the other systems.

## Board profiles

The firmware only says what to do, not what it is connected to. A **board profile** (`emulator-rs/data/boards/`) fills that
in for one monitor: where the program starts, what each hardware register answers and what a button press looks like. `emu`
picks the profile from the file, and refuses a file that fits none. Which monitors have one, and how far each gets, is
under [What it emulates](emulator-coverage.md#which-monitors). What is in one: [Board files](boards.md). To make one, see [Adding a monitor](add-monitor.md).

## Two things to expect

* **It stops at a register it does not know.** That is deliberate: a made-up answer would hide the problem.
* **Working here does not mean safe on a monitor.** See [Making flashing safe](../recovery.md).
