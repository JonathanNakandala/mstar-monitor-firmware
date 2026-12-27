# Open questions: the chip and the tools

Unanswered questions about the MStar scaler chip and the tools for its firmware.

Part of [Open questions](../open-questions.md). The shorter list of plain unknowns about the chip is on
[the chip family page](../chip/family.md#what-is-still-not-known).

## The chip

### Features nobody switches on

* **What it is.** The chip has blocks that the Dell leaves off: dynamic contrast, [pixel
  compensation](backlight-and-panels.md#pixel-compensation), finer zone statistics.
* **Known.** Their code or tables are present (code). The KTC and Cooler Master seem to use dynamic contrast (inferred).
* **Not tried.** Whether each block works in the Dell. Being present in the code proves nothing about the silicon.
* **Useful for.** Owners of a simple monitor on the same chip, if its maker left something out.
* **First step.** Compare which blocks two firmwares set up, in the emulator.

### What the picture registers mean

* **What it is.** About one register entry in five is understood by itself. Most of the rest is known only by its block.
* **Known.** The [count and the list of blocks](../chip/registers.md#how-much-is-understood). The video scaler is the weakest part.
* **Not tried.** Using several firmwares to sort them: a register that differs only between panels is probably about the panel (guess).
* **Useful for.** All monitors on this chip, as the register layout is shared.
* **First step.** Compare the registers two firmwares write in the emulator. Do not probe a real monitor: [a wrong
  read froze it](../chip/registers.md#registers-that-are-dangerous-to-read).

### Which instructions the processor has

* **What it is.** The vendor's assembler knows floating-point, vector and signal instructions. No firmware read uses them.
* **Known.** 106 instruction forms appear in all 20 programs compared, from seven monitors: [the list](../chip/instructions.md).
* **Not tried.** Running one of the unused ones. If the chip lacks it, the program stops.
* **Useful for.** Faster dimming or picture code of your own. Compiled code does not need them.
* **First step.** None is safe on a monitor whose recovery is not proven. The emulator cannot answer it.

### The standby processor

* **What it is.** The small 8051 reads the buttons, drives the light and wakes the monitor. Much annoying behaviour lives there: slow
  waking, lost standby, USB off in standby.
* **Known.** Eleven of its routines were rewritten in C with the free SDCC compiler and behaved the same in the emulator.
* **Not tried.** Any changed program on a real chip. Nor its answers in standby, which were never observed.
* **Useful for.** Owners of a monitor that wakes by itself or does not sleep.
* **First step.** `emu pm`, which runs its scenarios on a Dell image, and the examples in `pm8051/`: [The standby processor](../standby/index.md).

### The secure processor

It exists and it is closed. It handles copy protection, and this project does not open, run or describe it. There is nothing to pick up
here.

### Speed and memory

* **What it is.** How fast the main processor runs, and how much memory bandwidth the picture leaves over.
* **Known.** Eight possible clock rates, 108 to 345 MHz (code). Which one is used was never read.
* **Not tried.** Any timing on the chip.
* **Useful for.** Judging whether heavier dimming or more windows can work at all.
* **First step.** Find where your firmware chooses the rate, by reading the code. Reading it back from a chip is not needed for that.

### After a crash

* **What it is.** If the main program hangs, only pulling the plug helps.
* **Known.** The chip has a watchdog, a timer that restarts a stuck processor. Dell switches it off (code).
* **Not tried.** Switching it on. A watchdog set too short would restart the monitor for ever.
* **Useful for.** Anyone who runs code of their own on a monitor.
* **First step.** Look whether another maker's firmware feeds it. `emu --watchdog` models it.

## Emulator and compiler

### Are the emulated menus true?

* **What it is.** The emulator draws menus for several monitors. No picture was ever compared with a photo of the real menu.
* **Known.** The letters and layout look right. On the KTC and Cooler Master the order of red, green and blue is inferred.
* **Not tried.** The comparison.
* **Useful for.** Every monitor in [the list](../osd/emulation.md#which-menus-open). It needs an owner with a camera and no skill.
* **First step.** Open a menu page on your monitor, photograph it, and draw the same page with the [emulator](../osd/tools.md).

### Menus that do not open yet

* **What it is.** Some firmware runs but its main menu was not reached.
* **Known.** KTC and Cooler Master show only the shortcut menus, Samsung the source list. LG and HP draw nothing
  ([details](../osd/emulation.md#which-menus-open)).
* **Not tried.** On most of them: finding which hardware answer is missing.
* **Useful for.** Owners of these monitors. A menu that opens is the best way into the code.
* **First step.** `emu discover`, as in [Adding a monitor](../tools/add-monitor.md).

### What is not modelled

* **What it is.** The emulator has no picture, no real time, no data cache and few interrupts.
* **Known.** [What it does and does not emulate](../tools/emulator-coverage.md).
* **Not tried.** A model of the scaler and colour blocks that turns register values into a picture. It would show a wrong table
  before it reaches a monitor.
* **Useful for.** Everyone changing colour, scaling or HDR.
* **First step.** One block: take the matrix and curves the firmware loads and apply them to a test picture in Python.

### C code on other boards

* **What it is.** The compiler builds for other boards with the instruction forms that all of them have in common. Small functions ran
  inside four other firmwares, in the emulator only.
* **Known.** All seven MST9U4 monitors compared use the same 106 common instruction forms, so the processor is probably the same
  (inferred).
  [Four examples](../other-work/index.md#try-it-with-your-own-file) replace or call a few functions in Samsung, LG 27GL850, Dough and S718QL firmware.
* **Not tried.** Compiled code on any real monitor but the Dell. A larger program inside another firmware. KTC, Cooler Master and HP: nothing at all.
* **Useful for.** Anyone who wants a change of their own on a KTC, LG, Dough, Samsung or HP.
* **First step.** Compile a function for [your board](../tools/compiler.md#boards-and-unconfirmed-instructions) and check it with
  `emu bare --abi-check`. Then copy the way `examples/other-peoples-fixes/check.py` puts one into a running firmware.

### Naming functions automatically

* **What it is.** Work on a new firmware starts with thousands of functions without names.
* **Known.** Only about 38 % of the Dell's program is shared with the other makers' (code). `mstarfw names transfer` proposes names from
  one image to another where the code matches.
* **Not tried.** Matching by behaviour: run both functions in the emulator on the same inputs and compare the results.
* **Useful for.** Every new monitor.
* **First step.** Name a few functions in one image and see how many `mstarfw names transfer` finds in another.
