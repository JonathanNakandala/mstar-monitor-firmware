# Examples

Small, complete changes in the `examples/` folder. Each has its source and a README with the commands to build it and test it in
the emulator. **None of them writes to a monitor.**

| Folder | Shows | You need |
|---|---|---|
| `examples/hello/` | A whole C program on a machine that exists only in the emulator. **Start here**: [Hello world](hello.md) | Compiler, emulator. **No firmware** |
| `examples/first-function/` | Compile C for the monitor's processor. [Tutorial](first-function.md) | [Compiler](../setup.md#the-aeon-compiler). **No firmware** |
| `examples/ask-brightness/` | Send a control message to emulated firmware and read the answer | [Emulator](../setup.md#required), an **update file**: Dell's, or another monitor's that its README names |
| `examples/script-the-emulator/` | Drive emulated firmware from Python: press buttons, save menu pictures, read and change the brightness | Emulator, an **update file**: Dell's, or another monitor's that its README names |
| `examples/change-one-character/` | Change one character of a menu word. [Step by step](../tools/first-patch.md) | [Firmware tool](../tools/firmware-tool.md), **Dell's update file** |
| `examples/replace-a-function/` | Put your C in place of a function of the firmware. Second half of the [tutorial](first-function.md#put-a-function-into-the-firmware) | Compiler, emulator, **Dell's update file** or your own dump |
| `examples/brightness-limit/` | A real fault of the firmware, found, repaired and compared with stock. [Step by step](find-and-fix.md) | Compiler, emulator, **Dell's update file** or your own dump |
| `examples/menu-row/` | Add a row with a setting to a menu | Compiler, emulator, **Dell's update file** or your own dump |
| `examples/volume/` | **Emulator only, never on a monitor.** A [sound level](../chip/picture-hardware.md#sound) that holds, stock and changed side by side | Compiler, emulator, **Dell's update file** or your own dump |
| `examples/drawing/` | **Emulator only.** Shapes, text, own letters, a slider, something that moves, colour gradients, on the menu layer. [Pictures](../osd/demos.md) | Compiler, emulator, **Dell's update file** or your own dump |
| `examples/other-peoples-fixes/` | Faults that owners of other monitors repaired, stock and repaired side by side. [About their work](../other-work/index.md) | Compiler, emulator, an **update file** for a Samsung LC34G55T, LG 27GL850-B, Dough Spectrum One or Dell S718QL |

"Dell" is the UP2718Q, and "Dell's update file" the one for its version M2T102, [from Dell's page](../firmwares.md#getting-a-firmware-file).
[Where to put firmware files](../firmware-files.md).

## An unknown firmware

[An unknown firmware, step by step](unknown-firmware.md) takes an update file that the project has no board file for, and runs the commands until they lead no further.

## The standby processor

The small [8051](../standby/index.md) that is awake while the monitor sleeps has examples of its own, in `pm8051/examples/`. They run in the emulator only. **No changed
standby program was ever tried on a real monitor.** You need [SDCC](../setup.md#sdcc-c-for-the-standby-processor) and the emulator built as a library: `pm8051/README.md`,
which also has the commands.

| Folder | Shows | You need besides |
|---|---|---|
| `pm8051/examples/light/` | A whole small program: a button switches a light between steady and breathing. Its hardware is made up | Nothing |
| `pm8051/examples/compare/` | A routine in assembler and the same in C, run on 1,000 random inputs. A third version has a mistake, to see it found | Nothing |
| `pm8051/examples/hook/` | A function of your own called from the main loop of the Dell's standby program. It notes when the monitor goes to sleep | A **full dump** of your own Dell UP2718Q |

## Larger examples

The code that runs on the test monitor is built the same way: the loader, the custom menu and the calibration code are in
`firmware/`, and each change to Dell's firmware is a [recipe](../dell-up2718q/patch-recipes.md). It is source code only. No built
files are included.

## For another monitor

| Example | What changes |
|---|---|
| Compile a function | [The board name](../tools/compiler.md#boards-and-unconfirmed-instructions) |
| Ask for the brightness | The emulator must boot the firmware and know [where it keeps its messages](../start-with-your-monitor.md#4-try-control-messages) |
| Drive the emulator from Python | Nothing for the monitors whose menu and messages the emulator knows. The example's README lists them |
| Change a character | A patch for your file, with its own hash and place. `mstarfw where` finds the place |
| Replace a function, repair a fault, add a row, draw | These are for the Dell only: the list of the firmware's functions and the test runs are made for it. `examples/other-peoples-fixes/` shows how to put C into other firmwares by hand, in the emulator |
