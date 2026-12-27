# Changing the standby program

What it takes to put code of your own into the [standby processor's](index.md) program: the compiler, the linking, the risks. The
commands are in `pm8051/README.md`.

> [!WARNING]
> Everything here was done **in the emulator only**. Whether the chip accepts a changed standby program has never been tried. A
> mistake there can stop the monitor from waking or starting, and then the way back may be a [chip
> programmer](../recovery.md). The flash tool does not write this area, on purpose.

## Two compilers

**Dell's program was very probably built with Keil C51**, a commercial compiler. No file says so. It is inferred from the machine
code: the start-up code, the way banks are switched, which registers carry arguments, and how repeated pieces are shared all have the
shape of that compiler's output. The version and settings are not known.

**This project uses [SDCC](https://sdcc.sourceforge.net/)**, which is free and open source. No Keil program was used or is needed.

They are **not equivalent compilers**. Both turn C into 8051 code, but not the same code, and the results do not fit together by
themselves:

| | Dell's program | SDCC, as set up here |
|---|---|---|
| First argument, one byte | `R7` | `DPL` |
| First argument, two and four bytes | `R6R7`, `R4R5R6R7` | `DPH:DPL`, `A:B:DPH:DPL` |
| Further arguments | Other registers, or fixed internal bytes | Fixed bytes in xdata |
| Result | `R7`, `R6R7`, `R4R5R6R7`, or the carry flag | `DPL`, `DPH:DPL`, `A:B:DPH:DPL`, or the carry flag |
| Variables | Mostly internal, functions share the same bytes (*overlay*) | In xdata, because the internal memory is taken |
| Pointers to "any memory" | One set of type marks | Another |
| Size | | 1.6 times as large for eight routines tried (1.3 with internal variables) |

So new code in SDCC is possible, but every border between the two needs a few lines that move the values.

## Matching or doing the same

Projects that turn old games back into C often speak of a **matching decompilation**. That is a stricter thing than what was done here:

| | Matching | Functionally equivalent |
|---|---|---|
| Test | Compile the C with the original compiler and settings: every byte is the same | Run both on many inputs: every visible effect is the same |
| Proves | The C stands for exactly this machine code, for all inputs | They agree **for the inputs tried**, as far as the test looks |
| Does not prove | That the names and the C are what the author wrote | Anything about other inputs, timing or real hardware |
| Needs | The same compiler, version and settings | Any compiler, and an emulator |

With SDCC a match is not to be expected. `pm_compare.py` is the second kind of test.

### What was shown

Eleven small routines of the Dell were rewritten in C, built with SDCC, and run beside the originals in the emulator. Ten are
functions, one is a block inside a larger function. With 1,500 to 2,500 inputs for each, in two memory settings, **no difference was
found**, and mistakes put in on purpose were. No routine came out with the same bytes. A few of the routines they call were replaced by
stand-ins, and registers were plain memory.

That C is a rewrite of Dell's program, so it is **not published here**. The tools are, with new examples, so you can do the same
with your own dump.

## Where SDCC code meets original code

| Watch | Because |
|---|---|
| Arguments | See the table above. A few lines of assembler per routine; `pm8051/README.md` has one |
| Shared internal bytes | The original compiler lets functions that never call each other use the same bytes. Call an original routine from an unusual place and it may overwrite a variable still in use |
| Registers | SDCC code may change all of R0 to R7. The hook tool saves and restores them |
| Bank | The stub that switches banks destroys `A`, `B`, `R0`, `DPTR` and the flags. So pass nothing in them to another bank, SDCC's first argument included |
| Bank number | Internal byte `0x1F` and xdata `0x1019` hold it (Dell). Never write them |
| Interrupts | Do not call SDCC code from one: its variables have fixed places, so it cannot be entered twice |
| Starting values | A variable with a starting value stays unset, as SDCC's start-up code never runs. The build refuses it |
| Library | Division, multiplication of larger numbers and some others pull in SDCC's library. The build shows what was added |

## Putting code into the program

What it takes on the Dell, as `pm_hook.py` does it on a copy in memory:

| Step | Dell |
|---|---|
| Find room for the code | Bank 0 is blank from `0xB176` (about 20,000 bytes), bank 1 from `0x930B` (about 27,900). The common part is full |
| Find room for variables | `0x7F00` to `0x7F7F` in xdata. Not used by the code found, untouched in the emulator runs |
| Choose a call | A 3-byte `lcall` in the main loop. Changing its address moves nothing else. One in the common part will not do: it also runs while the other bank is in |
| Lead it to your code | Save the registers, call your function, restore them, go on to the original routine |
| Reach the other bank | Load the address, jump to that bank's stub. Tried in the emulator with an earlier example, not part of the tool |

Tested: the hook example ran 4 million instructions in the Dell's program, a request to sleep included. The program wrote the same
values to the same places as without it, and the stack reached no higher (emulator).

**For a real monitor** these are open, and each is a reason to stop:

* **Is the program checked?** The [start-up check](../architecture/index.md#start-up) of the main program does not cover it, and no
  other check was found (code). That is not proof.
* **The write itself.** Changing the call means erasing and rewriting a 4 KB block of a program that the 8051 needs to start the
  monitor, while it may be running from the same flash.
* **The way back.** The usual way back needs a monitor that still answers. A broken standby program may leave none.

`mstarfw pm repack` can build a changed image for those with a programmer and a board to lose. It writes a file, no monitor.

## Ideas for a first change

"Risk" is what a mistake could do on a monitor, if somebody found a safe way to get it there. In the emulator all are harmless.

| Idea | Risk | Remark |
|---|---|---|
| Note why the monitor woke, for finding out why it wakes at night | Low to medium: only writes its own variables, but runs in the main loop | Close to the hook example. The main program can read xdata, so a menu could show it |
| Another breathing speed, or no light in standby | Medium: runs in an interrupt | The easiest to see |
| Ignore one reason to wake, such as a control message | Medium to high: leave the wrong one out and nothing wakes it | Keep the power button, always |
| USB on while switched off | High: power for outside devices, and what the board can take is not known | One routine decides it |
| Wake faster | Unknown | Nobody has measured where the time goes |
| Restart a main processor that hangs | High: a false alarm restarts the monitor for ever | Neither side has anything like it today |

A change to *when* the monitor sleeps belongs into the [main program](../dell-up2718q/custom-firmware.md).

## Licences

Not legal advice. This is what SDCC's own README (4.6.0) says:

* The compiler consists of parts under several free licences, mostly the GPL. That matters if you pass on SDCC itself.
* "The code or object files generated by SDCC suite are not licensed": what it makes from your C is yours.
* Most of its library is under the GPL with an exception that allows linking it into programs under any licence. If you use it, look at
  the files that were added. The parts for Microchip PIC processors are different, and not used here.

A changed standby program still contains the maker's code. Building it does not give you the right to pass it on. The same goes for C
that you worked out from the maker's routines.
