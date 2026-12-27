# aeon-cc: C programs without firmware

`aeon-cc` compiles and links C files into one ELF program, and `emu run` runs it. You need the compiler and the emulator
([setting up](../../docs/setup.md)) and no firmware.

```sh
compiler/cc/aeon-cc -Os examples/hello/hello.c -o out/hello.elf
emulator-rs/target/release/emu run out/hello.elf
```

[Hello world](../../examples/hello/README.md) shows the output. `aeon-cc --help` lists the options.

## The generic board

`aeon-r2-generic` is not a monitor. "Generic" means common to the MST9U4 monitors whose firmware was read.

| What | Value | How sure |
|---|---|---|
| Instructions | only forms found in every firmware image that was counted | counted by name; the operand ranges were checked on the Dell UP2718Q only |
| Argument registers, stack rules | r3 to r8, result r3, return address r9, stack r1 | read in Dell UP2718Q code |
| Program | from `0x00201000` | chosen |
| Stack | 48 KiB, ends at `0x00800000` | chosen |
| Console and exit port | `0xa0ff0000`, `0xa0ff0004` | devices of the emulator, not hardware |
| Interrupts, caches, monitor registers | none | |

That a program works here says nothing about its speed or its behaviour on a real chip.

## The library

| Header | Functions |
|---|---|
| `stdio.h` | `printf`, `vprintf`, `puts`, `putchar` |
| `stdlib.h` | `exit` |
| `string.h` | `memcpy`, `memmove`, `memset`, `memcmp`, `strlen`, `strcpy`, `strcat`, `strcmp` |
| `board.h` | the addresses of the board |

`printf` knows `%d %i %u %x %c %s %%`, a width, a leading 0, and `l` and `ll`. It has no floating point conversions.
64-bit integers, `float` and `double` work in calculations. There is no `malloc`, no input and no files.

Your C files are compiled as hosted C, so a `main` without a `return` ends with 0. `-ffreestanding` turns that off.
Calls to library functions are kept as written (`-fno-builtin`).

Some C does not work: [what is not supported](../../docs/tools/compiler.md#what-is-not-supported).

The stack is aligned to 4 bytes. `_Alignas` on a local variable, or in its type, is honoured. A `long long` or `double`
variable without it is only aligned to 4 bytes, although `_Alignof` says 8.

### Floating point

Results round to nearest, ties to even. Some details come from the firmware routines that the library was compared with:

| Where | Difference from the standard (IEEE 754) |
|---|---|
| `unsigned int` to `float` | correct here. Boards without `"soft_float": "ieee"` in their data lose the lowest bit of values from 2^31 up before rounding |
| NaN results of `float` | bit 20 is set, not bit 22 (the quiet bit), so 0.0f/0.0f is `0x7f900000`. `double` uses the right bit |
| Minus a NaN | also sets that bit, instead of only changing the sign |
| Which NaN comes back | the first operand's. Its sign after a multiplication is the sign of the product |
| Negative value to an unsigned type | C leaves it undefined; here it gives the bits of the negative number, limited to the range |
| Exceptions, rounding modes | none |

## Exit status of `emu run`

| Status | Meaning |
|---|---|
| the program's code | `main` returned it, or `exit` was called (the low 8 bits) |
| 124 | the instruction limit was reached (`--limit`, default 600 million) |
| 125 | the emulator could not start or continue the program; the reason is on stderr |

The emulator does not notice a stack that grows into the program. A program that calls itself without end can
therefore stop with a confusing message.

## Boards

`aeon-cc --list-boards` prints the boards it can build for, today only the generic one. The other boards in
`compiler/targets/boards/` describe monitors: they have no memory map for programs without firmware, and some have no known calling
convention.

The addresses are written once, in `emulator-rs/data/boards/aeon-r2-generic.json` and
`compiler/targets/boards/aeon-r2-generic.json`. After a change, run
`poetry run python compiler/targets/targets_cli.py --generate` and build the emulator again.
