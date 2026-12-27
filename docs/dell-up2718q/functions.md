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

| How sure | Meaning | Functions |
| --- | --- | --- |
| tested | New C with this prototype behaves the same as the function in the emulator | 95 |
| exercised | Run in the emulator with these arguments; the results agree with what is described | 20 |
| read-high | Prototype read from the code; not run by itself | 11 |
| read-medium | As read-high, with more left open | 5 |
| name-high | Name and address only; the name is well supported | 2 |
| name-medium | Name and address only. A fair name; parts of it may be wrong | 870 |
| name-low | Name and address only. A guess | 1,102 |
| name-none | Name and address only; how the name was chosen is not recorded | 28 |

<!-- end generated: confidence -->

On the pages for the rest, "Name rests on" says what the name was taken from: what the function was seen to do (*behaviour*), what it
looks like it does (*looks like it*), its place in a table of routines, texts it uses, the functions around it or its callers.

## The rest, by part

<!-- begin generated: counts -->

| Part | Checked description | Named | No name, only counted | Protected, not described |
| --- | --- | --- | --- | --- |
| [Menu logic](functions/menu.md) | 7 | 491 | 113 | 0 |
| [Menu drawing](functions/drawing.md) | 3 | 113 | 124 | 1 |
| [Fonts](functions/drawing.md) | 0 | 28 | 19 | 0 |
| [Video path](functions/video.md) | 0 | 375 | 97 | 0 |
| [Video timing](functions/video.md) | 0 | 107 | 41 | 0 |
| [Colour and HDR](functions/colour.md) | 2 | 383 | 88 | 0 |
| [Calibration](functions/colour.md) | 0 | 53 | 0 | 0 |
| [Inputs](functions/inputs.md) | 0 | 177 | 162 | 18 |
| [Control messages](functions/inputs.md) | 0 | 48 | 6 | 0 |
| [Hardware access](functions/hardware.md) | 0 | 113 | 282 | 3 |
| [Flash chip](functions/hardware.md) | 0 | 38 | 12 | 0 |
| [Settings memory](functions/hardware.md) | 0 | 39 | 14 | 0 |
| [Start-up](functions/system.md) | 0 | 17 | 36 | 1 |
| [Memory](functions/system.md) | 1 | 3 | 13 | 0 |
| [Unpacking](functions/system.md) | 0 | 6 | 21 | 0 |
| [C library](functions/system.md) | 0 | 33 | 57 | 0 |
| [Timers, interrupts and locks](functions/system.md) | 1 | 12 | 23 | 0 |
| [Dispatch](functions/system.md) | 0 | 2 | 13 | 0 |
| [Debug printing](functions/system.md) | 0 | 3 | 6 | 0 |
| [Fault handling](functions/system.md) | 0 | 2 | 0 | 0 |
| [Sound](functions/system.md) | 0 | 22 | 9 | 0 |
| [Part not known](functions/unsorted.md) | 3 | 51 | 710 | 11 |
| Secure or power saving | 0 | 0 | 0 | 152 |
| **All** | **17** | **2,116** | **1,846** | **186** |

<!-- end generated: counts -->

A function with no name is only counted here. Its address can still be followed with `mstarfw code function` or Ghidra
([Finding code](../tools/finding-code.md)). **Protected, not described** covers copy protection, the secure processor and its mailbox,
keys and signatures, and power saving code that must not be patched: they are not listed and have no description.

The part a function belongs to is often a judgement. These counts come from the list `compiler/patchkit/functions.tsv`.

## Other variables

Declared in the header besides those on the [checked page](functions/checked.md#variables-and-tables).

<!-- begin generated: variables -->

| Address | Name | How sure | Type |
| --- | --- | --- | --- |
| `0x3bdf6c` | `stock_ld_config_block` | exercised | `uint8_t[0x50]` |
| `0x3be35a` | `stock_ld_led_packet` | exercised | `uint8_t[800]` |
| `0x3be6ee` | `stock_ld_packet_map` | exercised | `uint16_t[384]` |
| `0x3bea76` | `stock_ld_level16` | exercised | `volatile uint16_t` |
| `0x3bea78` | `stock_ld_power_budget` | exercised | `volatile uint32_t` |
| `0x3bef14` | `stock_source_records` | read-high | `struct stock_source_record[]` |
| `0x3bfd70` | `stock_settings_base` | read-high | `uint8_t *const` |
| `0x469cd4` | `stock_heap_break` | read-high | `uint32_t` |
| `0x46ba06` | `stock_ld_tick_flag` | exercised | `volatile uint8_t` |
| `0x4752f0` | `stock_ld_context_ptr` | read-high | `struct stock_ld_context *` |
| `0x483770` | `stock_tick_ms` | read-high | `volatile uint32_t` |
| `0x487af0` | `stock_port_records` | read-high | `struct stock_port_record[]` |
| `0x487c90` | `stock_pipe_records` | read-high | - |
| `0x4ed730` | `stock_ld_config_ptr` | read-high | `struct stock_ld_config *` |
| `0x4ed96c` | `stock_window_records` | read-high | `struct stock_window_record[]` |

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
