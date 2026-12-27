# Finding what a new firmware needs

`emu discover` runs a firmware that has only a draft board file. Unknown registers do not stop it. It lists every register the
firmware read without an answer in the table, says from the code around the read what the firmware probably wants, and proposes
rows for the table and candidates for the hook addresses.

**Nothing is applied by itself.** Proposals go to a file. `--apply` copies the ones you choose into a separate overlay file. A
register table or a board file is never rewritten.

The steps before and after this one: [Adding a monitor](../../docs/tools/add-monitor.md).

It prints a summary first: how far the run came, why it stopped, whether a main loop was seen, and the next command to paste, if
one can help. The registers, proposals and candidates themselves are shown with `--verbose`.

## Use

```text
emu discover IMAGE --board BOARD --steps 2000000 --poll-stop 3000 --out proposals.json
emu discover IMAGE --board BOARD --overlay overlay.json --apply safe               # or all, or P0001,P0004
emu discover IMAGE --board BOARD --overlay overlay.json                            # again: what comes next?
emu discover IMAGE --board BOARD --overlay overlay.json --apply all --rounds 20    # run, apply, run again
```

| Option | Does |
|---|---|
| `--steps N` | How many instructions to run |
| `--poll-stop N` | Ends the run when one place in the code has read a register N times and still waits. That register is reported as the blocker |
| `--overlay FILE` | Read on top of the table; the only file that `--apply` writes |
| `--rounds N` | With `--apply`: repeat until a round applies nothing new |
| `--no-table` | Ignore the board's own table |
| `--compare-table FILE` | Compare the result with a finished table. With `--no-table` this tests the method on a known board |
| `--registers FILE` | Start from another table |
| `--export-registers FILE` | Write the overlay's rows in the format of a register table |
| `--borrow-from IDS`, or `none` | Which boards to look at for the same address (default: all others) |
| `--verbose` | Print the details of every round below the summary |
| `--out FILE` | Write everything as JSON, schema `emu.discover/1`. The field `summary` holds the summary and the next command |

## What it makes of an unknown read

| Class | Seen in the code | Proposal | Grade |
|---|---|---|---|
| `poll-wait` | A loop goes back to the read, or the same place read it 8 times or more | The value that ends the loop, or a start bit that clears itself | I |
| `identity-compare` | The whole value is compared with a fixed number | That number. Needs review: which side is wanted is not known | I |
| `status-test` | Some bits are tested, outside a loop | The last value written, or 0. Needs review | U |
| `isr-status` | Read inside the timer interrupt | The same | U |
| `data` | Stored or used, not tested | The same | U |
| `unknown` | Nothing recognisable | The same | U |

`C` means confirmed, `I` inferred, `U` unknown. Registers that are written without a row are proposed as write rows.

If another board's table has the same address, the proposal says so and gets grade `I`. Tables hold no values, so this means "that
firmware reads it too", not what the answer is.

## Hook candidates

| Hook | Looked for |
|---|---|
| `main_loop` | The loop with the most rounds that calls three or more routines once per round, late in the run |
| `standby` | A routine that never returned |
| `pm_read`, `pm_key_xdata` | A routine that always writes a few registers, waits on one and reads the result |

They are guesses from one run and are never written into a board file. Confirm each one in the code and by a run.

A loop that ran before the main program was entered is marked as start-up code and is not called a main loop. The summary names a
loop only if it lies in the main program and was still going round at the end, and says that it is not confirmed.

## Closed registers

Registers on the project's closed list (`data/boards/refused_spans.json`) get no proposal, their code is not shown, and `--apply`
leaves them out. A run that stops at one ends there on purpose.

## Exit codes

0: the file was run, however far it came. 2: it was not run (wrong options, not for this chip, or no fitting board file).

## Limits

* A register that waits for something another register decides needs a person.
* A loop that rightly reads a register more often than `--poll-stop` is reported as blocked.
* A read inside a small helper routine is followed one call up, not further.
* Without a main loop inside `--steps` there are no candidates for it.
