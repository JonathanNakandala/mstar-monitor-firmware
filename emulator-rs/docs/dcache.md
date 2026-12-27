# The data-cache checker

The emulator has no data cache. A patch that forgets to flush memory before a hardware engine reads it, or to invalidate
memory before it reads what an engine wrote, therefore works here and fails on a monitor. This optional checker finds both
mistakes. It changes nothing in the run.

## Use

```text
emu run IMAGE --ticks 20000 --signal dp4k60 --dcache [--dcache-ge] [--dcache-scanout LO:HI] [--dcache-json FILE]
```

* The exit status is 1 if there is a finding.
* `--dcache-ge` also models the 2D drawing engine, so its reads and writes are checked. It then draws into memory, so the
  machine's state differs from a run without it.
* `--dcache` cannot be combined with `--cache`: a boot taken from the snapshot cache was not watched.
* In `emu serve` and `emu test`: `{"op":"dcache","action":"start"}`, later `{"op":"dcache","action":"report"}`.

## Findings

| Kind | Meaning |
|---|---|
| `unflushed_read` | An engine, or an uncached load, read bytes that the processor had stored and not flushed |
| `stale_read` | The processor loaded bytes that an engine had changed while the line was cached, without an invalidate |
| `dirty_under_hw_write` | An engine wrote into a line with unflushed stores; a later write-back would overwrite its data |
| `dirty_discarded` | A line with unflushed stores was invalidated |
| `dirty_in_scanout` | Unflushed stores were left in a `--dcache-scanout` range |

Findings are grouped by kind, engine and instruction. `resident` counts the lines that would probably still be in a real
cache; those most likely fail on a monitor too. With `resident` 0 the flush is still missing, but it may work by luck.

A quiet report means nothing if it lists no engine traffic.

## The model

* 8 KiB, 4 ways, lines of 16 bytes. This comes from the size limits in the Dell UP2718Q's own flush routine.
* Addresses below `0x10000000` are cached while bit 3 of the status register is set; `0x80000000` and up are not. The
  meaning of that bit is inferred.
* Lines are never evicted: a written line stays dirty until the program flushes it.
* The checker assumes a write-back cache. The Dell's boot loader leaves lines unflushed and the monitor still starts, so
  the real cache may write through. In that case only `stale_read` is a real danger. Those boot lines are counted as
  `not judged`. Treat a missing flush as a mistake anyway: the original code flushes.

The original firmware of the Dell UP2718Q, KTC M27P20P and Cooler Master GP27U gives no findings.

## What it cannot see

The display and scaler reading memory, writes made by the emulator itself, the instruction cache, write-buffer order, and
any code path the run did not take.
