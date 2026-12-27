# Adding a monitor

How to get a new monitor's firmware read and, step by step, running in the [emulator](emulator.md). It needs only the
firmware file. It does not make the monitor writable: that is a separate decision, and no tool here writes to anything but
the Dell UP2718Q.

First [inspect the file](inspecting.md). Go on only if it is an MStar image and `check` passes. Build the emulator
([setup](../setup.md#required)).

The example is the Dell U2718Q, an MST9U3 monitor with no profile yet. [An unknown firmware, step by step](../examples/unknown-firmware.md) follows the
same file from the download to the point where the commands end. `E=emulator-rs/target/release/emu`.

## The pieces of a board

What these files hold, and how one builds on another: [Board files](boards.md).

| File | Says |
|---|---|
| `emulator-rs/data/boards/<id>.json` | How to recognise the image, where it starts, which hooks and register answers it needs |
| A register table beside it | What each hardware register answers when read |
| `mstarfw/src/mstarfw/data/profiles/<id>.json` | What the firmware tool may do with it |
| `mstarfw/src/mstarfw/data/protected_domains/<id>.json` | Which areas are never read or changed |

`mstarfw board status` lists every board and what each still lacks. It reads the files only; nothing is booted:

| Level | Means |
|---|---|
| identified | The image can be recognised |
| boots | The profile names the application's main loop |
| interactive | Key events are wired |
| patchable | Reviewed for changing; only the Dell UP2718Q |

## 1. Draft

```sh
poetry run mstarfw board new u2718q.bin --id dell-u2718q --into my-board/
```

It reads what can be read from the file (size, layout, checksums, chip string, build dates, [EDIDs](../glossary.md), with a
confidence for each) and writes five files. It never reads key areas, and the draft protects the whole flash.

It then lists what is **still missing** and who has to find it:

```text
registers.table                                        run     emu learn
boot.reset, boot.stage2, boot.prefix                   run     the generic guesses, confirmed by emu boot
interrupt.handler, interrupt.tick_word                 match   fingerprint of a known dispatcher
hooks.main_loop, hooks.standby                         run     observed in a run
events                                                 person  keys and sources: what the panel buttons are
mstarfw: chip.jedec, chip.flash_bytes                  person  a read-only ID read on the hardware
protected areas                                        person  review; a draft protects the whole flash
```

`board new FILE --compare <id>` sets a draft beside a finished board. For the KTC M27P20P the facts read from the file
matched, and the draft lacked exactly the things found by running: interrupt handler, hooks, devices and key events.

## 2. Try it

```sh
$E board validate my-board/dell-u2718q.json
$E boot u2718q.bin --board my-board/dell-u2718q.json
```

```text
board: dell-u2718q (explicit --board; image matches)
stage2   entry at icount      1049858  pc 0x01000100  (guessed address)
prefix   entry at icount     33988357  pc 0x00200100  (guessed address)
app      entry at icount     34140241  pc 0x00275fdc  (guessed address)
last milestone reached: app
registers touched: 164 (all unknown, read as zero). Guesses only: ...
```

**This is not a boot.** The program counter reached addresses that were guessed, while every hardware read answered zero.
Do not report it as working.

## 3. Find what the hardware should answer

`emu discover` runs the file until it cannot go on, and says how far it came, why it stopped and what to run next:

```sh
$E discover u2718q.bin --board my-board/dell-u2718q.json
```

```text
How far: the start-up code only, its first part. The main program was not reached.
Why it stopped: the code at 0x31e5 reads register 0xa02025c0 over and over, probably waiting for it to change. Read 3,000 times.
Who else reads it: lg-27gl850, dell-s718ql.
Main loop: not found. The loops in the details are inside the start-up code.
How sure: 12 registers that the board's own table does not list gave 0, the last value written, or a proposed answer. ...
Next: run it again and wait longer. Some waits end by themselves after enough reads, others never do. ...
  emu discover u2718q.bin --board my-board/dell-u2718q.json --poll-stop 30000 --overlay my-board/overlay.json --apply safe --rounds 8
```

**Paste the command under "Next", and repeat** until it says that no command leads on. The commands write only to the
overlay file, which holds the answers proposed so far. For this monitor that took four runs:

| Run | Instructions | How far |
|---|---|---|
| 1 | 28,079 | First part of the start-up code, at a wait |
| 2 | 2,000,006 | Second part of the start-up code |
| 3 | 20,000,000 | The same, still running |
| 4 | 200,000,000 | The main program, entered after 34,140,241. It then goes round without touching a register |

There it ends: the draft names no interrupt handler, so the emulator sends no timer ticks. No main loop was found, and none of
the answers is confirmed for this monitor.

| It says | Means |
|---|---|
| Main loop: perhaps the loop at ... | A loop in the main program was still running at the end. Read its code before you believe it |
| Main loop: reached | The run kept coming back to the address the board file names |
| Next: proposal P0011 ... borrowed from ... | Another board's answer. Look at it with `--verbose` first |
| The run ends here on purpose | The register is on the project's closed list (copy protection and the secure processor). It stays closed |
| How far: nowhere | The file is not for this chip, or has no board file yet |

`--verbose` prints every register read, proposal and candidate below the summary, each with a reason and a grade.
`--out FILE` writes the same as JSON.

Then, roughly in this order:

1. Make the boot reach the real application entry. Check each guessed address in the disassembly.
2. Find the interrupt handler and the tick counter, then the main loop. `boot` alone says nothing about later.
3. Wire the buttons, if you want menus. [Menu discovery](../osd/tools.md#finding-the-menu-in-an-unknown-firmware) finds
   the drawing routines.

The guides for single parts are in `emulator-rs/docs/` (`discover.md`, `board_profiles.md`). Settings that the profile does
not set are not borrowed from the Dell, except by a profile that says it extends it: say `null` for what is unknown.
[How far to trust the emulator](../how/emulator-trust.md) explains what guessed registers can and cannot show.

## 4. Record it

* Add the file to the catalogue: `mstarfw library add FILE --source "where it came from"` (a dry run; `--write` records
  a hash, not the file), and describe the source in `firmware-library/FIRMWARE_SOURCES.md`.
* Move the profiles into the folders above. Have a person review the protected areas before anything reads more.
* `mstarfw board check` compares the three kinds of file and fails on broken ones.
* Add a test that boots it, skipped when the image is absent. No firmware goes into the repository
  ([what not to share](../safety.md#what-not-to-share)).

## What this does not give you

A booting emulator says nothing about flashing that monitor. There is no supported way to read or write it, and nothing
says its recovery works like the Dell's. See [Making flashing safe](../recovery.md).
