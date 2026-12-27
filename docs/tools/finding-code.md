# Finding code in a firmware

You can see a text in a firmware file. Which code uses it? `mstarfw code` answers that for any MStar image the
[firmware tool](firmware-tool.md) can open, also one that nobody here has seen. It needs no board file. It only reads the file.

| Question | Command |
|---|---|
| Where is the code, and is the load address right? | `mstarfw code summary FILE` |
| Which code uses this text, or this address? | `mstarfw code refs FILE "some text"` or `mstarfw code refs FILE 0x450010` |
| What does this function call, who calls it, which texts does it use? | `mstarfw code function FILE 0x203858` |
| Where do all the functions start? | `mstarfw code starts FILE` |
| Which routine does the timer interrupt run, and where does it count? | `mstarfw code interrupts FILE` |

Every option is in the [command reference](../reference/mstarfw.md#code). `--json` gives the full lists for a script.

## Before the first use

This command needs the project's compiled module. With Rust installed ([setup](../setup.md)), build it once:

```sh
poetry run maturin develop -m mstar-py/Cargo.toml --release --locked
```

Without it, the command stops and prints this line. The rest of the firmware tool works without it.

## Start with the summary

The outputs on this page come from a made-up program of 4 KB that the tests use. A real file gives thousands of functions, in a few seconds.

```text
load address 0x203800 (from the file) fits: 8 of 10 addresses that the code builds are the start of a text; the best other load address gives 4

from      to        bytes  read as code
0x203840  0x2038f9  185    100 %

found  how      meaning
4      called   called by code that was found
1      pointer  its address is in the data or built by code
2      guess    looks like a function behind other code; nothing found refers to it

texts  meaning
8      used by code directly
2      only their address in the data was found
1      nothing found that uses them
```

**Look at the load address first.** It is the address at which the program's first byte lies when it runs. The code holds complete
addresses of its texts, so with a wrong load address every one of them points to the wrong place. The tool counts how many addresses hit
the first letter of a text, and does the same for every other load address below 16 MB:

| Answer | Meaning |
|---|---|
| `fits` | At least 8 hits, and at least twice as many as any other load address |
| `looks wrong` | Another load address is that much better. The command to try it is printed |
| `neither confirmed nor refuted` | Too few hits, or no clear winner. Be careful with everything about texts and addresses |

A bigger lead is better proof. On the real files tried here, the right address had 4 to 15 times as many hits as the next best. `--load-address` replaces the address
that the file gives.

## Who uses a text

```text
$ mstarfw code refs demo.bin "Menu entry"
text          text at   used at   how                           in function
Menu entry A  0x203d65  0x2038e9  builds it [list at 0x203c40]  0x2038e5
Menu entry A  0x203d65  0x203c40  data word                     -
Menu entry B  0x203d72  0x2038e9  builds it [list at 0x203c40]  0x2038e5
Menu entry B  0x203d72  0x203c44  data word                     -
```

| `how` | Meaning |
|---|---|
| `builds it`, `reads`, `writes` | This instruction completes the address, reads from it or writes to it |
| `calls`, `jumps` | This instruction goes to the function |
| `data word` | The address is stored in the data at this place |
| `[list at ...]` | The code uses a row of stored addresses, and the text is in that row. Which entry it takes is not known |

With an address instead of a text, the place may also be in working memory or a [hardware register](../chip/registers.md). `--span 16` asks for 16
bytes from there on.

For the Dell UP2718Q, an address can be looked up in the [function reference](../dell-up2718q/functions.md).

## Go on in Ghidra

```sh
mstarfw code starts FILE --tsv starts.tsv
```

This writes the function starts and prints the `mstarfw ghidra prepare` command that takes them, with the end of the code filled in. The names are
only addresses, such as `fn_00203852`. The `address` column is the run-time address minus `0x3800`, as in every function list here; the last column has the
run-time address itself.

`mstarfw where "text" FILE --index starts.tsv` reads the same file.

## The timer interrupt handler

A [board file](boards.md) for the emulator needs two addresses that no text leads to: the routine that runs on each tick of the
timer (`interrupt.handler`) and the word in memory that counts the ticks (`interrupt.tick_word`).

```sh
poetry run mstarfw code interrupts u2718q.bin
```

```text
  [OK  ] likely: handler 0x280d71 and tick word 0x36319c are likely [I]
...
handler   tick word  how sure  what it is
0x280d71  0x36319c   likely    what the exception hands over to
0x281572  0x36319c   likely    the timer's own function
...
For the board file, group `interrupt` (check this)
"handler": "0x280d71",
"tick_word": "0x36319c"
```

It follows the processor's fixed entry for the timer. Where the start-up code is left out, it looks instead for a routine that asks
which interrupt is waiting and calls a function from a table. The first handler listed also serves other interrupts, such as a
message from the computer, so use that one. `likely` means that every link was found; it is still read from the code, so run the
emulator and see that it gets further. With `possible`, or when two candidates are equally good, check in Ghidra first. It can find
nothing: a firmware that handles interrupts another way is not covered.

## How sure is it

| | |
|---|---|
| **Found in the bytes** | Calls, jumps, and addresses that an instruction completes |
| **Concluded** | That a called place is a function; that a stored address in front of code means a function; that a list is used as a whole |
| **Guessed** | Functions marked `guess`: they read as code and begin where other code ends. `--kind called,pointer` leaves them out |
| **Missed** | Addresses worked out at run time, menu text in the maker's own coding, and texts that are not ASCII or have fewer than five characters |

So "nothing found" does not mean "not used". Some "texts" that nothing uses are data that happens to look like letters.

It was measured on one program, the Dell UP2718Q's, against the project's own list of 4,089 functions:

| Result | Functions |
|---|---|
| Found | 4,077 |
| Missed | 12 |
| Found, but not on the list | 146 |

Of those 146, the list calls 33 the cases of a `switch` and has 12 in the middle of another function. For the other 101 it has nothing at that place;
the few that were looked at are real functions. The search was tuned on this program, and the list was made with similar methods, so expect somewhat
worse results elsewhere.

## What it does not read

Only the main program is searched: not the boot code, the [standby processor's](../standby/index.md) program or any partition. Where the project knows
protected areas inside the main program, they are left out. Every report lists them and says whether each is copy protection or only a precaution, and counts the uses of protected
registers and the calls into those areas that it does not show. Uses marked `[precaution]` are shown. Asking for an address in one is refused, with the reason. See [What is left out](inspecting.md#what-is-left-out-and-how-you-see-it).
