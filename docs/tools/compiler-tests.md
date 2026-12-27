# Testing the compiler with GCC's programs

GCC comes with about 1,800 small C programs that check whether a compiler produces correct code. They are known as the "torture tests".
A script fetches them, and another builds them with **this project's** compiler and runs them in **this project's** emulator. You need no monitor and no firmware.

The tests are GCC's and under its licence (GPL), so they are not in this repository. Fetching them uses the network once, about 30 MB.

```sh
cd compiler/torture
./setup.sh                                  # once
python3 torture.py run                      # everything at three levels
python3 torture.py run floatunsisf-1        # one test
```

You need the [compiler](../setup.md#the-aeon-compiler), the [emulator](../setup.md#required) and git.

## The result

| | `-O0` | `-Os` | `-O2` |
|---|---|---|---|
| Pass | 1,531 | 1,556 | 1,557 |
| Wrong answer | 9 | 14 | 14 |
| Refused by the compiler | 137 | 117 | 117 |
| Compiler crash | 17 | 15 | 15 |
| Library function missing | 65 | 57 | 56 |
| Does not fit this processor | 61 | 61 | 61 |

Most of the refusals and crashes are things on the list of [what is not supported](compiler.md#what-is-not-supported). Every failure stands in
`known_failures.txt` with its reason. A run reports only what is **not** on that list, so it ends with
`Failures: 633, of which known: 633, new: 0`.

## What a pass is worth

It means that the program gave the right answer with this compiler, its small runtime and this emulator. If the compiler and the emulator
share a wrong idea of an instruction, the test still passes. It says **nothing about a real monitor**.

How to look into one failure: `compiler/torture/README.md`.
