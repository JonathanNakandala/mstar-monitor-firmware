# GCC's C torture tests on this compiler

GCC, the GNU compiler, comes with about 1,800 small C programs that check whether a compiler produces correct code.
This folder has a script that fetches them and a script that runs them with **this project's** compiler, in **this project's** emulator.
You do not need a monitor or any firmware.

## Quick start

You need git, this project's [compiler](../../docs/setup.md#the-aeon-compiler) and the `emu` program. Run the commands in `compiler/torture/`.

```sh
./setup.sh                                  # once: fetches the tests, about 30 MB on disk
python3 torture.py run --json results/today.json
```

`setup.sh` can be run again at any time. It then only checks that the files are complete and unchanged.
Without a network it says so and installs nothing. `--mirror` uses GCC's copy on GitHub.

The compiler is taken from `toolchain-work/llvm-build/bin` and `emu` from `emulator-rs/target/`. `AEON_LLVM_BIN` (a folder) and `EMU_BIN`
(the program) name others.

## What the tests are

Each test is one C program. It computes something, compares the result with the right answer, and calls `abort()` if they
differ. If all is well it ends with exit code 0. Many were written after somebody found a bug in GCC, so they contain odd
code that compilers have really got wrong before. "Torture" is GCC's own word for running them at many optimisation levels.

They come from the folder `gcc/testsuite/gcc.c-torture/execute` of the GCC source, release 16.2.0. The script asks GCC's git
server for exactly that release by its commit id. Git derives the id from the contents, so other contents
cannot have the same id. The script fetches the test folder and GCC's licence files, and nothing else.

The folder has two sub-folders. `ieee/` is about floating point. `builtins/` is about functions such as `strlen` that a compiler
may replace with its own code; some of those tests check that GCC does the replacement, which another compiler need not do.

## Licence, and why the tests are not in this repository

This is what the downloaded files say:

* The top folder has `COPYING` (GPL version 2), `COPYING3` (GPL version 3), `COPYING.LIB` and `COPYING3.LIB` (LGPL 2.1 and 3)
  and `COPYING.RUNTIME`. The last one is an exception for GCC's runtime library files that carry a notice about it.
  No file in the test folder carries that notice.
* The three scripts of the test folder (`execute.exp`, `ieee.exp`, `builtins.exp`) say "GPL, version 3 or later".
* Most test programs say nothing about a licence. Some have only a copyright line of the Free Software Foundation.
* A few contain code from elsewhere with its own terms. `pr20527-1.c` has the bzip2 terms, `cbrt.c` has a notice from Sun
  Microsystems, and `20020615-1.c` says that it is derived from a GPL version of Ghostscript.

The whole folder is therefore treated as GPL code, and none of it is in this repository. `setup.sh` puts it into `downloads/`, which git
ignores. **Do not commit those files, or parts of them.** If you report a bug, write a small example of your own.
The scripts, headers and test programs beside this file are this project's own.

## Run

```sh
python3 torture.py run                             # everything at -O0, -Os and -O2
python3 torture.py run floatunsisf-1               # one test
python3 torture.py run 'pr2*' 'ieee/*' --levels O2 # patterns, one level (O0 O1 Os O2 O3)
python3 torture.py run --json new.json --compare old.json
python3 torture.py compare old.json new.json
python3 torture.py run --help                      # all options
```

`--jobs` sets how many tests run at the same time. A full run takes a few minutes. The programs only run inside the emulator,
never on your computer.

### The outcomes

A full run ends with a table. This is a real one:

```text
                       -O0     -Os     -O2
pass                  1531    1556    1557
wrong-answer             9      14      14
compiler-refused       137     117     117
compiler-crash          17      15      15
link-error              65      57      56
timeout                  0       0       0
not-applicable          61      61      61
total                 1820    1820    1820

Failures: 633, of which known: 633, new: 0
```

| Outcome | Meaning |
|---|---|
| `pass` | The program ended with exit code 0 |
| `wrong-answer` | It called `abort()`, ended with another code, or did something the emulator refuses ("fault") |
| `compiler-refused` | The compiler said that it does not accept the program |
| `compiler-crash` | The compiler gave up with an internal error |
| `link-error` | A library function is missing. The detail names it |
| `timeout` | Not finished after 500 million instructions (`--max-insns`) |
| `not-applicable` | The test does not fit this target, or this runner cannot handle it. The detail says why |

The JSON file has the outcome, the reason, the instruction count and the extra compiler options for every test and level.

