# Start-up, interrupts and timing

How the chip gets going, what interrupts it, and how the main program spends its time. This is read from one Dell
UP2718Q's firmware, mostly not observed on the chip itself. See [The processors](processors.md) for who is who.

In short: a few boot stages set up memory and unpack the program. The program then runs one endless loop. Hardware events
interrupt it, and a timer ticks once every millisecond.

## Boot stages

The first four stages are the monitor's **bootloader**: the code that runs before the main program and starts it.

| Stage | Runs from | What it does | How it is known |
|---|---|---|---|
| 8051 stub | Flash, address 0 | Sets up pins, then waits in a loop | Code |
| AEON reset | Flash, `0x100` | Sets up the cache, clears on-chip RAM, sets a stack | Code |
| Stage 1 | Flash, in place | Sets up pins and DRAM, and tests the DRAM | Code |
| Stage 2 | DRAM, `0x01000100` | Checks the [CRC-32](../glossary.md) of the program, unpacks it | Code |
| Start-up code | DRAM, `0x00200000` | Sets up caches and variables | Code |
| Application | DRAM, `0x00203800` | The monitor's software | Code |

The check, and what happens when it fails, is on [Architecture](../architecture/index.md#start-up). The boot code has
messages for a serial console, but its print routine does nothing on the Dell (code), so no log appears anywhere.

Some monitors of the family check a signature at boot as well (code, HP). The Dell's boot code checks only the CRC-32.

## Exceptions and interrupts

An **interrupt** makes the processor stop what it is doing, run a short handler and return. The AEON has fixed entry
points in memory for each kind of event (code). The timer and the hardware sources share one routine, which saves all
registers on the current stack and calls a function of the program. The Dell's program installs no handler for faults
such as a bad memory access, so one would stop it for good (code; that the chip raises them as its maker's simulator does
is inferred). Entries, saved registers and how a handler returns:
[Special registers, exceptions, interrupts and the timer](special-registers.md#exceptions).

### The interrupt controller

Hardware sources are numbered and gathered by an interrupt controller (register bank `0x1019`). It has two groups of 64
lines, a fast group and a normal group (code). Each line can be masked. A table in memory gives the function for each
number. The two that matter most are a control message arriving from the computer (`0x6E`) and the video scaler (`0x77`),
which drives the backlight updates. The path and every known number:
[Interrupts](special-registers.md#interrupts).

## Timers

| Timer | Rate | Used for | How it is known |
|---|---|---|---|
| AEON tick timer | 1 ms | Counting time: menu time-outs, the no-signal countdown, software timers | Code; real rate inferred |
| Delay timer (bank `0x2C`) | 12 MHz | Short waits in the boot code | Inferred |
| 8051 timer 0 | 1 ms | Standby time-keeping, the breathing light | Code; real rate inferred |
| 8051 timer 1 | | A countdown | Code |

The tick is set from the processor's clock rate, so it stays at 1 ms whichever rate is chosen (code). No delay has been
timed on the monitor. How it is set up and what the 1 ms rests on: [The timer](special-registers.md#the-timer).

## The main loop

No operating system with switching tasks was found: there is one main loop, plus interrupt handlers (inferred). Each pass
of the loop does, among other things (code):

```mermaid
flowchart TD
    A["Check inputs and picture format"] --> B["Handle queued control messages"]
    B --> C["Handle power and standby requests"]
    C --> D["Read buttons, run the menu"]
    D --> E["Fan, brightness and HDR housekeeping"]
    E --> F["Save changed settings"]
    F --> A
```

This has a practical result. If anything in the loop never returns, buttons, menu and control messages all stop together.
The picture keeps showing, because the video hardware works on its own (inferred). This happened once on the real monitor
(seen): [a register read at a wrong address](registers.md#registers-that-are-dangerous-to-read).

Work that must follow the picture closely, such as the backlight zones, is done from the video interrupt instead (code).
Which work belongs to the loop, to an interrupt or to the hardware, and where to put a change of your own:
[What runs when](../architecture/what-runs-when.md).

## Watchdog

A [watchdog](../glossary.md) restarts a processor that stops responding. **The chip has one, and Dell's firmware switches
it off** at start-up (code; what the registers mean is inferred from driver code for another MStar chip). No code that
arms it was found, and none on the 8051 side. So a hung main program stays hung until mains power is removed:
[Standby and power](power.md#if-the-software-hangs).

## Debug interfaces

These exist. This site gives no instructions for using them.

| Interface | What is known | How it is known |
|---|---|---|
| In-system programming port | Part of the chip, not of the firmware. Gives access to the flash: see [Transfers and speeds](../architecture/transfers.md) | Seen |
| Serial debug port | Part of the chip. Can reach registers and pause processors. Never tried on this unit | Code in Dell's updater; reported by others for this chip family |
| Serial console | Messages and print code are present, but the output is never connected | Code |
| JTAG or on-chip debugger | No use of one found in any code | Inferred |
