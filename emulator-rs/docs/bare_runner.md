# Running your own program

No firmware is needed for this. Two commands run a small AEON program:

| Command | For |
|---|---|
| `emu bare PROGRAM` | Tests: prints registers, memory and how the program ended, or runs a list of inputs |
| `emu run PROGRAM.elf` | Running a finished program: prints only the program's own text |

Try the example, whose source is beside it:

```sh
emulator-rs/target/release/emu bare emulator-rs/crates/emu-cli/tests/fixtures/bare/hello.bin
```

## The made-up board

`emu bare` uses the board `bare-aeon`. It is not a monitor: it has the processor and memory, and two ports that exist only in the
emulator.

| What | Address |
|---|---|
| Program, and where it starts | `0x00534000` |
| Memory | `0x00000000` to `0x0fffffff`, filled with `0x5a` |
| Stack pointer (r1) | `0x00800000`, growing down |
| Return address (r9) | `0x0fffffe0`: returning there ends the run |
| Console port | `0xa0ff0000`: each store prints its lowest byte |
| Exit port | `0xa0ff0004`: a store ends the run, and its value is the exit code |

There are no other registers and no interrupts. **No monitor has these two ports**: a program that uses them runs only here.

`aeon-r2-generic` is the same with programs at `0x00201000`, for finished programs.

## `emu bare`

```text
emu bare PROGRAM [--format auto|raw|elf] [--load ADDR] [--entry ADDR] [--sp ADDR] [--arg rN=VALUE]...
                 [--max-insns N] [--dump ADDR:LEN]... [--json]
```

A file is either raw bytes or an ELF32 program for the AEON machine type. Arguments go in r3 and up; the result is in r11.

| The run ended because | Exit status |
|---|---|
| The program returned (`park`) | 0 |
| It wrote the exit port (`exit`) | 0 if the code is 0, else 4 |
| It ran `--max-insns` instructions (default 10,000,000) | 3 |
| Of a fault: bad address, unknown instruction or register | 1 |
| The command line or the file is wrong | 2 |
| [`--abi-check`](abi_check.md) found a violation | 5 |

A division by zero jumps to address `0x200200`, where a program can put its own handler. Whether the real chip does this was not
checked.

`--json` prints one object with the schema `emu.bare/1`.

## Many inputs: `--vectors FILE`

The program is loaded once and run on every input, each time from a clean state.

```json
{"schema": "emu.vectors/1", "vectors": [
  {"id": "small", "args": {"r3": 2, "r4": 3}},
  {"id": "buffer", "args": {"r3": "0x600000"}, "memory": [{"addr": "0x600000", "hex": "01020304"}],
   "read": [{"addr": "0x600000", "len": 4}]}]}
```

A vector can have `args`, `stack` (words from the stack pointer up), `memory` (written before), `read` (reported after) and
`max_insns`. `preload` at the top is written before every vector. The same can be written as a table with tabs, whose first line
is `# emu.vectors/1`. The report is JSON, schema `emu.bare.vectors/1`, and the exit status is that of the worst input.

## `emu run PROGRAM.elf`

* Standard output is exactly the program's text; messages of the emulator go to standard error.
* The exit status is the program's own (its lowest 8 bits). 124 means that the instruction limit (`--limit`) was reached, 125
  that the emulator could not start or continue it.
* The board comes from a note in the ELF file: name `AEON`, type 1, content the board's id and `emulator only`, each ended by a zero
  byte. A file without it needs `--board`.
* `--stats` prints the number of instructions and the registers to standard error.

A file that is not ELF is treated as a firmware image.

## Not modelled

Caches, interrupts, timers and DMA.
