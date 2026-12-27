# The trust report

The emulator knows some hardware well, models some of it roughly and guesses the rest. The trust report says, for one range of
code, which of these a run rested on. It gives no score. [How far to trust the emulator](../../docs/how/emulator-trust.md)
explains the idea.

## Use

A range is `LO:HI` in memory addresses, without `HI` itself. Name every piece of a patch: the changed bytes and the added code.

| Where | How |
|---|---|
| `emu run`, `emu call` | `--trust LO:HI` (repeatable), `--trust-json FILE` |
| `emu test` | `--trust LO:HI`; the report of each scenario gains `trust` |
| `emu serve` | `{"op":"trust","action":"start","ranges":[[LO,HI]]}`, then `"report"` or `"stop"` |

`--trust` cannot be combined with `--cache`. The result never changes the exit status: a script reads the JSON.

`emu call` with `--pokes FILE` runs one function on inputs you choose, for code that a menu walk does not reach.

## The verdict

| Verdict | Meaning |
|---|---|
| `not_executed` | The range never ran. The run says nothing about the patch |
| `executed_no_assumed_inputs` | It ran and read nothing the emulator had made up |
| `executed_with_assumed_inputs` | It ran and read at least one made-up value. The report lists them |

## What is in the JSON (`emu.trust/1`)

| Key | Content |
|---|---|
| `summary` | Counts: instructions that ran, branches seen both ways, assumed reads, writes that nothing reacted to |
| `ranges_detail` | Per range, the addresses that never ran |
| `branches` | Each branch, and how often it was taken and not taken |
| `calls`, `hooked_calls` | Functions called, and those the emulator replaced with its own |
| `register_reads` | Each hardware register read, the kind of answer, and its grade |
| `ram_reads` | Memory that holds something the emulator put there, such as the clock |
| `register_writes` | Each register written. `consumed: false` means that nothing in the emulator reacts to it |
| `run` | Made-up things that shape the whole run |
| `limits` | What this report cannot tell |

The grades are C (confirmed), I (inferred) and U (unknown). The kinds of register read:

| Kind | The value was | Counts as assumed |
|---|---|---|
| `never-written`, `partly-written` | Never written, so it reads 0 | yes |
| `fixed-constant` | A constant of the board profile | yes |
| `event-overlay`, `event-sequence` | Supplied by a plugged source or a pressed key | yes |
| `rule`, `device-model` | Computed by a model | yes |
| `latched` | What the program wrote there earlier. Hardware may answer differently | no |
| `refused-span` | In a protected area; its value is not shown | yes |

**A patch whose only effect is a write that nothing consumes has no evidence from the emulator that it does anything.**

Code counts as part of the range if it is in it, or is called from it.

## Limits

* The report covers this run's inputs only.
* Bytes that are not code (padding, tables) in a range are listed as never run.
* Data moved by DMA or by the emulator itself is not followed.
* It says nothing about timing or caches. For caches use the [data-cache checker](dcache.md).
