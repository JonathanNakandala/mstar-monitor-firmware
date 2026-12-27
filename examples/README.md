# Examples

Small, complete changes to copy from. Each folder has the source, how to build it and how to test it in the emulator.
**None of them writes to a monitor.** Run the commands from the repository root.

| Example | Shows | You need |
|---|---|---|
| [hello](hello/README.md) | A whole C program on a made-up board | Compiler, emulator. **No firmware** |
| [first-function](first-function/README.md) | Compile C for the monitor's processor and read the result | Compiler. **No firmware** |
| [ask-brightness](ask-brightness/README.md) | Send a control message to emulated firmware | Emulator, an **update file**: Dell's, or another monitor's that the README names |
| [script-the-emulator](script-the-emulator/README.md) | Drive emulated firmware from Python: press buttons, save menu pictures, read and change the brightness | Emulator, an **update file**: Dell's, or another monitor's that the README names |
| [change-one-character](change-one-character/README.md) | Change one character of a menu word | `mstarfw`, **Dell's update file** |
| [replace-a-function](replace-a-function/README.md) | Put your C in place of a function of the firmware | Compiler, emulator, **Dell's update file** or your own dump |
| [brightness-limit](brightness-limit/README.md) | A real fault, found, repaired and compared with stock | Compiler, emulator, **Dell's update file** or your own dump |
| [menu-row](menu-row/README.md) | Add a row to a menu | Compiler, emulator, **Dell's update file** or your own dump |
| [volume](volume/README.md) | **Emulator only.** A sound level that holds, stock and changed side by side | Compiler, emulator, **Dell's update file** or your own dump |
| [drawing](drawing/README.md) | **Emulator only.** Shapes, text, own letters, a slider, something that moves, on the menu layer | Compiler, emulator, **Dell's update file** or your own dump |
| [other-peoples-fixes](other-peoples-fixes/README.md) | Faults of other monitors, stock and repaired side by side | Compiler, emulator, an **update file** for a Samsung LC34G55T, LG 27GL850-B, Dough Spectrum One or Dell S718QL |

For the small standby processor (8051), in [pm8051/](../pm8051/README.md). These need SDCC and the emulator as a library:

| Example | Shows | You need besides |
|---|---|---|
| [light](../pm8051/README.md#a-first-program) | A whole small program: a button and a breathing light, on made-up hardware | Nothing |
| [compare](../pm8051/README.md#4-write-your-own-and-compare) | A routine in assembler, the same in C, and one with a mistake | Nothing |
| [hook](../pm8051/README.md#5-run-it-inside-the-program) | Your function, called by the Dell's standby program | A **full dump** of your own Dell |

Without a firmware file of your own: [An unknown firmware, step by step](../docs/examples/unknown-firmware.md) starts with a download from the maker.

"Dell" is the UP2718Q. "Dell's update file" is the one for its version M2T102, from
[Dell's page](../docs/firmwares.md#getting-a-firmware-file); no dump of a monitor is needed where it stands. No firmware is included:
[where to put yours](../docs/firmware-files.md). What the examples make from
it contains the maker's firmware too, so keep it to yourself.
