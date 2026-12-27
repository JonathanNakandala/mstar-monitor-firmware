# Code for the standby processor

Next to its main processor, the scaler chip has a small **8051**, which stays awake when the monitor sleeps. This folder lets you
write C for it, run it in the emulator, and read and compare the routines of your own monitor's standby program.
What that processor does: [The standby processor](../docs/standby/index.md).

> **Everything here runs on your computer. No changed standby program was ever tried on a real monitor.** A mistake in one can stop
> the monitor from waking or starting. The [flash tool](../docs/tools/flash-tool.md) refuses to write that area, and nothing here
> makes a file to flash.

| File | What it does | Needs |
|---|---|---|
| `examples/light/` | A whole small program: a button and a breathing light | SDCC, emulator |
| `examples/compare/` | A routine in assembler, the same in C, and the same with a mistake | SDCC, emulator |
| `examples/hook/` | A function to put into your own standby program | SDCC, emulator, a Dell dump |
| `sdcc8051.py` | Compiles and links | SDCC |
| `pm_explore.py` | Lists and disassembles the functions of your dump | Emulator, a dump |
| `pm_compare.py` | Runs an original routine and your C on the same inputs | SDCC, emulator |
| `pm_hook.py` | Puts your function into a copy in memory and runs it | SDCC, emulator, a dump |
| `mcu8051.py` | The emulated 8051, for your own scripts | Emulator |

No firmware is included, and no C made from a monitor's routines. Please keep it so: what you make from your dump is the maker's
program in another form, so keep it in `private/`, which git ignores.

## Set up

