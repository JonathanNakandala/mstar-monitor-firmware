# Reading the firmware

The Dell's main program is about 2.5 MB of machine code and data, with no function names, for the
[AEON R2](../glossary.md) processor. This is what helps, most useful first.

## Where the instruction table comes from

The [emulator](../tools/emulator.md) and the [compiler](../tools/compiler.md) know 508 forms of instructions. The table was taken
from a public plugin for the Binary Ninja disassembler, [aeon-r2-architecture](https://github.com/xusheng6/aeon-r2-architecture)
(MIT licence), which read it out of the chip vendor's own disassembler. Only 108 of the forms were seen in the 20 firmware
programs examined ([which](../chip/instructions.md)). The other 400 are known from the vendor's tool alone, and whether a chip runs them is not known.

## Get the load address right

The code only makes sense if you know where in memory it runs. A wrong address can look plausible, because calls between
nearby functions are relative and still fit, but every fixed address then points to the wrong place and data is listed
as functions.

Good signs that the address is right: pointers in tables land on the first instruction of functions, and pointers to text
land on the first letter.

## Check the disassembler against something else

The public Ghidra module for AEON decoded the length of almost every instruction correctly. **What some of them do** was
wrong. An old simulator from the chip vendor's compiler package was run in a closed container, and 112 instructions were
executed in both.

| | Before | After fixing the module |
|---|---|---|
| Instructions that behave differently from the simulator | 34 of 110 tested | 0 of 112 |
| Instructions in the program that read differently | 5,572 of 285,634 | 8, most or all of them data |

| Error | Effect on the decompiled code |
|---|---|
| A signed 16-bit load was read as unsigned | Tests for a negative value were removed as impossible |
| One rare byte load was not known | The load vanished, and with it about half of one dimming function |
| Add and subtract did not pass on the carry | 64-bit arithmetic was wrong |
| Negative constants in some comparisons | The wrong number was compared |

Such errors are hard to see: a decompiler turns a wrong instruction into clean, wrong code. [Getting set
up](../setup.md) says where to get the corrected module.

In addition, 61 arithmetic and comparison instructions were compared by **proof** instead of by examples: two solvers
showed that the emulator and the Ghidra module give the same result for every possible input (division by zero left
out). Deliberate errors were then put in, to check that the method notices them. This shows that two models agree, not
that the chip does the same.

## Finding names

| Source | What it gave |
|---|---|
| Debug messages left in the program | A few names, and good hints of what a function is for |
| Comparing with the chip vendor's own library for related chips, which still has its names | The most. With all sources together, 412 of 4,165 functions are known with high confidence and 1,703 with medium: [how much is understood](../dell-up2718q/inside-the-program.md#how-much-is-understood) |
| Another monitor's firmware (LG 28MQ780) | 2,414 matching functions, but hardly any new names |
| Dell's updater for the Mac | Its function names are still in the file, which made the flash route over USB readable |

To match functions, addresses and call targets are masked out and the remaining instructions are compared, first exactly
and then roughly. Functions called in the same order by a matched pair are then matched too. A sample of 60 high-confidence
matches was checked by hand and none was refuted.

The names used here and in the tools are this project's own, not the vendor's.

**Matching finds counterparts, not names.** The LG file has no more names in it than the Dell file. It is still useful:
where two copies of the same function differ, the difference is usually a setting of the board.

Dell's program was built with a port of the GCC 4.1.2 compiler for this processor: its library code is byte for byte what
that build produces (code; that Dell's own code used the same compiler is inferred). A newer 4.4.4 version does not
reproduce the bytes.

## The compressor

A changed program has to be compressed again, and a different compressor gives a different file even for unchanged input.
Tests on 123 compressed blocks from Dell, LG and Dough firmware showed that the stock compressor is **gzip 1.3.3 at its
highest setting**. The [firmware tool](../tools/firmware-tool.md) contains an altered version of [zlib](https://zlib.net)
that gives all 123 blocks byte for byte. It has no code of gzip. One detail had to be imitated to get there: at the very
end of its input, the old gzip compares with leftover bytes from earlier.

So an unpacked and repacked file is identical, and any difference is one you made.

It also shows the cost of a change. Changing a few bytes and compressing normally changes about 300 sectors of flash,
nearly the whole program. A second encoder keeps the stock data and re-encodes only small windows around the change. Three
example patches then changed 3, 3 and 4 sectors, one of which holds the checksum (emulator).

**If a changed program no longer fits its place**, a better compressor helps. The project has one that packs the Dell's program into
1,159,368 bytes instead of 1,223,662, about 5 % less, in the same format. In one test the changed program was 42 bytes too long when packed
the stock way; packed with this one it fitted, started in the emulator and showed the same menus as stock. The price: nearly the whole
program in flash changes, and unpacking takes about 20 million more instructions at start-up. It was never written to a monitor. The
code is `emulator-rs/crates/emu-deflate`, with `deflate_opt` in `emulator-rs/crates/emu-cli/examples/` to try it on a file.

## Rewriting it, to test the notes

A description of a function can be wrong without anyone noticing. As a test, selected backlight, brightness and HDR
functions were **written again in C from the notes**, compiled, and run beside the stock function on the same inputs.
After corrections all 19,930 cases agreed. Before, the notes were wrong in several places, among them:

* A status value for "power limited" is set, and then always overwritten. The firmware never reports it.
* One smoothing filter spreads light in square rings, not round ones. Dell does not use that filter by default.
* One HDR function overflows 32 bits for some inputs. Stock settings probably never reach them (inferred).
