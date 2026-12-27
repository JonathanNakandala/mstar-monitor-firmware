# The delay timer (optional)

The firmware's loader waits by polling a hardware timer. Normally the emulator answers "time is up" at once, so those waits
cost nothing. With `--timer-model` a timer that really counts answers instead. It is meant for testing loaders.

| Register | Meaning |
|---|---|
| `0xa0005840` | Control: bit 1 starts a single count, bit 0 counts freely (bit 0 inferred, from the same source as the counter) |
| `0xa0005844` | Bit 0: the limit was reached |
| `0xa0005848`, `0xa000584c` | Limit, low and high half |
| `0xa0005850`, `0xa0005854` | Counter, low and high half (inferred from driver code for another MStar chip) |

It counts at 12 MHz (inferred: the loader multiplies microseconds by 12). Time is the number of instructions run: 2000
instructions are one millisecond. The computer's clock is never used, so a run always gives the same result.

With the timer on:

* Instruction counts change, so do not compare such a run with one without it.
* A saved state restores only on a machine that also has the timer on.
* The run is slower, and the snapshot cache is not used.
* Waits that the emulator skips as a whole (`delay_ms`) are not seen by the timer.

`emu serve`, `emu test` and `emu discover` refuse the option.
