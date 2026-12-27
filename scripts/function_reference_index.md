# Function reference

The functions of the Dell UP2718Q's own program (stock M2T102): which ones a patch can call, and what an address in a listing belongs to.
The addresses are for this one program. They mean nothing in another version or another monitor.

* [Functions with a checked description](functions/checked.md): prototype, what it does, what it changes and where to call it from.
* The named rest, one page per part: see [the counts](#the-rest-by-part). Searching the site for a name or an address finds its row.
* Registers and instructions that appear in a listing: [register reference](../chip/register-reference.md),
  [instruction reference](../chip/instruction-reference.md).

The names are this project's own descriptions, not the chip maker's or Dell's. Part of them were found by comparing with the chip
vendor's libraries for related chips. **A name is not proof**: read the function before you rely on it.

## Call one from a patch

Include `stock_up2718q.h` and call `stock_` plus the name. This file asks whether a menu item has the focus:

```c
#include "stock_up2718q.h"

int has_focus(uint16_t window) { return stock_window_focus_get() == window; }
```

With the [compiler](../setup.md#the-aeon-compiler) built, save it as `out/has_focus.c` and run this in the repository folder. No firmware
file is needed: the linker file holds the addresses.

```sh
B=${AEON_LLVM_BIN:-toolchain-work/llvm-build/bin}
$B/clang --target=aeon-unknown-elf -maeon-board=dell-up2718q -Os -ffreestanding -I compiler/patchkit/stock \
  -c out/has_focus.c -o out/has_focus.o
$B/ld.lld -e has_focus -Ttext=0x375000 -T compiler/patchkit/stock/stock_up2718q.ld out/has_focus.o -o out/has_focus.elf
$B/llvm-objdump -d out/has_focus.elf
```

The listing has `bg.jal 0x297e9c`: the call to the stock function. This only builds the code. To put it into the program and check it
in the emulator, use `patchkit`: [Compile your first function](../examples/first-function.md#put-a-function-into-the-firmware).

Calling a function whose row has no prototype does not compile: the header declares it as `char[]`. Read it, work out the arguments, and
add an entry to `compiler/patchkit/stock/api.toml`.

## How arguments pass

| What | Where |
|---|---|
| Arguments | `r3`, `r4`, and on up to `r8`; further ones on the stack. Up to nine word arguments were checked |
| Result | `r3`; a 64-bit result takes a second register |
| Return address | `r9` |
| Kept across a call | `r1` (stack pointer) and `r10` to `r22`, as far as the functions run in the emulator showed |
| May change | `r3` to `r8`, `r23` to `r28` |

Small structures by value and some 64-bit and floating arguments are refused by the patch tool, because nothing in the stock program shows
how they pass. The full list is in the
[patch tool's description](https://github.com/JonathanNakandala/mstar-monitor-firmware/blob/main/compiler/patchkit/README.md#what-may-cross-between-patch-code-and-stock-code).

## A call at the wrong moment

> [!WARNING]
> A wrong call can hang the monitor. Buttons, menu and control messages all run in one loop: if anything in it does not return, all of
> them stop, while the picture stays. Dell's program switches the [watchdog](../chip/running.md#watchdog) off, so nothing restarts it
> until mains power is removed. Some calls can do worse than hang: rows marked ‡ drive the backlight.

* Menu functions read variables that only an opened menu page sets.
* Anything that waits for the timer, the drawing hardware or a chip on a bus does not belong in an interrupt.
* A passed test in the emulator is [not proof that a patch is safe](../how/patch-testing.md). The emulator has no timing.

Where a change of your own belongs: [What runs when](../architecture/what-runs-when.md).

## How sure

<!-- begin generated: confidence -->
<!-- end generated: confidence -->

On the pages for the rest, "Name rests on" says what the name was taken from: what the function was seen to do (*behaviour*), what it
looks like it does (*looks like it*), its place in a table of routines, texts it uses, the functions around it or its callers.

## The rest, by part

<!-- begin generated: counts -->
<!-- end generated: counts -->

A function with no name is only counted here. Its address can still be followed with `mstarfw code function` or Ghidra
([Finding code](../tools/finding-code.md)). **Protected, not described** covers copy protection, the secure processor and its mailbox,
keys and signatures, and power saving code that must not be patched: they are not listed and have no description.

The part a function belongs to is often a judgement. These counts come from the list `compiler/patchkit/functions.tsv`.

## Other variables

Declared in the header besides those on the [checked page](functions/checked.md#variables-and-tables).

<!-- begin generated: variables -->
<!-- end generated: variables -->

## A list like this for another monitor

No list here carries over: another firmware has its functions at other addresses, and may not have the same functions at all. For your
own monitor, the tools below give a start from the firmware file alone. None of them gives a checked list by itself.

| Step | Command or tool | Gives | Does not give |
|---|---|---|---|
| Where functions start | `mstarfw code starts FILE --tsv starts.tsv` | Address and size of each found function, named `fn_ADDRESS` | Names or meaning. Some starts are guesses |
| What one uses | `mstarfw code function FILE ADDRESS` | Callers, calls, texts and addresses it uses | What it does |
| Start from a text | `mstarfw code refs FILE "some text"` | The functions that use a menu text or message | Code that builds the address while running |
| The timer handler | `mstarfw code interrupts FILE` | The interrupt handler and tick counter | Other handlers |
| Proposals from the Dell | `mstarfw names transfer --from DELL --index compiler/patchkit/functions.tsv --to FILE` | Names of the Dell's functions that look like functions of yours. Needs Dell's file too | Proof. Only about 38 % of the Dell's program is shared with other makers' programs |
| Read the code | [Ghidra](../how/reading.md) with `mstarfw ghidra prepare` | Decompiled code to read and name by hand | A finished answer: it is the slow part |

See [Finding code](../tools/finding-code.md) and [An unknown firmware, step by step](../examples/unknown-firmware.md). What is missing for a
list like this one: a function index and names checked for that exact file, prototypes read and tried for that program, and an emulator
[board file](../tools/boards.md) to run them.