### Known failures

`known_failures.txt` lists the known failures, each with a reason. A run prints only what is **not** on the list.
A failure of another kind than the listed one counts as new. A listed test that passes is reported too, so that the line can go.
On a very busy computer a large test can run into the time limit of the compiler (120 seconds) and show up as a new `timeout`.

Exit status: 0 no new failure, 1 a new failure (or, with `--compare`, a test that no longer passes), 2 the runner could not work.

## Look into one failure

`floatunsisf-1` is a good example. It passes on the default board and fails with the runtime of the Dell UP2718Q.
Keep the program with `--keep`:

```text
$ python3 torture.py run floatunsisf-1 --board dell-up2718q --levels Os --keep kept
floatunsisf-1 -Os: wrong-answer (abort)
...
Failures: 1, of which known: 0, new: 1
```

1. **Read the test** in `downloads/`. It says which value it expects.
2. **Look at the code** the compiler made:
   `llvm-objdump -d --disassemble-symbols=main kept/floatunsisf-1.Os.elf`
3. **Run it alone** to see the registers and the instruction count:
   `emu bare kept/floatunsisf-1.Os.elf --sp 0x08000000`
4. **Try your computer's own compiler.** This runs the test on your computer, so read it first:
   `clang -w -O2 downloads/gcc-16.2.0/gcc/testsuite/gcc.c-torture/execute/floatunsisf-1.c -o /tmp/t && /tmp/t; echo $?`
   If a normal clang gives the same wrong answer, this project's part of the compiler is probably not to blame.
   Here it gives 0, so the fault is in this project's part.
5. **Write the smallest program of your own** that shows the problem. For this one it is:

   ```c
   int main(void) { volatile unsigned u = 0x80000081; return (float)u != 0x1.000002p31f; }
   ```

   Put it in an empty folder and run it the same way: `python3 torture.py run --tests that-folder --no-known --board dell-up2718q`.
   Here the cause is in the runtime here: its function for `unsigned` to `float` drops the lowest bit of large numbers. It does so on
   purpose, to give the same results as the monitor's firmware. The generic board links a routine that rounds correctly.

## What a pass proves, and what it does not

A pass means that this program gave the right answer, at this level, with this compiler, its small runtime and this emulator.

* It says **nothing about a real monitor**. If the emulator and the compiler share a wrong idea of an instruction, the test passes.
  The emulator also does not model speed or caches.
* It says nothing about code that the test does not contain.
* A failure is not always a bug in this project. Some tests expect things that only GCC does.

## What is not handled

* **Test instructions.** GCC's tests carry instructions in comments (`dg-options`, `dg-skip-if` and so on), and some have a `.x`
  file. `dg.py` reads the ones used here. Anything it does not know makes the test `not-applicable`, with the reason.
* **What this target has** is a table at the top of `dg.py`: for example no files, no signals, no 128-bit integers. The target is declared
  "freestanding", so GCC's tests for `printf` to a screen or file skip themselves.
* **The runtime is small.** There is no `malloc`, no `printf` family and no maths library. Tests that need them show up as
  `link-error`, or as `not-applicable` if a header is missing.
* **GCC-only options.** An option that only selects one of GCC's own optimisation steps is left out. The JSON file lists it under
  `options_left_out`.
* **C version.** GCC 16 uses C23 if a test names no version. Clang's C23 mode refuses old-style function definitions, so C17 is used
  first and C23 if that is refused.
* **Five tests** include a file from another GCC test folder, which `setup.sh` does not fetch.

Two settings are worth knowing:

* `--board` picks the board whose instruction list the compiler uses. The default is `aeon-r2-generic`, the board of
  `aeon-cc`. With `dell-up2718q` the test `floatunsisf-1` fails, and it is not on the list of known failures.
  The program still runs on the emulator's own test board, `bare-aeon`.
* The compiler may use instructions that no stock firmware was seen to run (`-aeon-allow-unconfirmed=T3`). That is fine in an
  emulator. It is not a setting for code that goes into a monitor.

## Files

| File | What it is |
|---|---|
| `setup.sh` | Fetches and checks the tests |
| `torture.py` | The runner |
| `toolchain.py` | The only place with compiler, linker and emulator command lines |
| `dg.py` | Reads the instructions inside the tests |
| `support/` | Start-up code, linker script and small headers |
| `known_failures.txt` | Known failures with reasons |
| `tests/` | Tests of the runner itself, with small programs of their own: `python3 -m pytest tests` |
