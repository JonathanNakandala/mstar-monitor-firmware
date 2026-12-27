# The processors

The scaler chip has more than one processor inside it. A large one draws the picture controls and the menu. A small one
stays awake when the monitor sleeps. A third one handles copy protection. The chip described here is the MST9U4 in one Dell
UP2718Q. No public data sheet was used or is known to exist. The words in "How it is known" are explained on
[The chip](index.md#how-it-is-known).

| Processor | What it is | What it does | Where its program lives |
|---|---|---|---|
| AEON R2, the main processor | 32-bit | Picture set-up, menu, settings, control messages | Unpacked from flash into DRAM |
| 8051, the standby processor | 8-bit | Buttons, light, power states, wake-up | In flash, run from there (inferred) |
| Secure processor | A further AEON R2 (inferred) | Copy protection | A protected area of flash |

The secure processor is only listed here. Its program is protected. This project does not open or describe it.

[Start-up, interrupts and timing](running.md) says how they are started and how the main one spends its time.

## The main processor: AEON R2

AEON is a processor design that MStar used. It is related to the open OpenRISC design, but the machine code is different,
so OpenRISC tools cannot read it.

### Instructions

| Property | Detail | How it is known |
|---|---|---|
| Length | 2, 3 or 4 bytes, mixed freely; the first byte says which | Code |
| Byte order | An instruction is read with its most significant byte first. Data in memory is [little-endian](../glossary.md) | Code |
| Delay slots | None: a branch takes effect at once | Code |
| Compare and branch | A compare sets one flag bit; a later branch tests it | Code |
| Multiply and divide | Done in hardware. There is no remainder instruction | Code |
| Dividing by zero | Causes an exception | Emulator, matching the vendor's simulator |
| Floating point | Never used by any firmware looked at. Such sums are done by ordinary code | Code |
| Extra groups | The vendor's disassembler also knows floating-point, multiply-and-add, vector and signal instructions. Whether this chip has them is **not known** | The vendor's tool only ([where the table comes from](../how/reading.md#where-the-instruction-table-comes-from)) |

The 20 application programs compared use only 108 of the 508 known forms, the Dell's 106: [which ones](instructions.md).
What each one does: [Instruction reference](instruction-reference.md).

### Registers and calling convention

There are 32 general registers of 32 bits, called r0 to r31. The [calling convention](../glossary.md) is the set of rules
functions follow so that they can call each other. These are the rules seen in the stock code.

| Register | Use |
|---|---|
| r0 | Kept at zero by convention |
| r1 | Stack pointer |
| r2 | Scratch; a function must not expect it to survive a call |
| r3 to r8 | The first six arguments |
| r3 (with r4) | The result; a 64-bit value has its low half in r3 |
| r9 | Return address |
| r10 to r22 | A function must give these back unchanged |
| r23 to r31 | Scratch |

Besides these there are [special registers](special-registers.md), reached by their own instructions. They turn interrupts
and caches on and off, drive the main timer and hold the state saved at an exception.

### Speed

The firmware can set the processor to one of eight clock rates from 108 to 345 MHz (code). It works out its timing from
whatever rate is set. **Which rate this monitor uses has not been read.**

## The standby processor: 8051

What it does step by step, and how to write code for it: [The standby processor](../standby/index.md).

The 8051 is an old and very common 8-bit design. It has its own small program, which uses the "bank switching" trick to
fit more than 64 KB: two halves of the program share the same addresses and a register picks one.

| Property | Detail | How it is known |
|---|---|---|
| Program | A tiny stub at the start of flash, and two banks of about 46 KB and 38 KB | Code |
| Built with | The Keil C compiler | Inferred |
| RAM | 16 KB outside the processor itself, part of it shared with the main processor | Code |
| Hardware access | Reads and writes the same chip registers as the main processor, through helper routines | Code |
| Interrupts | Two timers and one for the video cable's control wires; one more for a purpose not identified | Code |

It reads the front buttons, drives the power light, controls the USB hub while the main processor sleeps, and watches
the inputs for a wake-up.

## How the two talk

There is no message queue in hardware that this project found. The two share some memory bytes and registers, and each
one looks at them now and then. No interrupt from one to the other was identified for this.

```mermaid
flowchart LR
    AEON["AEON R2<br/>main processor"]
    BOX[("Shared bytes in the<br/>8051's RAM and in registers")]
    PM["8051<br/>standby processor"]
    AEON <--> BOX <--> PM
```

| What passes | Direction | How it is known |
|---|---|---|
| Which buttons are pressed | 8051 to AEON | Code |
| "Go to standby" or "switch off" | AEON to 8051 | Code; also run in the emulator |
| Settings the standby side needs, such as USB during standby | AEON to 8051 | Code |
| Why the monitor woke up | 8051 to AEON | Code |
| Bytes of control messages from the computer | Both | Code |

Points worth knowing:

* The main processor reaches the 8051's RAM through a narrow port, one byte at a time. The 8051 cannot see the main
  processor's memory at all (code).
* A hardware lock (a *semaphore*) lets one of them hold a shared register for a moment (code; its exact purpose is
  inferred).
* The main processor leaves a two-byte mark in the 8051's RAM. If the mark is gone, it knows the 8051 restarted and sends
  its state again (code). Nothing works the other way round: the 8051 never checks that the main processor is alive.

## Who starts whom

This is **not settled**. The 8051 starts first and runs a short stub that sets up pins and then stops in a loop (code).
How the AEON is released is not visible in the software; a register written by the stub is the likely way (inferred). The
AEON then restarts the 8051 on its full program (code; run in the emulator with both processors).

## Which one answers the computer

Both have code for control messages ([DDC/CI](../glossary.md)). With the monitor on, the main processor reads the bytes
and answers (code). In standby the 8051 program answers every request with an empty reply and wakes the monitor for some
of them (emulator). What a real monitor does in standby has not been observed.
