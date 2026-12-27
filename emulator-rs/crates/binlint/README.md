# binlint: checks a patched program from its bytes

`binlint` compares a patched application with the original and refuses what the patch's description does not declare. It reads
only the bytes: it shares the instruction decoder with the emulator and nothing with the compiler that made the patch.

```text
binlint --stock ORIGINAL.bin --patched PATCHED.bin --desc PATCH.json --symbols SYMBOLS.tsv --index INDEX.tsv \
        --runtime RUNTIME.ld --confidence aeon_r2_confidence.json --policy policy.json --irq irq_registers.json
```

`--module FILE` checks a loader module instead of a patched application, and `--slot FILE` the code of a loader slot.
`--root ADDR` adds a place where code starts.

| Exit status | Meaning |
|---|---|
| 0 | Every rule holds |
| 1 | A rule is broken |
| 2 | A rule could not be checked |
| 3 | Nothing was checked |

## Rules

| Rule | It holds when |
|---|---|
| `declared` | Every changed byte is in a range the description names, or in space the original left empty |
| `inbound` | Nothing in the original jumps into the middle of a replaced range |
| `decode` | Every reached instruction is known, and none overlaps another |
| `allowed` | Every reached instruction is one that the original firmware is known to use |
| `branches` | Every jump and call goes to the patch's code, a listed original function, or where the original went |
| `intent` | A target written as a number or name in the source is where the built code goes |
| `writes` | Writes to fixed addresses are declared, and none touches code or memory that the monitor saves to its settings memory |
| `spr` | Special registers are used only as declared |
| `stack` | The added stack use fits, with room for an interrupt |
| `abi` | Registers and the stack pointer are restored as callers expect |
| `irq-registers` | No register that interrupts depend on is changed |
| `drive` | Nothing that drives the backlight or the panel is changed. A patch cannot declare its way around this rule |

A patch declares its exceptions in its own file, each with a reason (`why`) for a person to judge. Declaring something does not
show that it is safe.

`policy.json` holds what is valid for every patch of a board: the free space, the allowed instructions, the stack limit and the
protected memory. `irq_registers.json` lists the special registers.

## What it cannot see

* Writes through a pointer whose value is not in the bytes, and calls through such a pointer. A patch with an indirect call must
  declare it, and then counts as not fully checked.
* How deep the original code's own stack is. The figure is what the patch adds.
* Whether the patch does what its author wants.
