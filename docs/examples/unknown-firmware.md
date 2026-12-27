# An unknown firmware, step by step

A firmware that nobody here has worked on, taken with the commands alone from the download to the point where they end: what they tell, and
what is left for a person.

The file is the update of the **Dell U2718Q**, version M2B102. The project has no board file for that monitor. **Nothing here touches a monitor:** a
file is read, and its program runs in the [emulator](../tools/emulator.md).

You need [Python, Poetry, Rust](../setup.md#required) and [7-Zip](../setup.md#unpacking-the-makers-packages). Run everything from the repository root. The outputs are real and shortened.

| Step | Time it took here |
|---|---|
| Looking into the file (steps 2 to 5) | A few seconds for each command |
| Building the emulator, once | 4 minutes |
| Running the firmware (step 6) | Under 5 seconds for each of the first three runs, 2.5 minutes for the last |

The computer was busy with other work, so these can be shorter for you.

The path from the download to the emulator. Solid arrows are what happened with this file, dashed arrows are other ways it can go.

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 420, "rankSpacing": 30}}}%%
flowchart TD
    S1["<b>1. Get the file</b><br/>mstarfw triage · 7zz x<br/>gives: u2718q.bin"]
    S2["<b>2. What is it?</b><br/>mstarfw triage · mstarfw check<br/>gives: mstar-image, result: ok"]
    S3["<b>3. Everything on one page</b><br/><b>4. Texts and codes</b><br/>mstarfw report · mstarfw where<br/>mstarfw app-strings list · mstarfw matrix<br/>gives: a page, 412 texts, 30 codes"]
    S5["<b>5. A draft for the emulator</b><br/>mstarfw board new · emu board validate<br/>gives: a draft board file, valid"]
    S6["<b>6. Run it, and follow #quot;Next#quot;</b><br/>emu discover, four runs<br/>gives: the main program is entered"]
    S7["<b>What a person has to do next</b><br/>mstarfw code function · mstarfw code interrupts<br/>edit the board file"]
    G["Buttons and the menu<br/>(not reached here)"]
    X2["<b>Stops at step 2</b><br/><b>Another maker's chip:</b><br/>these tools do not apply<br/><b>Encrypted or unknown format:</b><br/>get the maker's update<br/>for the exact model<br/><b>check says FAILURES:</b><br/>get the file again"]
    X6["<b>The run ends here on purpose</b><br/>a closed register stays closed<br/>steps 2 to 4 still work"]

    S1 --> S2 --> S3 --> S5 --> S6
    S6 -- "no main loop,<br/>no command leads on" --> S7
    S7 -- "run emu discover again" --> S6
    S2 -.-> X2
    S6 -.-> X6
    S6 -. "How far: nowhere<br/>(no board file that fits)" .-> S5
    S7 -. "main loop found and checked" .-> G

    classDef stop stroke-dasharray: 5 4
    class X2,X6,G stop
```

Protected parts, here partition `0107` and the standby program area, stay closed: a place and a size is all there is to see. That does not
end the path, and neither does a signature, which [stops no reading or emulating](../tools/inspecting.md#step-3-is-the-image-whole).

## 1. Get the file

Download "U2718Q Firmware Update" from [Dell's page](../firmwares.md#the-makers-pages). It is a Windows program. **Do not run it:** it is made to write to a
monitor. Save it as `firmware-library/u2718q-package.exe` and ask what it is:

```sh
poetry run mstarfw triage firmware-library/u2718q-package.exe
```

```text
This is a Windows program, probably the maker's updater. `triage` cannot open it, so unpack it first.
  1. 7zz x firmware-library/u2718q-package.exe -oout/unpacked
       unpacks it with 7-Zip, without running anything in it
  Then run `mstarfw triage` on the firmware file inside. Its name often ends in .bin, .dat, .upg, .rom or .hex. It need not be the largest file.
