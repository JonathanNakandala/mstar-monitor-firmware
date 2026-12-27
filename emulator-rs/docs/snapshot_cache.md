# The snapshot cache

Starting one firmware takes 60 to 300 million instructions, a few seconds. The cache does it once, keeps the machine's state
in a file, and restores it next time in a fraction of a second. It changes no result.

## Turning it on and off

* `emu run`, `emu boot`, `emu keys` and `emu osd` use it only with `--cache`. The message "snapshot cache: restored" tells you
  when a start came from a file. The live window uses it unless you give `--no-cache`.
* The tests use it by default.

| Variable | Meaning |
|---|---|
| `EMU_CACHE_DIR` | Where the files go. Default: `.emu-cache/` at the top of the repository, which git ignores |
| `EMU_CACHE=off` | Never use it |
| `EMU_CACHE_MAX_MB` | Size limit, default 2048. The files unused for longest are deleted first |
| `EMU_CACHE_WAIT_S` | How long to wait for another process that is starting the same firmware (default 120, 0 never waits) |

**The files are memory of the firmware you started. Do not share them.** The cache writes a `.gitignore` into its folder.

## When a file is reused

Only if all of this is the same: the emulator's source code and data, the image, the board profile with its register tables,
the point the machine was run to, and the options that change a start. A file also carries a checksum. A damaged or
unfitting file is deleted and the machine starts normally.

A state holds memory, registers and the devices built into the machine. Before a state is stored for the first time, the
original and a restored copy both run three million more instructions and must end up equal. If they do not, nothing is stored
and that start is never cached. This is a safety net, not a proof.

The cache is not used with options that attach something before the start: another register table, a settings memory,
`--settings`, the timer, the watchdog and the checkers (`--stack`, `--dcache`, `--trust`).

## Several processes at once

The first process that misses a file makes a lock and does the work; the others wait for the result, and start normally if it
takes too long or the first process died. Files are written under a temporary name and then renamed, so a half-written file
is never read.

## From Rust

`emu_machine::cache::booted(image, board_id, target)` returns a started machine. Choose a boot stage or the main loop as the
target. Attach hooks and devices afterwards, never before.
