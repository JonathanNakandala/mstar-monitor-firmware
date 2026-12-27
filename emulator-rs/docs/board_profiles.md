# Board profiles (`emu.board/1`)

A board profile is a JSON file that tells the emulator about one monitor. The built-in ones are in `data/boards/`.
[Board files](../../docs/tools/boards.md) explains the idea and how a folder for your own monitor looks;
[Adding a monitor](../../docs/tools/add-monitor.md) goes through the steps.

Unknown keys are errors, and an error names the place (`$.hooks.main_loop`). A value nobody has established is `null`. It is never
filled in from another monitor.

## Groups

| Group | Content |
|---|---|
| `soc`, `monitor`, `notes`, `provenance` | Names, and where the facts come from |
| `identify` | Byte checks that tell this firmware from others |
| `flash` | Size, partition table, ranges that are withheld |
| `boot` | The addresses of the start-up stages |
| `interrupt` | The timer handler, the clock word, instructions per tick, `delivery` |
| `hooks` | Addresses of firmware functions the emulator needs, below |
| `dma` | The copy engine |
| `fixed_reads` | Registers that always answer the same |
| `devices` | Small device models, such as a bit that clears itself |
| `registers` | The table of allowed registers (`table`), and additions (`extra`) |
| `events` | Keys and cables, see [Events](events.md) |
| `pm_peer` | A second chip that answers the standby processor, for boards that need one to start |
| `quirks` | Work-arounds, each with its evidence |
| `stack` | The firmware's stacks, for the [stack monitor](stack_monitor.md), [below](#stacks) |
| `builds` | Differences between firmware versions of one board. A version is known by `checks` (bytes at places of the file) or by `application` (`at`, `len` and `crc32`, as the boot code computes it, of the packed program), which still matches a copy with changed menu text |
| `harness` | Only for made-up boards that [run your own program](bare_runner.md) |

`extends` takes everything from another profile and changes what is written here. Events, quirks, `pm_peer` and `stack` are not taken over, because
their addresses belong to the other firmware. For any other address that you do not know, write `null` so that the other
board's value is not used.

`"same_program": true` beside `extends` says that both files hold the same program, byte for byte, as a maker's update file and a copy of the
whole flash chip do. Then the events and the `stack` group are taken over too. Compare the bytes before you write it, and note the result.

## Hooks

| Key | The function |
|---|---|
| `main_loop` | Runs once per pass of the main program |
| `standby` | Goes to sleep and does not return; the emulator returns at once and notes it |
| `delay_ms`, `delay_busy` | Waits; skipped to save time |
| `assert` | Reports an internal error of the firmware |
| `pm_read`, `pm_key_xdata` | Reads a byte of the standby processor, and which byte holds the buttons |
| `pm_xdata` | Other bytes of the standby processor with fixed values |
| `flash_read`, `module_load`, `key_release_wait` | Used by single features. `null` switches them off |

## Stacks

```json
"stack": {
 "status": "measured",
 "interrupt_frame": "0x11c",
 "regions": [
  {"name": "main", "low": "0x532500", "high": "0x552500", "exclusive": true, "arm_pc": "0x2df088", "evidence": "how you know"}
 ]
}
```

| Key | Meaning |
|---|---|
| `interrupt_frame` | Bytes the firmware saves on the stack before it calls the timer handler. 0 if you do not know: the worst case is then too small |
| `low`, `high` | The lowest address, and the stack pointer of the empty stack |
| `exclusive` | `true` if nothing else lies between them. Only then are overflow and stores below the stack pointer reported |
| `arm_pc` | The instruction that moves the stack pointer to this stack. The size stays, and the top is taken from the register. May be left out |

Both ends are multiples of 4 inside the RAM or the SRAM. Names differ and stacks do not overlap. Anything else is refused.
Leave the group out if you do not know the stacks. A build (`builds`) can have its own `stack` group.

## Register tables

A row says which kind of access is allowed, whether the answer 0 is only assumed, a grade and a note:

```json
"0xa0205e2c": {"access": "rw", "phase": "app", "assumed_zero": true, "grade": "I", "note": "why this row exists"}
```

The grade is C (confirmed), I (inferred) or U (unknown). A register without a row stops the program. That is on purpose: see
[Two things to expect](../../docs/tools/emulator.md#two-things-to-expect).

`data/boards/refused_spans.json` lists register areas for copy protection and the security processor. A row there needs a review:
it is added to `refused_spans_reviewed.json` with a reason, and a test checks this. Such a row is only a memory cell in the emulator.

## Interrupts

`interrupt.delivery` is `nested` (the default: the handler runs as a call between two steps) or `vector` (the processor's own interrupt
path). `--interrupt-delivery` changes it for one run.

## `pm_peer`

The KTC M27P20P, Cooler Master GP27U and Dough have a second chip that talks to the standby processor. The group says where the standby
program is in the image, which ranges of it must never be read, and what the second chip answers. Every value has a grade
and its evidence. `--no-pm-peer` turns it off.

## Unknown boards

`--board auto`, the default, refuses an image that fits no profile and says what it found. `--board generic-mstar` is a set of guesses for
a first try. It is never chosen by itself, and reaching a stage with it only means that the program got to a guessed address.

`--board` also takes a profile file, a board folder, or the name of a folder in one of the folders listed in `MSTAR_BOARDS`.
