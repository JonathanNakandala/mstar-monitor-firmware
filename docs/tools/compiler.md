# Compiler for AEON

The main processor of MStar monitor chips such as the MST9U4, AEON R2, has no known public C compiler. This project adds it to **LLVM**: `clang` compiles C,
`lld` links, `llvm-objdump` disassembles. [Building it](../setup.md#the-aeon-compiler) takes a while.

**Built somewhere else?** Name the folder that holds `clang` and `ld.lld` in `AEON_LLVM_BIN`: `export AEON_LLVM_BIN=/path/to/llvm-build/bin`. `aeon-cc`,
patchkit, the examples, the tests and `mstarfw doctor` then use it. Without it they look in `toolchain-work/llvm-build/bin`.

There are two ways to use it:

| You want | Use | Needs firmware |
|---|---|---|
| A whole program of your own, run in the emulator | `aeon-cc` ([below](#a-first-program)) | No |
| Code that goes into a monitor's firmware | `clang` with the board's name ([below](#example)), or [patchkit](#writing-a-patch) | For testing it |

## A first program

`aeon-cc` compiles and links for the board `aeon-r2-generic`, a machine that exists only in the emulator:

```sh
mkdir -p out
compiler/cc/aeon-cc -Os examples/hello/hello.c -o out/hello.elf
emulator-rs/target/release/emu run out/hello.elf
```

The output, an explanation and things to try: [Hello world](../examples/hello.md). The small library, the memory map and the exit codes are in
`compiler/cc/README.md`. The program prints through a port that no monitor has: **it is not for a monitor.**

## Example

One function, for the Dell:

```sh
printf 'int add(int a, int b) { return a + b; }\n' > out/add.c
B=toolchain-work/llvm-build/bin
$B/clang --target=aeon-unknown-elf -maeon-board=dell-up2718q -Os -c out/add.c -o out/add.o
$B/llvm-objdump -d out/add.o
```

The last command shows two instructions:

```
bt.add  r3,r4
bt.jr   r9
```

A slower walk through this, and on to code inside the firmware: [Compile your first function](../examples/first-function.md).

## Boards and unconfirmed instructions

`-maeon-board` is required. It says which instructions may be used. `compiler/targets/boards/` has one file per board.

| Board | What the compiler uses |
|---|---|
| `dell-up2718q` | Instructions that Dell's own firmware ran in the emulator |
| `aeon-r2-generic`, `ktc-m27p20p`, `cooler-master-gp27u`, `dough-spectrum-one`, `hp-u28`, `lg-28mq780`, `samsung-odyssey-g5` | Instruction forms found in every one of the 20 firmware images that were counted, from seven monitors |
| `bare-aeon`, `dell-up2718q-update`, `dell-up3218k`, `dell-up3218k-m2t102`, `lg-27gp950`, `lg-27gl850`, `dell-s718ql` | Nothing yet. They need the option below, with `T3` |

The other monitors appear to have the same processor, but **no compiled code has been run on a real one**. In the emulator, small functions ran
inside the firmware of four of them: [Try it with your own file](../other-work/index.md#try-it-with-your-own-file).

For two of them something is known from outside. Owners wrote assembly that ran on the real thing, and it passes arguments as the compiler does:
the first in `r3` on the [`lg-27gl850`](../other-work/lg-27gl850.md), the first two in `r3` and `r4` on the [`dell-s718ql`](../other-work/dell-s718ql.md). More arguments, 64-bit
values and most of the registers that functions must keep are assumed. A board file without a calling convention is refused.

An instruction outside the list stops the compiler with an error. To allow more, name the weakest evidence you accept:

```sh
$B/clang --target=aeon-unknown-elf -maeon-board=dell-up2718q -maeon-allow-unconfirmed=T2 -Os -c out/add.c -o out/add.o
```

| Value | Also allows instructions that |
|---|---|
| `T1` | stand in the board's firmware but were not run in the emulator |
| `T2` | the vendor's assembler accepts, and that do the same in the vendor's simulator and the emulator here |
| `T3` | are only listed in the vendor disassembler's opcode table |

That is fine for experiments in the emulator. Do not use it for code that goes into a monitor. A few instructions are banned for all
boards, whatever the option says.

## What is not supported

| C | What happens |
|---|---|
| Variable-length arrays, `alloca` | Refused |
| Computed `goto` (`&&label`) | The compiler crashes ("Cannot select") |
| `__builtin_return_address`, `__builtin_frame_address` | The compiler crashes |
| `__builtin_floor` and similar rounding built-ins | The compiler crashes ("unsupported library call") |
| `floor`, `sqrt`, `pow` and other maths functions | Not provided: the linker reports an undefined symbol |
| Atomic operations, `_Thread_local` | Refused; `_Thread_local` with a crash message |
| Inline assembly with operands | Refused. Without operands it works |
| Local variables of more than 32 KB in one function; a function of more than 30,000 bytes of code | Refused |
| Vector types (`vector_size`) | Work in part; the rest is refused or crashes |
| `malloc`, files, input | Not provided |

`float` and `double` work, through software routines.

## Writing a patch

`patchkit` (`compiler/patchkit/`) takes a short description and your C file. It links your functions in
place of, or around, functions of the Dell application, then compares stock and patched behaviour in the
[emulator](emulator.md). It needs [Dell's update file or your own dump](../firmware-files.md#update-file-or-full-dump), and four programs of the emulator: the `cargo build` line under
[Building the menu](../dell-up2718q/build-the-menu.md#1-build).

```sh
poetry run python -I compiler/patchkit/patch.py --setup     # once
poetry run python -I compiler/patchkit/patch.py my_patch.toml
```

Two further checks exist. A **patch linter** (`emulator-rs/crates/binlint`) reads a patched program's bytes and refuses,
among other things, changes to what the backlight drivers are sent. A **confidence grade** (`emulator-rs/crates/aeon-score`)
marks how well each instruction used is confirmed by the models. A grade says nothing about a real chip.

## The standby processor

The 8051 program appears to have been built with the commercial Keil compiler (inferred). Free **SDCC** can write code
for it too: eight stock routines rewritten in C behaved the same in the emulator over about 15,000 inputs, and new code
placed in both memory banks ran there (emulator). The code is not byte-identical, and whether a real monitor accepts it
is not known.

## Where the instruction set comes from

* **Names and encodings.** The 508 instruction forms are those of the opcode table in the vendor's own disassembler. They come from a public plugin
  for Binary Ninja, [aeon-r2-architecture](https://github.com/xusheng6/aeon-r2-architecture) (MIT licence). 108 of the 508 occur in the firmware
  files counted, 106 in the Dell's; the other 400 were never seen: [which instructions are used](../chip/instructions.md).
* **What they do.** Compared with the vendor's simulator, and with firmware running in the emulator here.
* **Relocation numbers** (how an object file marks addresses to fill in). Measured on what the vendor's assembler and linker write.
* **How functions call each other.** Read in Dell's firmware.

None of this proves that code is right on a chip. See [how it was tested](../how/patch-testing.md#the-compiler), and try it yourself with
[GCC's test programs](compiler-tests.md).

Calling functions of the stock firmware works for the Dell UP2718Q only.
