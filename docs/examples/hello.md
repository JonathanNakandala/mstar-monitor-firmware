# Hello world

Your first C program for an AEON R2, the kind of processor in these monitors. It runs on your computer, in the emulator. **It is not for a
monitor**: it prints through a port that no monitor has.

You need:

* the [compiler](../setup.md#the-aeon-compiler), which takes about half an hour to build;
* the [emulator](../setup.md#required), `emu`;
* no firmware file and no monitor.

Run everything from the repository's top folder.

## The program

It is in `examples/hello/hello.c`:

```c
#include <stdio.h>

int main(void) {
    printf("Hello from AEON, %d\n", 6 * 7);
    return 0;
}
```

## Compile and run

```sh
mkdir -p out
compiler/cc/aeon-cc -Os examples/hello/hello.c -o out/hello.elf
emulator-rs/target/release/emu run out/hello.elf
```

`aeon-cc` prints nothing when all went well. `emu` prints:

```text
emu: board aeon-r2-generic (exists only in the emulator, not a monitor)
Hello from AEON, 42
```

## What happened

* **The compiler** (`clang`, started by `aeon-cc`) turned the C file into AEON instructions. `aeon-cc` added start-up code and a small library with `printf`, and
  linked all of it into one program, `out/hello.elf`. `-Os` asks for small code.
* **The machine** is `aeon-r2-generic`: the processor, 6 MB of memory and two made-up ports. The first line of the output comes from the
  emulator and says so.
* **The text** gets out one character at a time. `printf` writes each to the address `0xa0ff0000`, and the emulator prints what arrives there.
* **The end** works the same way: what `main` returns is written to `0xa0ff0004`. The emulator stops and hands the number on as its exit status, 0 here.

## Try something

### Change it

Copy the program, then change the text and the number after `return` in the copy:

```sh
cp examples/hello/hello.c out/mine.c
```

```c
#include <stdio.h>

int main(void) {
    printf("Good morning, %d\n", 6 * 7);
    return 7;
}
```

```sh
compiler/cc/aeon-cc -Os out/mine.c -o out/mine.elf
emulator-rs/target/release/emu run out/mine.elf
echo $?
```

```text
emu: board aeon-r2-generic (exists only in the emulator, not a monitor)
Good morning, 42
7
```

`echo $?` shows the exit status of the last command. It has room for 0 to 255 only: `return 300;` gives 44, which is 300 - 256.

### Look at the instructions

```sh
B=${AEON_LLVM_BIN:-toolchain-work/llvm-build/bin}
$B/llvm-objdump -d --disassemble-symbols=main out/hello.elf
```

```text
00201030 <main>:
  201030: 1c 21 fc     	bn.addi	r1,r1,-0x4
  201033: 0d 21 00     	bn.sw	0x0(r1),r9
  201036: c0 60 04 01  	bg.movhi	r3,0x20
  20103a: fc 63 15 31  	bg.addi	r3,r3,0x1531
  20103e: 1c 80 2a     	bn.addi	r4,r0,0x2a
  201041: e4 00 06 c6  	bg.jal	0x2013a4
  201045: 98 60        	bt.movi	r3,0x0
  201047: 0d 21 02     	bn.lwz	r9,0x0(r1)
  20104a: 1c 21 04     	bn.addi	r1,r1,0x4
  20104d: 85 29        	bt.jr	r9
```

From left to right: the address, the bytes, the instruction. Three things to find:

* **There is no `6 * 7`.** The compiler worked it out: `0x2a` is 42. It goes into `r4`, the second argument.
* `r3`, the first argument, becomes `0x201531`: the address of the text. `bg.jal` then calls `printf`.
* `bt.movi r3,0x0` is `return 0`. Results go back in `r3`.

## If it does not work

| Message | Reason |
|---|---|
| `aeon-cc: error: no clang and ld.lld with the AEON target in .../toolchain-work/llvm-build/bin; set AEON_LLVM_BIN` | The compiler is not built, or is somewhere else. [Build it](../setup.md#the-aeon-compiler) or [say where it is](../setup.md#tools-you-already-have) |
| `no such file or directory: emulator-rs/target/release/emu` | The emulator is not built ([how](../setup.md#required)), or you are not in the repository's top folder |
| `ld.lld: error: cannot open output file out/hello.elf: No such file or directory` | The folder `out` is missing: `mkdir -p out` |
| `fatal error: 'stdio.h' file not found` | `clang` was called directly. `aeon-cc` is what adds the library |
| `error: call to undeclared function 'nope'` | The function does not exist here. The library is small: [what it has](https://github.com/JonathanNakandala/mstar-monitor-firmware/blob/main/compiler/cc/README.md#the-library) |
| `emu: stopped after 600000000 instructions (--limit) at pc 0x...` | The program did not end, perhaps because of an endless loop. The exit status is 124 |

## Next

[Compile your first function](first-function.md): the same compiler, now for the processor of a real monitor, and on to code inside its firmware.

What this C can and cannot do: [Compiler](../tools/compiler.md#what-is-not-supported).
