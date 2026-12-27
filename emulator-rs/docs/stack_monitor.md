# The stack monitor

An optional check that reports how deep each stack gets and stops misuse from going unnoticed. It changes nothing in the
run, which takes four to five times as long with it.

## Use

```text
emu run IMAGE --ticks 30000 --signal dp4k60 --stack [--stack-range LO:HI] [--stack-json FILE]
```

* The exit status is 1 if there is a violation.
* `--stack-range` gives the addresses of your own code, for a table per function and stricter checks.
* `--stack-region NAME=LO:HI` (repeatable) replaces the stacks known for the board.
* `--stack` cannot be combined with `--cache`.
* In `emu serve` and `emu test`: `{"op":"stack","action":"start","ranges":[[LO,HI]]}`, then `"action":"report"` or `"stop"`.

The report has the deepest use of each stack with the calls open at that moment, the depth of interrupts apart, and
`worst_case`: the deepest normal use plus the deepest interrupt.

| Finding | Violation | Rule |
|---|---|---|
| `overflow`, `left_stack` | yes | The stack pointer (r1) went below the stack, or somewhere else |
| `combined_overflow` | yes | Deepest use plus deepest interrupt is larger than the stack |
| `misaligned_sp` | yes | r1 is not a multiple of 4 |
| `write_below_sp` | yes | A store below r1 |
| `clobbered_save` | yes | A store over a saved register of a function that is still running |
| `caller_frame` | yes, in the range | A store through r1 into the caller's part of the stack |
| `read_before_write` | yes, in the range | A load of a stack byte that nothing had stored |
| `caller_by_pointer` | no | The same as `caller_frame` through another register, normally an output argument |
| `red_zone_write` | no | Outside the range: a store at most 4 bytes below r1, which the original code does |
| `read_below_sp` | no | A load below r1 |

## Where the limits come from

The `stack` group of the [board profile](board_profiles.md#stacks) names the stacks. A board folder of your own can have one too.

Only the Dell UP2718Q has the group today, and its update file, which holds the same program. For other boards the depth is
reported, and nothing about overflow.

## The Dell UP2718Q's stacks

The application runs on one stack of 128 KiB, `0x532500` to `0x552500`. Interrupts use the same stack and take 284 bytes
plus what the handler needs. One original function alone uses about 106 KB, so code that runs below it has about 24 KB.

## Limits

* Depth is what this run reached, not an upper bound.
* The emulator delivers only the timer interrupt, so other interrupts are missing from `worst_case`.
* Stores made by the DMA engine or by the emulator itself are not seen, so a buffer filled that way can look unwritten.