```

It unpacks to 93 files. The firmware is the only one that ends in `.bin`, and not the largest. Copy it out under a short name:

```sh
7zz x firmware-library/u2718q-package.exe -oout/unpacked
find out/unpacked -name '*.bin' -exec cp {} firmware-library/u2718q.bin \;
shasum -a 256 firmware-library/u2718q.bin       # Linux: sha256sum
```

The hash begins with `3f515dbbcd6b`. The whole one is in `firmware-library/FIRMWARE_SOURCES.md`. Delete the folder `out/unpacked` when you are done.

## 2. What is it?

```sh
poetry run mstarfw triage firmware-library/u2718q.bin
```

```text
mstar-image, 674808 bytes, sha256 3f515dbbcd6bacf2; SoC MST9U3L [I] (SoC string in the inflated application only ...)
  boot build date: Jul  4 2017
  boards: none
part         address  stored  unpacked  crc16  flags  holds
boot         0x0      131200  -         -      -      boot code, loader and the 8051 standby program
application  0x23880  463703  1427624   -      -      main program, with 41 menu language tables and 412 coded menu strings
0107         0x94bd8  65544   -         good   0      protected, not opened
...
what to do next (installed with Poetry? put `poetry run` in front of mstarfw)
This is an MStar firmware image with the layout this tool reads, but no emulator profile matches it: a monitor new to the project.
```

| It says | It means |
|---|---|
| `mstar-image` | The tools can read it |
| `SoC MST9U3L [I]` | The chip, a relative of the one in the UP2718Q. `[I]` is *inferred*: the name stands in the main program, not in the start-up code |
| `boards: none` | Nobody has written down how this monitor works. **No address known from another monitor applies** |
| `protected, not opened` | Left alone, as it may be [copy protection](../safety.md) |

Then `poetry run mstarfw check firmware-library/u2718q.bin`. It ends with `result: ok`: the file is whole.

## 3. Everything on one page

```sh
poetry run mstarfw report firmware-library/u2718q.bin --out out/report.html
```

```text
section                       state
What this file is             shown
Map of the flash              shown
Chip, parts and dates         shown
EDIDs                         shown
First menu texts              shown
Control codes                 shown
Dimming settings              nothing found
The main program              not available
...
```

Open `out/report.html` in a browser (the command takes some seconds). "Nothing found" for the dimming settings fits a monitor without
backlight zones, but does not prove it. "The main program" needs a part that is [built separately](../tools/finding-code.md#before-the-first-use), and
the page says how. The page holds the maker's texts, so keep it to yourself, or make one with `--share`.

## 4. Texts and codes

The words of the menu are inside the main program. Of the commands that list them, `triage` names this one first:

```sh
poetry run mstarfw app-strings list firmware-library/u2718q.bin
```

```text
coded OSD text tables: 28 (412 strings)
  table 0x13c252-0x13c2d9, 12 strings
    0x13c252  Contrast
    0x13c292  Rotation
...
```

`where` finds one of them, and where it lies:

```sh
poetry run mstarfw where "Contrast" firmware-library/u2718q.bin
```

```text
region  kind      offset    file  run-time  enc    function  context
app     inflated  0x13c252  -     0x33fa52  coded  -         Contrast
...
```

`app-strings menu`, for the menu in each language, prints wrong letters here, and says so. This firmware numbers its letters in an order that the
tool does not know.

The control codes that the monitor says it supports:

```sh
poetry run mstarfw matrix firmware-library/u2718q.bin --only vcp
```

It lists 30, among them `10` (brightness), `12` (contrast) and `60` (input): [what they mean](../control-codes/index.md). `ddc list`, for the maker's own messages, stops
with an error here, because it knows a few families of firmware only. The report suggests it only for those. **Do not try such messages on the monitor to find out**
([why](../start-with-your-monitor.md#4-try-control-messages)).

## 5. A draft for the emulator

The emulator must be told what the program is connected to. A [board file](../tools/boards.md) says that. This makes a first one:

```sh
poetry run mstarfw board new firmware-library/u2718q.bin --into my-board
```

```text
draft u2718q: 5 files written to my-board
...
Still missing
field                                   from    note
registers.table                         run     emu learn
interrupt.handler, interrupt.tick_word  match   fingerprint of a known dispatcher
hooks.main_loop, hooks.standby          run     observed in a run
events                                  person  keys and sources: what the panel buttons are
...
```

The second list is the real work, and the next step does only a part of it. Build the emulator if you have not yet, and look whether the draft can be loaded:

```sh
(cd emulator-rs && cargo build --release --locked -p emu-cli)
emulator-rs/target/release/emu board validate my-board/u2718q.json
```

It should say `valid`.

## 6. Run it, and follow "Next"

```sh
emulator-rs/target/release/emu discover firmware-library/u2718q.bin --board my-board/u2718q.json
```

```text
How far: the start-up code only, its first part. The main program was not reached.
Why it stopped: the code at 0x31e5 reads register 0xa02025c0 over and over, probably waiting for it to change. Read 3,000 times.
Next: run it again and wait longer. Some waits end by themselves after enough reads, others never do. ...
  emulator-rs/target/release/emu discover firmware-library/u2718q.bin --board my-board/u2718q.json --poll-stop 30000 --overlay my-board/overlay.json --apply safe --rounds 8
