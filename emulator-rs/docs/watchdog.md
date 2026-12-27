# The watchdog (optional)

A watchdog restarts a monitor whose program hangs. With `--watchdog` the emulator models the one at `0xa0005800`: once armed,
it must be fed in time, or the run stops with a report. The option also turns on the [delay timer](timer.md).

The original Dell UP2718Q application turns the watchdog off at the start and was never seen to feed it, so it does not
trip this check. The option catches a patch, or another firmware, that arms the watchdog and then forgets to feed it.

| Register | Meaning |
|---|---|
| `0xa0005800` | Writing bit 0 feeds it |
| `0xa0005804` to `0xa000580c` | Reset and interrupt settings: stored, not modelled |
| `0xa0005810`, `0xa0005814` | Period, low and high half, in 12 MHz counts. 0 is off. Writing it restarts the count |

The register meanings are inferred from driver code for another MStar chip, apart from the period registers, which the firmware
writes to turn it off.

* Time is the number of instructions run. Waits the emulator skips take no time, so a program can pass here and still be too
  slow on a monitor.
* When the time is up the run ends with `stuck: watchdog expired`, with the period, when it was armed and how often it
  was fed. Nothing is restarted.
* Only the Dell UP2718Q was studied.
