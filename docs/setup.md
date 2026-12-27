# Setting up

The commands are run from the repository root. Put results in `out/`: git ignores that folder. The project is developed on macOS (Apple silicon). There is a
[Linux container](#docker-linux-environment), tried once.

Downloading packages needs a network. After that, the analysis tools work offline.

## What you need for what

Most jobs need only part of the [full set-up](#required). Find your row. **yes** means needed, *optional* means that it helps, and – means
not needed. **UP2718Q** is the Dell UP2718Q: in the file column, [its update file or a full dump](firmware-files.md#update-file-or-full-dump).

| To do this | Python | Rust | [Compiler](#the-aeon-compiler) | Firmware | Monitor | Meter and Mac |
|---|---|---|---|---|---|---|
| [Look inside a firmware file](tools/inspecting.md) | **yes** | *optional* | – | **MStar** | – | – |
| [Run firmware in the emulator](tools/emulator.md) | – | **yes** | – | **MStar** | – | – |
| [Try the backlight simulator](tools/backlight-simulator.md#running-it) | own picture | built-in scenes | – | – | – | – |
| [Try the menu simulator](tools/menu-simulator.md) | **yes** | – | – | **UP2718Q** | – | – |
| [Compile a C program and run it](examples/hello.md) | **yes** | **yes** | **yes** | – | – | – |
| [Change a menu word and test it](tools/first-patch.md) | **yes** | to test | – | **UP2718Q** | – | – |
| [Put your own C into firmware](tools/compiler.md#writing-a-patch) | **yes** | **yes** | **yes** | **UP2718Q** | – | – |
| [Read a monitor's EDID and codes](start-with-your-monitor.md#a-monitor-but-no-firmware-file) | EDID | codes | – | – | **any** | – |
| [Measure a monitor's colours](tools/measure-your-monitor.md) | **yes** | – | – | – | **any** | **yes** |
| [Calibrate SDR](tools/sdr-calibration.md): overwrites a stored preset | **yes** | – | – | – | **UP2718Q** | **yes** |
| [Calibrate HDR](tools/calibration-tools.md) | **yes** | – | – | – | **UP2718Q**, custom firmware | **yes** |
| [**Write firmware**](tools/flash-tool.md): read [Safety](safety.md) first | **yes** | to check | for the menu | **own full dump** | **UP2718Q** | – |

> [!WARNING]
> **Writing can leave a monitor dead.** It has been seen to work on one Dell UP2718Q only. It also needs its USB cable, backups of the
> flash and the settings memory, and a proven way back, for which the flash tool by default asks for a chip programmer
> ([Making flashing safe](recovery.md)).

Some rows need more than the columns show:

* **Python** means Python 3.15, Poetry and `poetry install`. Measuring adds `--with calibration`, calibrating the Dell
  `--with calibration,usb`, writing `--with usb`.
* **Over USB** (both calibration rows and writing): the monitor's USB cable and [hidapi](#talking-to-a-monitor-over-usb).
* **With a colorimeter:** ArgyllCMS, a correction file and Apple's command line tools ([Colour measurement](#colour-measurement)). For
  measuring alone, [readings from another program](tools/measure-your-monitor.md#readings-from-another-program) do without the Mac.
* **EDID and control codes:** the codes are read on Linux. Saving either was not tried on a Mac.
* **HDR calibration and writing:** the custom firmware has to be written first (last row). Writing is for firmware M2T102.
* **C compiler:** its build was tried on macOS only.

## Required

These are the versions in use. Python and Rust are also the oldest the project accepts. The emulator also builds on
[Windows 11](tools/emulator.md#windows).

| Tool | Version | For | Install on macOS |
|---|---|---|---|
| Python | 3.15 | all the Python tools | `brew install python@3.15` |
| Poetry | 2.5.1 | Python packages | see [python-poetry.org](https://python-poetry.org/) |
| Rust | 1.98.1 | emulator and shared code | `rustup toolchain install 1.98.1` |

```sh
poetry env use python3.15
poetry install
poetry run mstarfw doctor      # says what is present, and how to get the rest
```

On a fresh copy, `doctor` should begin with `Everything that is needed is here.` Anything marked `not here` is used by one part of the
project only, and the last table says how to get it. Shortened:

```text
Needed only for one part
check               state     used for                                      detail
Rust                ok        building the emulator                         rustc 1.98.1 (48a229cea 2026-09-01)
emu binary          not here  running firmware on this computer             not built yet
AEON compiler       not here  compiling C for the monitor                   not built yet
ArgyllCMS           not here  measuring colours with a colorimeter          spotread not found
firmware for tests  not here  some tests                                    0 of 5 known files

How to get what is not here
to get              do this
emu binary          (cd emulator-rs && cargo build --release --locked -p emu-cli), or name a built one in EMU_BIN
firmware for tests  only if you want to run those tests: docs/firmware-files.md
...
result: ready; what is not here is used only by the parts named above
```

Only a row marked `MISSING` is a fault. `doctor` then exits with 1.

Build the emulator program (`emu`), which is never built for you:

```sh
cd emulator-rs
cargo build --release --locked -p emu-cli
cd ..
```

Built somewhere else? Name the program in `EMU_BIN`: `export EMU_BIN=/path/to/emu`.

Build the shared Rust code as a Python module too. `mstarfw code`, which [finds code in a firmware](tools/finding-code.md), needs it. The
other commands give the same results without it, only slower.

```sh
poetry run maturin develop -m mstar-py/Cargo.toml --release --locked
poetry run python -c 'import mstar_native; print(mstar_native.build_info())'   # check that it loads
```

Run the tests. Tests that need a firmware image are skipped when you have none. No test talks to a monitor.

```sh
poetry run pytest mstarfw/tests   # firmware tool
poetry run pytest                 # repository tests and latency/
(cd emulator-rs && cargo test --profile ci --locked)    # emulator and shared Rust code
```

Rough times on a Mac with an M4 chip, with a part of the packages already downloaded:

| Step | Time |
|---|---|
| Emulator | 40 seconds |
| Python module | 15 seconds |
| Python tests | 2 to 3 minutes |
| Rust tests | 5 to 6 minutes |

If you want to commit changes, turn on the checks that run before each commit, once per clone. `.githooks/README.md` says what they refuse.

```sh
git config --local core.hooksPath .githooks
```

## Optional

### Unpacking the makers' packages

Some makers pack the firmware in a Windows program. [7-Zip](https://www.7-zip.org/) opens it without running it, and the
[step-by-step example](examples/unknown-firmware.md) uses it: `brew install sevenzip`. The command is `7zz`.

### Talking to a monitor over USB

Only for the calibration tools and the flasher. They need the `hidapi` library (0.16.0, `brew install hidapi`) and its Python
package `hid`, which `poetry install --with usb` brings. Nothing else here opens a USB device.

### Reading these pages on your computer

The pages in `docs/` are made into the site by [Zensical](https://zensical.org/). To see them as they will look:

```sh
poetry install --with docs            # once
poetry run zensical serve --open      # http://localhost:8000, Ctrl+C stops it
```

If another program uses port 8000, choose one: `poetry run zensical serve -a localhost:8001`.

A changed page is built again by itself. The diagrams need a network connection.

### Docker (Linux environment)

A Linux container with the tools above and what the compiler's build needs. It was built and its checks passed once, on ARM Linux (Colima on
a Mac). Building the compiler in it was not tried, and neither was an x86 computer. If your user id is not 1000, set `DEV_UID` and `DEV_GID` first.

```sh
docker compose build dev
docker compose run --rm setup                   # once, uses the network
docker compose run --rm dev docker/check.sh     # build and test, no network inside
```

`docker/README.md` has the rest. Ghidra, SDCC and the graphical emulator window are not in the container, and it cannot reach a monitor.

### The AEON compiler

Needed only to compile C for the monitor's processor. One script builds everything: LLVM 23.1.7 with the patches in `compiler/patches/`,
as `clang`, `ld.lld` and the other tools. You need git, CMake (4.5.2 was used), Ninja (1.13.2) and the Xcode command line tools.
The source takes about 3 GiB and the result 2; the script does not start with less than 10 GiB free. It took 33 minutes with 5 jobs on a 10-core machine that was also doing other work.
Before that, the clone takes about 1 minute and `configure` 20 seconds.

```sh
git clone --depth 1 --branch llvmorg-23.1.7 https://github.com/llvm/llvm-project toolchain-work/llvm-project
poetry run python compiler/llvm_build.py check-pin
poetry run python compiler/llvm_build.py patch
poetry run python compiler/llvm_build.py configure
poetry run python compiler/llvm_build.py build
```

Already built somewhere else? Name the folder with `clang` and `ld.lld` in `AEON_LLVM_BIN`. `mstarfw doctor` shows which one it found.
[More about both variables](#tools-you-already-have).

The programs end up in `toolchain-work/llvm-build/bin`. To stay responsive on the computer, use `build --jobs 4`. After a change in `compiler/`
run `build` again; `status` says whether that is needed. These steps have been tried on macOS (Apple silicon) only.

```sh
poetry run pytest compiler          # the compiler's tests; several minutes
```

Then try [Hello world](examples/hello.md).

### Tools you already have

A compiler or an emulator that was built somewhere else, for example in another copy of this repository, need not be built again:

| Variable | Names | Used by |
|---|---|---|
| `AEON_LLVM_BIN` | The **folder** with `clang`, `ld.lld` and the others | `aeon-cc`, the examples, `patch.py --setup`, the compiler's tests |
| `EMU_BIN` | The **program** `emu` | `mstarfw`, the examples, `patch.py --setup`, `compare.py --setup` and `gate.py --setup`, the tests |

```sh
export AEON_LLVM_BIN=/path/to/llvm-build/bin
export EMU_BIN=/path/to/emulator-rs/target/release/emu
```

An option on the command line, such as `--tools` or `--emu`, wins over them. `--setup` also wants the emulator's extra programs, in
`examples/` beside `emu`.

### SDCC (C for the standby processor)

Needed only for the [standby processor](standby/index.md), the small 8051 beside the main one. [SDCC](https://sdcc.sourceforge.net/) is
a free C compiler; 4.6.0 was used.

```sh
brew install sdcc         # Debian, Ubuntu: sudo apt install sdcc (not tried here)
sdcc --version            # the list must contain mcs51: that is the 8051
```

`pm8051/README.md` goes on from there, with small examples. [Changing the standby program](standby/changing.md) explains how your code
meets the original.

### Ghidra (reading the firmware's code)

[Ghidra](https://ghidra-sre.org/) 12.2 and a JDK, plus an AEON processor module in a `ghidra-aeon/` folder. The project
uses its own [fork](https://github.com/JonathanNakandala/ghidra-aeon) of
[shinyquagsire23/ghidra-aeon](https://github.com/shinyquagsire23/ghidra-aeon):

```sh
git clone https://github.com/JonathanNakandala/ghidra-aeon
poetry run python scripts/install_decoder.py --check   # does Ghidra have this version?
poetry run python scripts/install_decoder.py           # compile and install it
```

Close Ghidra before installing. The files it replaces are kept in `private/ghidra-backup/`. If Ghidra or Java are not found, set
`GHIDRA_INSTALL_DIR` and `JAVA_HOME`.

`mstarfw ghidra prepare FILE --out-dir FOLDER` then unpacks a firmware's main program and writes a script that loads it at the right
address. Add `--run --ghidra-home FOLDER` to start Ghidra at once, without its window; `JAVA_HOME` must be set for that. Without an index
Ghidra starts with no functions. [`mstarfw code starts`](tools/finding-code.md) finds them and prints where the code ends:

```sh
poetry run mstarfw code starts FILE --tsv starts.tsv
poetry run mstarfw ghidra prepare FILE --out-dir FOLDER --index starts.tsv --code-end-offset NUMBER
```

### Colour measurement

Only for calibration work: a colorimeter (an i1Display Pro is used here), [ArgyllCMS](https://www.argyllcms.com/) 3.5.0 and
a meter correction file (`.ccss`) for your screen type. The patch window runs on macOS only. The calibration code also needs
more Python packages: `poetry install --with calibration,usb`. See [Calibration tools](tools/calibration-tools.md#what-you-need).

## Next

* No firmware file, or no MStar monitor? [Things to try without one](start-with-your-monitor.md#without-a-monitor-or-a-firmware-file).
* Otherwise: [Get a firmware file](firmwares.md#getting-a-firmware-file) and [put it where the tools look](firmware-files.md).