Run everything from the repository root. First the [general set-up](../docs/setup.md#required) (Python, Poetry, Rust), then:

1. **SDCC**, a free C compiler for small processors. This was made with version 4.6.0.

    | System | Command |
    |---|---|
    | macOS | `brew install sdcc` |
    | Debian, Ubuntu | `sudo apt install sdcc` (not tried here; the version may be older) |

2. **The emulator as a library**, which Python loads:

    ```sh
    (cd emulator-rs && cargo build --release --locked -p emu-ffi)
    ```

3. **Check**:

    ```sh
    sdcc --version                        # the list must contain mcs51: that is the 8051
    poetry run pytest pm8051/tests        # tests that need a Dell dump are skipped without one
    ```

The library is looked for in `emulator-rs/target/release`. `EMU_FFI_LIB` names another place. The tests look for a dump at
`firmware-library/UP2718Q-full-1.bin`, or where `PM8051_DUMP` points.

## A first program

`examples/light/light.c` switches a light between steady and breathing when a button is pressed. Its two registers are **made up**
(`board.h`); no monitor has them.

```sh
poetry run python pm8051/examples/light/light_board.py
```

```text
light.c is 393 bytes of 8051 code

 button    light (each character is 5 ticks)
 released  @@@@@@@@@@@@@@@@@@@@
 5 ticks   @
 released  @@@@@@@@@@@@@@@@@@@@
 held      @@@@##*+=-
 released  -:.___.:-==+*#@#*+==-:.___.:-==+*#@#*+==-:.___.:--=+*###*+==
 held      -:..@@@@@@
 released  @@@@@@@@@@@@@@@@@@@@
```

`@` is bright, `_` is dark. A press of 5 ticks is taken for a bouncing contact and ignored. Things to change: `STEADY` (how long a
press must last) and `STEP` (how fast the light breathes). `tests/test_light.py` then tells you which promise you broke.

How the emulator runs it: the program is loaded at code address 0, where an 8051 starts. `mcu.run(n)` executes `n` instructions and
lets the timers count; `mcu.poke` and `mcu.peek` are your hands on the registers. Time is counted in instructions, one timer count
for each, so do not read milliseconds out of it.

## Build settings

`sdcc8051.py` runs these for you, and leaves the listing (`.lst`) and map in a folder beside the result:

```sh
sdcc -mmcs51 --model-large --opt-code-size -c part.c
sdcc -mmcs51 --model-large --code-loc 0xC000 --xram-loc 0x7F00 --xram-size 0x80 part.rel -o part.ihx
```

| Setting | Meaning |
|---|---|
| `-mmcs51` | The 8051 family |
| `--model-large` | Arguments and variables go to *xdata*, the memory outside the processor. The 256 bytes inside are full in a real standby program |
| `--code-loc` | The first address of the code. A whole program starts at 0. Code beside another program goes into blank flash: `0xC000` is blank in the Dell's bank 0 |
| `--xram-loc`, `--xram-size` | Where the variables go, and how much room there is. The Dell's code was not seen to use `0x7F00` to `0x7F7F` |
| Banks | Not a compiler setting here. Your code sits in **one** bank, the one of the call that leads to it. SDCC's own bank switching follows other rules than the stock program and was not tried |

With `--code`, the tool also refuses two things that would go wrong without a message: variables with a starting value (the start-up code
that sets them never runs), and variables in the internal memory (they would overwrite the other program's).

## Your own monitor's program

### 1. Take it out of a dump

```sh
poetry run mstarfw pm info YOUR_DUMP
poetry run mstarfw pm extract YOUR_DUMP private/pm
```

This writes one file per bank, with **the areas that hold keys blanked**, and `pm.json`, which lists them. Leave the masking on. The
tools here do not list, change or run what is masked.

### 2. Find a function

```sh
poetry run python pm8051/pm_explore.py functions private/pm > private/functions.tsv
poetry run python pm8051/pm_explore.py show private/pm 0x1234
```

`0x1234` stands for an address from the table. The table gives size, number of callers and number of calls. Good first functions are
short, call nothing and are called often. `show` prints one with its callers, and marks jump targets with `>`.

On the Dell this finds about 900 functions: nearly all of the common code and bank 0. **Of bank 1 only a dozen**, because the
extraction keeps closed what it cannot show to be code. A monitor whose bank 1 does not look like the Dell's is shown without bank 1.

### 3. Follow it

Things to know when reading the listing:

* `movx` reaches xdata: below `0x4000` the chip's registers, above it memory (Dell). Port `P2` selects a further page of registers.
* `mov dptr,#x` followed by a jump to a shared stub is a call into another bank. `show` names the target.
* The other compiler passes the first argument in `R7` (one byte), `R6R7` (two) or `R4R5R6R7` (four), the most significant byte first.
  Further ones are often in fixed internal bytes, such as `0x70`. A result comes back in the same registers, or in the carry flag.

[Ghidra](https://ghidra-sre.org/) also reads 8051 code (language `8051:BE:16:default`): load `pm_bank0.bin` at address 0.

### 4. Write your own and compare

Describe the routine in a small file, for example `private/my-case.toml`. `examples/compare/case.toml` is one to copy.

| Setting | Meaning |
|---|---|
| `[original]` `at`, `bank` | Address and bank (0 if left out) |
| `args`, `returns` | Where they are: `"R7"`, `"R6R7"`, `"R4R5R6R7"`, internal bytes `"0x70 0x71"`, for a result also `"C"` (carry) or `"none"` |
| `keep` | Internal bytes that matter afterwards. Others are taken for scratch and not compared |
| `stack` | Where the stack starts. The Dell uses `0x88` |
| `[mine]` `source`, `function` | Your C. `code` and `xram` move it |
| `[values]` | Values to try often for a register or memory byte. All others are random |
| `[ram]` | The same for internal bytes. For a Dell routine that switches banks: `0x1F = [0]`, the number of the current bank |
| `[stubs]` | Routines not to run, only to note with their arguments. `returns` gives them a random result |

```sh
poetry run python pm8051/pm_compare.py private/my-case.toml --pm private/pm
```

Add `--dump YOUR_DUMP` if the routine calls into bank 1. Try it first with the example, which needs no dump:

```sh
poetry run python pm8051/pm_compare.py pm8051/examples/compare/case.toml       # 1000 same
```

Then set `source = "mistake.c"` in it, and see what a difference looks like:

```text
902 same, 98 different
first difference: input 1, step 3:
  original  call 0x180 0x01
  your C    result 0x01
```

Both run on the same random registers and memory. Every read and write outside the processor is compared in order, because
reading a hardware register can itself do something. "Same" means same **for the inputs tried**, on a model without timing or real
hardware.

To call an original routine from your C, put its arguments where it wants them. SDCC has the first argument in `DPL` (one byte),
`DPH:DPL`, `B:DPH:DPL` or `A:B:DPH:DPL`:

```c
static void arrived(unsigned char level) __naked {
    (void)level;
    __asm
        mov  r7,dpl
        ljmp 0x0180
    __endasm;
}
```

### 5. Run it inside the program

`pm_hook.py` points one call of your program at your function, then goes on to the routine that was called before. This runs on a Dell
UP2718Q dump; `0xAA31` is a call in its main loop, and the `--set` values are its buttons, released, and a request to sleep:

```sh
poetry run python pm8051/pm_hook.py --pm private/pm --dump YOUR_DUMP --site 0xAA31 \
    --source pm8051/examples/hook/hook.c --function on_pass \
    --set 0x0442=0xFF --set 0x3A20=0xFF --set 0x3A21=3 --set 0x3A22=0xFF --set 0x3A23=3 --set 0x5F8B=2@3000000
```

```text
your code: 119 bytes at 0xc000; the call at 0xaa31 went to 0x9c98
highest stack address: 0x9e before, 0x9e with your code
different (address, value) pairs written: 12942 before, 12942 with your code; 0 missing, 0 new
  passes     6c 01
  used       01
  last       03
  diary      03 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00
```

The function counted 364 passes of the main loop and saw the power byte become 3, "asleep". For another monitor, find a call in its
own main loop with `pm_explore.py`; Dell addresses mean nothing there.

What it would take beyond the emulator, and why nobody has: [Changing the standby program](../docs/standby/changing.md).
