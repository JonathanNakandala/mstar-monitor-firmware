# Compile your first function for the monitor

From a few lines of C to code that runs inside the monitor's firmware, in the emulator. Nothing here reaches a monitor.

You need the [AEON compiler](../setup.md#the-aeon-compiler), which takes about half an hour to build. The second half also needs the
[emulator](../setup.md#required) and [Dell's update file](../firmwares.md#getting-a-firmware-file) for the UP2718Q, version M2T102, saved as
`firmware-library/up2718q.dat`. A full dump of your own monitor as `firmware-library/UP2718Q-full-1.bin` works too.

## Compile it

The monitor's main processor is an **AEON R2**. `examples/first-function/average.c` holds one function for it:

```c
unsigned average(const unsigned short *values, unsigned n) {
    unsigned sum = 0;
    for (unsigned i = 0; i < n; i++)
        sum += values[i];
    return n ? sum / n : 0;
}
```

```sh
B=${AEON_LLVM_BIN:-toolchain-work/llvm-build/bin}
mkdir -p out
$B/clang --target=aeon-unknown-elf -maeon-board=dell-up2718q -Os -Wall -c examples/first-function/average.c -o out/average.o
```

| Option | Why |
|---|---|
| `--target=aeon-unknown-elf` | The processor. Without it, clang compiles for your computer |
| `-maeon-board=dell-up2718q` | Required: which instructions may be used. [Other boards](../tools/compiler.md#boards-and-unconfirmed-instructions) work too |
| `-Os` | Small code. Room in the firmware is short |
| `-c` | Compile only. For a whole program that runs by itself, see [Hello world](hello.md) |

## Look at the result

```sh
$B/llvm-objdump -d out/average.o
```

```text
00000000 <average>:
       0: 20 80 60     	bn.beqi	r4,0x0,0x18
       3: 98 a0        	bt.movi	r5,0x0
       5: 88 c4        	bt.mov	r6,r4
       7: 08 e3 01     	bn.lhz	r7,0x0(r3)
       a: 8c a7        	bt.add	r5,r7
       c: 9c 62        	bt.addi	r3,0x2
       e: 9c df        	bt.addi	r6,-0x1
      10: 20 c3 de     	bn.bnei	r6,0x0,0x7
      13: 40 65 21     	bn.divu	r3,r5,r4
      16: 85 29        	bt.jr	r9
      18: 98 60        	bt.movi	r3,0x0
      1a: 85 29        	bt.jr	r9
```

* The first two arguments arrive in `r3` and `r4`, and the result goes back in `r3`. `r9` holds the address to return to.
* If `n` (`r4`) is 0, the first line jumps to `0x18`, which returns 0.
* `7` to `10` are the loop: read a number, add it, move on by two bytes, count down.
* Instructions take 2 bytes (`bt.`) or 3 (`bn.`); some others take 4.

This is an *object file*: code without a fixed address. To run, it has to be put somewhere in the firmware, and something has to
call it.

## Put a function into the firmware

```mermaid
flowchart TD
    C["Your C file"] --> O["Compiler:<br/>object file"]
    O --> L["Linker: gives it an<br/>address in unused space"]
    L --> J["Old function jumps<br/>to the new one"]
    J --> V{{"Same results<br/>as the old one?"}}
    V -- "no" --> X["Correct the C file"]
    V -- "yes" --> W["Walk through the menus<br/>in the emulator"]
```

`patchkit` does both. `examples/replace-a-function/` replaces a function that finds the highest set bit of a number. The C file:

```c
#include "stock_up2718q.h"

uint32_t floor_log2_fast(uint32_t x) {
    uint32_t n = 0;
    for (uint32_t s = 16; s; s >>= 1) {
        if (x >> s) {
            x >>= s;
            n += s;
        }
    }
    return n;
}
```

`stock_up2718q.h` declares functions of Dell's firmware, so that you can call them as `stock_NAME`. The description beside it says what
to do, and which inputs to try:

```toml
name = "example-replace-a-function"
description = "floor_log2_u32 replaced by a version that searches by halves; the same results are expected"
sources = ["floor_log2.c"]

[[replace]]
function = "floor_log2_u32"
with = "floor_log2_fast"

[[vector]]
function = "floor_log2_u32"
args = [255]
```

One command compiles it, links it into unused space in Dell's program, makes the old function jump to it, and tests it. Before the
first time, build four programs of the emulator.

```sh
(cd emulator-rs && cargo build --release --locked -p emu-cli --bin emu \
  --example menu_walk --example function_trace --example deflate_opt)
poetry run python -I compiler/patchkit/patch.py --setup     # once
poetry run python -I compiler/patchkit/patch.py examples/replace-a-function/patch.toml
```

## Read the report

Part of what it prints:

```text
 "size": {
  "cave_bytes": 37,
  "cave_free": 8851,
 ...
 "vectors": {
  "status": "pass",
  "vectors": 102,
  "vectors_differing": 0,
  "instructions_stock": 7268,
  "instructions_patched": 4692,
 ...
 "walk": {
  "status": "pass",
  "patched_code_reached": true,
 ...
 "result": "pass"
```

| Part | The question it answers |
|---|---|
| `size` | How much unused space does it take, and how much is left? |
| `vectors` | Does the new function give the same results and touch the same memory as Dell's, for each input? |
| `walk` | With the change in place, does the emulator go through nine menus as before, and was the new code run? |
| `result` | `pass`, `FAIL`, or `incomplete` when a check was skipped |

**Now break it on purpose.** Change `n += s` to `n += 1` and run it again. The result is `FAIL`, with the inputs that differ:

```text
"desc#4: result 0x7 -> 0x3 (`[check] result = \"differs\"` if meant)"
```

If a change is *meant* to differ, say so in the description, as the message suggests.

## Next

* [Find and fix a fault](find-and-fix.md): the same tools on a real fault of the firmware.
* [Function reference](../dell-up2718q/functions.md): which of Dell's functions you can call.
* [Add a menu row](index.md): the same tool, with five hooks and a text of your own.
* To run your code *around* a function instead of in its place, use `[[wrap]]` with `before`, `after` or `around`. See
  `compiler/patchkit/README.md`.
* [Compiler](../tools/compiler.md): what is supported and what is not.
* [What a passed test is worth](../how/patch-testing.md). A pass in the emulator does not make a change safe to write to a monitor.
