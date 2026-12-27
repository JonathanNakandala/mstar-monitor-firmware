# mstar-monitor-firmware

> [!WARNING]
> **PROVIDED AS IS, WITHOUT ANY WARRANTY. USE IT AT YOUR OWN RISK.**
>
> * **Writing firmware can leave your monitor dead.** Getting it back may need a chip programmer (SPI flash programmer) and opening
>   the monitor, and may still fail.
> * It has been seen to work on **one Dell UP2718Q**. No other monitor was tried.
> * Read [Safety](docs/safety.md) before you write anything to a monitor. Reading firmware files and running them in the emulator is
>   harmless.
>
> This is published as a record and a starting point, not maintained as a project. Issues and pull requests may go unanswered; feel
> free to fork.

Tools and notes for understanding and changing the firmware of monitors built on **MStar scaler chips** (now MediaTek): the chip that
receives the video, draws the on-screen menu (OSD), controls local dimming and drives the panel. The monitor studied most is the Dell
UP2718Q.

**Chips looked at:** **MST9U4** in depth, **MST9U3** and **MST9U5** a little. [Is your monitor one of these?](#monitors-with-this-chip)

![The Dell's menu, open at the added Custom page](docs/dell-up2718q/images/custom-menu.png)

*The Dell's own menu with a page added by this project: the column on the right. Drawn by the emulator running the monitor's firmware with this project's
code in it. Not a photograph.*

**[Read the documentation](https://jonathannakandala.github.io/mstar-monitor-firmware/)** (source in [docs/](docs/index.md)).

It is not connected with MStar, MediaTek or any monitor maker. It contains **no firmware**: you bring your own copy
([where to put it](docs/firmware-files.md)).

## What is here

| Folder | What it is |
|---|---|
| `mstarfw/` | Command line tool that identifies, unpacks, compares, changes and rebuilds firmware files |
| `emulator-rs/` | Emulator, in Rust, that runs a monitor's firmware, buttons and menus on your computer |
| `mstar-py/` | The shared Rust code as a Python module |
| `compiler/` | C compiler for the monitor's processor, AEON R2: patches for LLVM, `aeon-cc` for programs that need no firmware, and a kit for patching firmware functions |
| `pm8051/` | Tools and examples for the small standby processor, which handles the power button, light and waking |
| `examples/` | Small changes to copy from, each tested in the emulator |
| `firmware/` | Source of the code that runs on the Dell: loader, custom menu, live calibration, patch recipes |
| `fwtool/` | Writes firmware to the Dell over USB, with its safety checks. **Dangerous** |
| `calibration/` | Corrects the Dell's HDR colours with a colorimeter while it runs |
| `simulators/` | What backlight dimming settings would do to a picture; the Dell's menus without running its firmware; picture tables of several monitors in one report |
| [`latency/`](latency/README.md) | Measures the delay of a monitor with a Mac and a phone's slow motion |
| `firmware-library/` | Where your firmware files go, and a catalogue of known ones by hash. No files included |
| `docs/` | The documentation |

What works, and for which monitors: [Features](docs/features.md) and [Firmwares](docs/firmwares.md).

## Monitors with this chip

Their firmware names an MStar chip of this kind. "File" means that the maker's update file was read; only the Dell UP2718Q was here as a real
monitor.

| Monitor | Chip | Confirmed by | What works here |
|---|---|---|---|
| [Dell UltraSharp UP2718Q](docs/dell-up2718q/index.md) | MST9U4 | File and own monitor | Everything, custom firmware included |
| [Dell UltraSharp UP3218K](docs/monitors/dell-up3218k.md) | MST9U4 | File | Reading; menus and buttons in the emulator |
| [KTC M27P20P](docs/monitors/ktc-m27p20p.md) | MST9U4 | File | Reading; menus and buttons in the emulator |
| [Cooler Master GP27U](docs/monitors/cooler-master-gp27u.md) | MST9U4 | File | Reading; menus and buttons in the emulator |
| [Dough (Eve) Spectrum One](docs/monitors/dough-spectrum-one.md), 1440p and 4K | MST9U4 | Files | Reading; main menu in the emulator |
| [Samsung Odyssey G5 LC34G55T](docs/monitors/samsung-odyssey-g5.md) | MST9U4 | Files | Reading; source list in the emulator |
| [LG 28MQ780](docs/monitors/lg.md) (DualUp) | MST9U4 | File | Reading; starts in the emulator, no menu |
| [LG 27GP950](docs/monitors/lg.md) | MST9U4 | File | Reading; starts in the emulator, no menu |
| [LG 27GL850](docs/monitors/lg.md) | MST9U5 | Part of a flash copy | Starts in the emulator, not completely |
| [HP U28 4K HDR](docs/monitors/hp-u28.md) | MST9U4 | File | Reading only: [its start-up code checks a signature](docs/signatures.md) |
| [Dell S718QL](docs/monitors/dell-s718ql.md) (projector) | MST9U3 | File | Reading; starts in the emulator, no menu |
| Dell U2718Q ([step by step](docs/examples/unknown-firmware.md)) | MST9U3 (inferred) | File | Reading; does not start completely in the emulator |

Reported by others, not checked here: **LG 27GN950** (AEON R2 processor, [source](https://github.com/xusheng6/aeon-r2-architecture)), **VLK
GB-27F165FF** ([source](https://github.com/memues/mstar-monitor-firmware-dumper)), and **HP M24fd** and **M27fd** with an older MStar chip
([source](https://fwupd.github.io/libfwupdplugin/genesys-README.html)).

**The same model name can hide different hardware**, and a brand uses several chip makers: the Dough Spectrum Black appears to have a Realtek chip. To
check yours, get its update file and run `mstarfw triage FILE`; look for `SoC MST9U…`. [How to go on](docs/start-with-your-monitor.md).

## Start

You need Python 3.15, Poetry and, for the emulator, Rust 1.98.1 ([setup](docs/setup.md)).

```sh
poetry install
poetry run mstarfw triage FILE      # what is in this firmware file, and what to run next
```

| You want to | Go to |
|---|---|
| Work on a monitor of your own, whatever its make | [Start with your monitor](docs/start-with-your-monitor.md) |
| Try something without a supported monitor or a firmware file | [What works without one](docs/start-with-your-monitor.md#without-a-monitor-or-a-firmware-file) |
| See what is known about a KTC, Cooler Master, Dough, LG, HP, Samsung or other Dell | [Other monitors](docs/monitors/index.md) |
| Write code for the monitor | [Compile your first function](docs/examples/first-function.md) |
| See how the Dell's colours were corrected | [How the calibration was reached](docs/dell-up2718q/calibration-story.md) |
| See what happens with a firmware nobody has looked at yet | [An unknown firmware, step by step](docs/examples/unknown-firmware.md) |
| Know whether your monitor could run changed firmware at all | [Signature checking](docs/signatures.md) |
| Learn about the subjects, or find other people's projects | [References](docs/references.md) |
| Find something nobody has worked out yet | [Open questions](docs/open-questions.md) |

## Licence

| Folder | Licence |
|---|---|
| Everything not named below, such as `mstarfw/`, `fwtool/` and `pm8051/` | [Apache License 2.0](LICENSE) |
| `emulator-rs/`, `mstar-py/` | Apache 2.0 or [MIT](LICENSES/MIT.txt), whichever you prefer |
| `emulator-rs/crates/mstar-gzip133/`, and the `gzip133` files in `mstarfw/src/mstarfw/codecs/` | As the folder around them; the parts from zlib keep [zlib's licence](THIRD_PARTY_NOTICES.md#zlib) |
| `compiler/patches/`, `compiler/Aeon/`, `compiler/Clang/`, `compiler/aeon-llvm/` | Apache 2.0 with [LLVM exceptions](LICENSES/LLVM-exception.txt), as LLVM itself |
| `scripts/roboto_letters.bdf` | [SIL Open Font License 1.1](LICENSES/OFL-1.1.txt), as the [font Roboto](THIRD_PARTY_NOTICES.md#roboto) |

Some parts come from other projects and keep their notices: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