```

A [register](../glossary.md) is how the program talks to the hardware. There is no hardware here, so the emulator has to make up the answers. It keeps them in
`my-board/overlay.json`; the firmware file and the draft do not change.

**Copy the command under "Next", run it, and do the same with the next one:**

| Run | What the command adds | How far |
|---|---|---|
| 1 | - | First part of the start-up code. It waits for a register |
| 2 | Waits longer, keeps answers | Second part of the start-up code |
| 3 | 20 million instructions | The same, still working |
| 4 | 200 million instructions | **The main program** |

The end of run 4:

```text
How far: the main program. It was entered at 0x275fdc after 34,140,241 instructions. That address is a guess in the board file: check it.
Why it stopped: 200,000,000 instructions, the limit, were used up while the code went round in 4 pieces of code, last at 0x277828.
  For 165,850,413 instructions it touched no register, so it does not wait for one. The board file names no interrupt handler, so the
  emulator sends no timer ticks: a wait for the timer cannot end.
Main loop: not found. ...
Next: no command leads on from here. A person has to read the code at the last address. ...
```

## Where this ends

| | |
|---|---|
| **Reached** | The chip, the parts of the file, 412 texts, the list of control codes. The start-up code runs through, and the main program begins |
| **Not reached** | The main loop, where a monitor's program spends its life. So no menu, no buttons, no answers to messages |
| **Not proven** | The answers for the registers are made up, and the addresses are guesses. The program ran on them, which does not make them right |

**It does not "boot" yet.** The program goes round in one place. Probably it waits for the timer, but nobody has checked.

## What a person has to do next

1. **Read the code at `0x277828`**, the last address, and see what it waits for. The first look is one command, once its
   [extra part](../tools/finding-code.md#before-the-first-use) is built:

    ```sh
    poetry run mstarfw code function firmware-library/u2718q.bin 0x277828
    ```

    ```text
    function at 0x27780e in firmware-library/u2718q.bin
      [OK  ] start: 0x27780e to 0x277840 (50 bytes): called by code that was found
    Used by: 1
    at        how    in function
    0x275fa8  calls  0x275e61
    Calls: 2
    at        how    function
    0x277822  calls  0x27780a
    0x277828  calls  0x27780a
    ```

    So it is a short function that calls an even shorter one. What they do has to be read [in Ghidra](../tools/finding-code.md#go-on-in-ghidra).
2. If it is the timer: **find the routine that the timer interrupt calls**, and the place in memory where it counts. One command
   looks for both ([how](../tools/finding-code.md#the-timer-interrupt-handler)):

    ```sh
    poetry run mstarfw code interrupts firmware-library/u2718q.bin
    ```

    Check what it says, then write the two lines that it prints into `my-board/u2718q.json`, in the group `interrupt`. If it finds
    nothing, they have to be read out of the code. The finished files in `emulator-rs/data/boards/` show the form.
    **Take the form, not the addresses.**
3. **Run `emu discover` again.** It will probably stop at the next unknown thing. That is normal: most of the work on a new monitor is this circle.
4. When a loop keeps going with the timer running, **check that it is the main loop**, and name it in the file. Then come the
   [buttons and the menu](../osd/tools.md#finding-the-menu-in-an-unknown-firmware).

[Adding a monitor](../tools/add-monitor.md) explains every part, and how to record what you found. None of this makes the monitor safe to write to:
[Safety](../safety.md).

## With your own file

Put its name in place of `u2718q.bin`; the commands that the tools print then fit it. You can get further or less far than here. If `triage` names another maker's
chip, or does not know the file, [stop there](../tools/inspecting.md#what-to-do-next-by-kind-of-file).
