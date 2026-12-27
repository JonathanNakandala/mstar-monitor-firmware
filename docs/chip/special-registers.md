# Special registers, exceptions, interrupts and the timer

For reading a listing: what `bg.mfspr` and `bg.mtspr` with a number mean, what a routine that saves every register is for,
and how a hardware event reaches a function of the program. It describes the [AEON](processors.md#the-main-processor-aeon-r2)
main processor as the firmware of the Dell UP2718Q uses it. No data sheet was used, and none of this was probed on the chip
itself. The words in "How it is known" are explained on [The chip](index.md#how-it-is-known).

In this page "vendor's simulator" means the chip maker's own program that runs AEON code on a computer. It is not the chip.

## Special registers

A special register is reached only by its own instructions, by number. `bg.mfspr rD,rA,k` reads number `rA + k` into
`rD`; `bg.mtspr rA,rB,k` writes `rB` to it. Here `r0` counts as 0, so the number is often in `k` alone or in `rA` alone
([instruction reference](instruction-reference.md#special-registers)).

| Number | Name used here | What it is for | Who uses it | How it is known |
|---|---|---|---|---|
| `0x0011` | SR, status register | Switches for interrupts and caches, and the flags. [Bits below](#the-status-register) | Start-up code, entry code, the interrupt routines, cache handling | Code; bit meanings below |
| `0x0020` | EPCR | The address to go back to after an exception | Entry code saves and restores it; `bt.rfe` jumps to it | Code, vendor's simulator |
| `0x0030` | EEAR | The address of the access that failed | Entry code saves it | Code; meaning from the vendor's simulator |
| `0x0040` | ESR | The status register as it was before the exception | Entry code saves and restores it; `bt.rfe` puts it back | Code, vendor's simulator |
| `0x2002` | Instruction cache: drop a line | Write an address to drop that line from the [instruction cache](../glossary.md) | Start-up code, and the routine run after code changes: every 32 bytes over 8 KB | Code; meaning inferred |
| `0x2808` | High half of a multiply | The upper 32 bits after `bn.mul` or `bn.mulu` | Not read by any program looked at | Vendor's compiler and simulator |
| `0x4800` | Interrupt mask | One bit per line into the processor. 1 lets the line through | The [first interrupt routine](#interrupts), and the routines that switch a line on | Code; which way round: code |
| `0x4802` | Interrupt status | One bit per line that is asking. The program writes it back with a bit cleared to drop that request | The first interrupt routine | Code; effect of the write inferred |
| `0x5000` | Timer mode | Sets the [timer](#the-timer) up: mode, enable, period | Written when the timer is started, and after every tick | Code, vendor's simulator |
| `0x5001` | Timer count | The counter. The program writes 0 and was not seen to read it | When the timer is started | Code |

### The status register

| Bit | Name used here | What is known | How it is known |
|---|---|---|---|
| 0 | | Written as 1 by the first instruction after reset. The emulator keeps it set | Code; meaning not checked |
| 1 | Timer enable (TEE) | The timer exception is taken only while this is 1 | Vendor's simulator; code |
| 2 | Source enable (IEE) | Lets hardware sources in. `bt.ei` and `bt.di` set and clear bits 1 and 2 | Vendor's simulator; code |
| 3 | Data cache on | Set by the start-up code after it clears the cache | Code; meaning inferred |
| 4 | Instruction cache on | Set by the start-up code. Cleared while the instruction cache is dropped | Code; meaning inferred |
| 9 | Flag | Reads as the compare flag; writing it sets the flag | Vendor's simulator |
| 10 | Carry | Reads as the carry; writing it sets the carry | Vendor's simulator |

The other bits are [seen, not understood](#seen-not-understood).

### Which numbers programs use

The application of 25 program files (Dell, Dough, Cooler Master, KTC, LG, Samsung and HP, several versions for some) was
searched for these instructions with a constant number. Every one of the 25 reads `0x0011`, `0x4800` and `0x4802`, and
writes `0x0020`, `0x0040`, `0x2801` to `0x2803`, `0x5000` and `0x5001`. Inside the functions that
[`mstarfw code`](../tools/finding-code.md) recovers, no other number appears. The search reads code without running it,
so a number worked out at run time would be missed (code).

The Dell's start-up code, which sits in front of the application, also reads `0x0030` and writes `0x2002` (code).

### Seen, not understood

| Number or bit | What there is | How it is known |
|---|---|---|
| `0x2000` | The emulator accepts and ignores a write, as cache control. No use of it was found in the programs read here | Emulator only |
| `0x2003` | The same | Emulator only |
| `0x2801`, `0x2802`, `0x2803` | Saved and restored around every exception. The emulator calls them the low word, high word and control of a multiply-and-add unit. No program was seen to compute with them | Code; names inferred |
| SR bits 5 and 6 | Cleared, with bits 1 and 2, by the code that returns from an exception | Code |
| SR bit 15 | Reads as 1 in the vendor's simulator | Vendor's simulator |

`bg.mfspr1 rD,k` and `bg.mtspr1 rB,k` are the forms with a constant number. The stock programs looked at do not use them.

## Exceptions

An exception makes the processor stop what it is doing and jump to a fixed entry. Entry number *n* is at
`0x00200000 + 0x100 * n`. In front of the application, the Dell has code at entries 2 to 14, and each saves the registers
and names its number (code). The first boot stage has its own copy of the same arrangement in flash (code).

| Entry | Address | Cause | What the Dell's program does | How the cause is known |
|---|---|---|---|---|
| 0 | `0x00200000` | Not known | Nothing is there | |
| 1 | `0x00200100` | Start of the program: not an exception handler | The start-up code | Code |
| 2 | `0x00200200` | Access to nothing (bus error), and [division by zero](#division-by-zero) | Stops for ever | Vendor's simulator |
| 3 | `0x00200300` | Not known | Stops for ever | |
| 4 | `0x00200400` | Not known | Stops for ever | |
| 5 | `0x00200500` | The timer | The [interrupt routine](#interrupts) | Vendor's simulator; code |
| 6 | `0x00200600` | [Unaligned access](#unaligned-access) | Stops for ever | Vendor's simulator |
| 7 | `0x00200700` | An instruction that does not exist | Stops for ever | Vendor's simulator |
| 8 | `0x00200800` | A hardware source | The interrupt routine | Inferred from what the program does there |
| 9 to 13 | `0x00200900` to `0x00200D00` | Not known | Stop for ever | |
| 14 | `0x00200E00` | Not known | Prints a message, then stops for ever. The message goes nowhere on the Dell | Code |

"Stops for ever" is what the code says: the routine for faults looks in a table of 15 functions, finds none for that
number, and jumps to itself (code). With interrupts off at that moment, menu, buttons and control messages would all stop
until mains power is removed (inferred). The picture hardware runs on its own.

### What is saved

The processor itself keeps very little (vendor's simulator):

* the address to go back to, in `0x0020`;
* the old status register, in `0x0040`;
* for a failed access, its address, in `0x0030`;
* and it switches off SR bits 1 and 2, so a second interrupt cannot arrive inside the first.

It stores **no general register**. The entry code does that, on the stack that was in use (code). It takes 284 bytes
(`0x11C`):

| Offset | Contents |
|---|---|
| `0x00` to `0x7C` | `r0` to `r31`, four bytes each. The slot for `r1` holds the stack pointer from before the exception |
| `0x80`, `0x84`, `0x88` | Special registers `0x2803`, `0x2802`, `0x2801` |
| `0x8C` | The entry number |
| `0x90` | The old status register (`0x0040`) |
| `0x94` | The return address (`0x0020`) |
| `0x98` | The failed address (`0x0030`) |
| `0x9C` to `0x118` | Not used |

The high half of a multiply, `0x2808`, is **not** saved.

### How a handler returns

A handler written for these tables is an ordinary function: it returns with `bt.jr r9`. That leads, directly or through
the interrupt routine, back to the common restore code, which loads the registers, switches interrupts off, writes `0x0040` and `0x0020` back and ends
with `bt.rfe` (code). `bt.rfe` puts the old status register back and jumps to the saved address. The handler of an exception gets the
address of the saved frame in `r3`, so it could change the word at offset `0x94` to continue somewhere else.

### Division by zero

In the vendor's simulator a division by zero is an exception through entry 2, the same as a bus error, so the number alone
does not tell them apart. The saved address is that of the divide, the address register holds the same, and the result
register is not changed. The emulator stops by default and does this when asked. **What the real chip does has not been
tested.** On the Dell, if it behaves like the simulator, the program stops for ever.

### Unaligned access

A word at an address that is not a multiple of 4, or a half-word at an odd address, is an exception through entry 6 in the
vendor's simulator. The emulator by default carries the access out, and raises the exception when asked. **Not tested on
the chip**, and it is not known which instruction address the chip would save. In code of your own, keep every access
aligned.

## Interrupts

An interrupt is an exception caused by a timer or a piece of hardware. Both use one routine. The program adds a function to
a table, and the routine calls it (code; also run in the [emulator](../tools/emulator.md) as far as the source column
below says).

```mermaid
flowchart TD
    A["Timer: entry 5<br/>Hardware: entry 8"] --> B["Entry code saves<br/>the registers"]
    B --> C["First routine reads 0x4802:<br/>lowest asking line"]
    C -- "none" --> T["Timer function,<br/>then set the timer again"]
    C -- "line 2 or 3" --> D["Group routine reads the<br/>controller's status"]
    D --> E["Switch the source off,<br/>call its function"]
    E --> F["The function switches<br/>the source on again<br/>(most do)"]
    F --> G["Line's request is cleared<br/>in 0x4802"]
    T --> R["Restore registers, bt.rfe"]
    G --> R
```

| Step | What happens in the Dell | How it is known |
|---|---|---|
| First routine | At `0x2DF175`. Takes the lowest bit set in `0x4802` and calls the function at that place in the table at `0x482264`. Nothing set means the timer | Code |
| Its table | Place 0: the timer. Place 3 (line 2): the fast group. Place 4 (line 3): the normal group | Code |
| Acknowledge, processor | For lines: mask the line in `0x4800`, clear its bit in `0x4802`, restore the mask | Code |
| Group routines | Read the controller's status words. The fast group (numbers 0 to 63) also writes the bits back, then zero. The normal group (64 to 127) only reads | Code |
| Each source | Masked at the controller first, then its function is called with the source number in `r3`, from the table at `0x48379C` | Code |
| Switching on again | The function does it itself (`0x2B0528`, number in `r3`); the one for `0x41` was not seen to. `0x2B053A` puts a function in the table | Code |

The controller is in [register bank](../glossary.md) `0x1019`: see [Registers](registers.md).

No interrupt routine switches interrupts back on while it runs, so one interrupt cannot interrupt another (code; inferred
for the chip).

### Sources

The numbers the Dell's program adds a function for:

| Number | What it is | Seen on | How it is known |
|---|---|---|---|
| `0x6E` | A [control message](../glossary.md) arriving from the computer | Dell UP2718Q, LG 28MQ780, KTC M27P20P | Dell: code and emulator. LG: emulator. KTC: same function read in code |
| `0x77` | The video scaler, probably once a frame. It drives the backlight | Dell UP2718Q | Code; "once a frame" inferred |
| `0x31` | Protected, not described | | |
| `0x26`, `0x2D` | Not worked out. The function only switches the source on again | Dell UP2718Q | Code |
| `0x41` | Not worked out | Dell UP2718Q | Code |
| `0x47`, `0x51` | Not worked out. One function serves both | Dell UP2718Q | Code |
| `0x79` | Not worked out | Dell UP2718Q | Code |

Other monitors with the same kind of chip use the same controller registers (code), so the numbers are likely to match, but
only those in the table were followed. `mstarfw code interrupts FILE` finds the first routine and the tick word of another
program ([Finding code](../tools/finding-code.md#the-timer-interrupt-handler)).

## The timer

The processor has its own timer. The Dell's program starts it by writing 0 to `0x5001`, then this to `0x5000` (code, at
`0x2B03D3`):

```text
0x60000000 | (processor clock in Hz / 1000)
```

| Bits of `0x5000` | Meaning | How it is known |
|---|---|---|
| 31 and 30 | Mode. The program writes `01` | Code; the mode numbers were not checked beyond mode 0 not counting (vendor's simulator) |
| 29 | Interrupt enable | Vendor's simulator |
| 28 | Interrupt pending | Vendor's simulator |
| 27 to 0 | Period in counts | Code |

The interrupt routine writes the same value again after each tick. In the vendor's simulator this is what drops the pending
tick: a handler that leaves the register alone is entered again as soon as it returns.

### How often

**Once every millisecond**, which rests on this:

| Evidence | How it is known |
|---|---|
| The period is the clock rate divided by 1000, taken from the same word that the delay loop divides by 1,000,000 to get microseconds | Code |
| The program counts 1000 ticks as one second | Code |
| The counter advances once per processor clock | **Inferred.** This is the step the rate depends on |
| Time on a real monitor | **Not measured** |

Because the period is worked out from the clock, the tick stays the same at any of the [clock rates](processors.md#speed).
The first boot stage instead writes a fixed period of 320,000, which is 1 ms only at 320 MHz (code). The emulator counts
2,000 instructions as a tick. That is a choice of the emulator and says nothing about the chip.

### What counts on it

The timer function (`0x2E302E`) adds 1 to the **tick word** at `0x483770`, then runs up to two software timers from a small
table (code). At start-up the program puts one there with a period of 1 tick; it counts tenths of a second and seconds
and runs two countdowns (code).

| Uses the ticks | Details |
|---|---|
| Delays in the program | Wait until the tick word has moved by *n* |
| Menu time-outs, the no-signal countdown | Built on the seconds count |
| The project's loader, menu and live calibration | Read the tick word through the stock function at `0x2B054C` |

The tick word is 32 bits, so at 1 ms it starts again after about 49 days. Compare two readings by subtracting them, which
stays right across the wrap. Other monitors keep the tick word elsewhere: the
[board files](../tools/boards.md) hold the address for each.

### Stack use

The entry code and the handler use the stack of whatever was running. The main stack is 128 KiB, and the deepest normal
use in an emulator run was 106,200 bytes. The deepest interrupt in that run took 356 bytes, the 284 of the saved frame
included. That run delivered the timer only, so another source may need more (emulator).

## Writing code for the monitor

* **A handler is an ordinary function.** The source number arrives in `r3`; the entry code has saved everything, and the
  usual [rules for registers](processors.md#registers-and-calling-convention) apply.
* **Be short.** Interrupts stay off while it runs, so ticks are not counted in the meantime. Do not wait for the tick word
  to move inside a handler: it would not (inferred from the rule for SR bit 1).
* **Do not rely on `0x2808` across an interrupt.** It is not saved. Read it straight after the multiply with interrupts off,
  or do not use it. The project's compiler works out the high half in software (code).
* **Stack.** Allow 284 bytes plus your handler on top of the deepest use of the code that may be interrupted. The
  [stack monitor](https://github.com/JonathanNakandala/mstar-monitor-firmware/blob/main/emulator-rs/docs/stack_monitor.md)
  of the emulator reports both.

How the project's own code meets interrupts:

| Code | What it does | How it is known |
|---|---|---|
| The menu's backlight and HDR settings | Some run inside the picture interrupt. There they only read the settings | Code |
| The menu, when it changes a hooked instruction | Switches interrupts off around the writes (`0x2DF116`, which returns the old status register) and on again (`0x2DF12B`). The second one sets both bits whatever they were before, so use the pair only where both were on | Code |
| The loader, when it drops the instruction cache | Saves the status register, clears bits 1, 2 and 4, then puts it back | Code |

Most additions belong in the main loop, not in an interrupt: [What runs when](../architecture/what-runs-when.md). The
emulator delivers the timer; other sources only when a test raises them
([events](https://github.com/JonathanNakandala/mstar-monitor-firmware/blob/main/emulator-rs/docs/events.md)).
