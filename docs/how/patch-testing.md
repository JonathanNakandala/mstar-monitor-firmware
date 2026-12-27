# Testing patches and the compiler

A patch is compared with stock in the [emulator](../tools/emulator.md): the same buttons, messages and signals go to both,
and pictures, registers, settings and replies must be equal except where the patch says they may differ. None of this is a test on a monitor.

## Breaking patches on purpose

To see what a pass is worth, 15 working patches were damaged in 134 ways: a wrong constant, a swapped branch, an
overwritten register, an address off by one.

| Caught | Passed | Code never ran |
|---|---|---|
| 103 | 29 | 2 |

At least 5, and probably 11, of the 29 made no difference that anyone could see. Many of the others did something new
in a wrong way, such as drawing a new menu row badly, where the patch only said "this will look different". **The check
finds unintended changes. It cannot know whether the intended change is right.**

## Thousands of starts

Some faults need bad luck with timing. So the same scenario was run many times with small random changes: the timer's
speed, and when a cable is pulled or a button pressed. Each run is numbered and can be repeated exactly.

| Found this way | How often |
|---|---|
| The Dell sometimes never goes to sleep without a signal ([the standby race](../dell-up2718q/stock-faults.md#the-standby-race)) | 37 of 2,401 runs |
| A tap on Exit during start-up is missed while the panel powers up, for about a second | 144 of 301 taps. Holding the button works |

This project's own [loader](../dell-up2718q/custom-firmware.md#how-it-is-built) ran 800 sleep cycles this way without
giving up on a good copy.

A run that fails can be traced step by step. For the standby race that showed one routine setting a flag and another
clearing it 17 timer steps later, before anything had read it. Protecting the flag made all 37 runs sleep.

The Dell runs change the timer and the event times. A second processor running at its own speed was varied only for the KTC,
Cooler Master and Dough firmware.

## Damaged settings

1,669 made-up contents of the settings memory were tried, as an old or damaged monitor might have. **A single wrong byte in
the stored picture settings can stop the Dell from starting.** Stock has code to repair that byte, but at start-up it repairs
the record of one input four times instead of all four inputs once.

It happens before the menu runs, so a factory reset cannot be reached. The test monitor has a check for it ([what is
installed](../dell-up2718q/custom-firmware.md)).

## The compiler

The [compiler](../tools/compiler.md) was tested with random C programs. Each was built at six optimisation levels, run in
the emulator, and compared with the same program built for the PC.

The last round, 111,156 programs, found no fault. About 245,000 earlier ones found three, all fixed: a division moved ahead
of the test that protects it from dividing by zero, some constants with a wrong address, and `0.0 / x` becoming zero even
when `x` can be zero.

The `0.0 / x` fault is in LLVM itself, not in the AEON part. It also happens when building for a PC. The patches here
include a correction.

**84 functions of Dell's firmware were replaced** by new C versions, all at once. The nine-menu walk drew
the same pictures, and 23,875 direct comparisons showed no difference.

## Cutting the power during a write

The emulator can boot a copy of the whole 16 MiB flash from power-on, with a write cut off part-way. This shows which
interrupted updates would still start. It is a model: a real chip can leave cells in an undefined state, and the standby
processor, boot ROM and USB hub are not run.

| What was interrupted | Result (emulator) |
|---|---|
| A change of one or two 4 KB blocks of the main program | Every write order has moments where a cut leaves a monitor that does not start |
| Rewriting the main program while a second copy is set up to take over | Always starts |
| Damage in a data block that the start-up check does not cover | Some blocks make the main program hang |

The start-up check covers the program but not all the data, so "the checksum passed" does not mean the monitor will start.
The stock monitor has no second copy set up. See [Making flashing safe](../recovery.md).
