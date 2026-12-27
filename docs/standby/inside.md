# Inside the standby program

For reading and changing the [standby processor's](index.md) program. All addresses are the **Dell UP2718Q's**, and mean nothing on
another monitor. Everything is read from code unless it says otherwise.

## The memories of an 8051

An 8051 has separate memories that use the same numbers. Address `0x20` means something different in each:

| Memory | Size | Reached with | In this chip |
|---|---|---|---|
| Code | 64 KB at a time | Running, `movc` | The program, straight from flash (inferred) |
| Internal | 256 bytes | Short, fast instructions | Registers R0 to R7, small variables, the stack. **All in use** |
| xdata | 64 KB at a time | `movx` | Chip registers and 16 KB of memory |
| Special registers | 128 | Like internal, `0x80` to `0xFF` | The processor's own: timers, stack pointer, port `P2` |

| xdata address | What is there |
|---|---|
| `0x0000` to `0x3FFF` | Registers of the chip. Port `P2` picks one of several pages |
| `0x1019` | Which code bank is switched in |
| `0x4000` to `0x7FFF` | Memory. From `0x5000` it is cleared at every start |
| `0x5F80` to `0x5FB3` | Bytes shared with the main processor |
| `0x5FB4` to `0x7FFE` | No use found (code). The top byte may be used |

The Dell's stack starts at `0x88` in the internal memory and was seen to reach `0xB3` (emulator). 76 bytes were never used, but no one
knows the worst case.

## Two banks

The program is larger than the 64 KB an 8051 can address. So the upper part exists twice, and a register chooses.

```mermaid
flowchart TB
    subgraph space["What the 8051 sees"]
        UP["0x3811 and up:<br/>bank 0 or bank 1"]
        LOW["0x0000 to 0x3810: common code,<br/>the same in both"]
    end
    B0["Bank 0, flash 0x10080<br/>main loop, power, buttons, USB hub<br/>blank from 0xB176"] --> UP
    B1["Bank 1, flash 0x20080<br/>watches three inputs<br/>blank from 0x930B"] --> UP
```

* Code in one bank cannot simply call the other. It loads the address and jumps to a **stub** in the common part, which switches the
  bank, and switches back on return.
* Interrupts and library routines are in the common part, as they must be there whichever bank is in.
* The common part is **full**. New code has to go into the blank end of a bank.
* Bank 1 looks like a module for the inputs the chip receives directly (inferred).

## What runs

```mermaid
flowchart TD
    R["Reset: clear memory,<br/>set starting values"] --> I["Set up timers, interrupts, pins"]
    I --> P["Power state:<br/>start, wait, or run"]
    P --> E["Input events,<br/>some in bank 1"]
    E --> H["USB hub"]
    H --> K["Pass on the buttons"]
    K --> P
```

| Address, bank 0 | What it is |
|---|---|
| `0xAA19` | The main program; its loop starts at `0xAA2E` |
| `0x4C9F` | The power states |
| `0x9C3A` | The waiting loop in standby and off |
| `0x521F` | Looks for a reason to wake |
| `0x9C98` | Input events |
| `0x6FBA` | USB hub power |
| `0x8A5B`, `0xB106` | Read the buttons, pass them on |

| Interrupt | Used for |
|---|---|
| Timer 0 | A tick, meant to be 1 ms: delays and the breathing light |
| Timer 1 | A countdown |
| External 1 | Control messages on the video cable's wires |
| One extra, address `0x5B` | Scans three inputs. Its hardware source is not known |

## Reaching the chip's registers

Most register accesses go through a few routines in the common part. They take a 32-bit register address and set the page in `P2`.
While the main processor runs, they first take a **lock** in a register both can see, so that the two do not change the same register at once. After
65,535 failed tries they go on without it.

This matters for changes: an interrupt or a call between setting `P2` and the access must leave `P2` alone. And reading a hardware
register can itself have an effect, so the number and order of reads count.

## How the main program and it talk

The [overview](../chip/processors.md#how-the-two-talk) says what passes. These are the places:

| Place | Written by | Meaning | How it is known |
|---|---|---|---|
| `0x5F80` | 8051 | Buttons, one bit each, 1 is pressed | Code, emulator |
| `0x5F84`, `0x5F85` | Main | A mark. If it is gone, the 8051 has restarted | Code |
| `0x5F8B` | Both | 2: "going to sleep". The 8051 starts the light and answers 3. 1: "look again", answered with 0 | Emulator |
| `0x5FAD` to `0x5FB3` | Main | Settings for standby. Single meanings not known | Code |
| `0x4700` to `0x477F` | Both | Bytes of control messages | Code |
| Registers `0x103380` to `0x10338D` | Both | To the 8051: the request (1 standby, 2 off) and flags such as USB in standby. Back: the reason for waking | Code, emulator |
| Register `0x10181E` | Both | The bell for that block: 1 from the main processor, 2 from the 8051 | Code, emulator |

```mermaid
sequenceDiagram
    participant M as Main processor
    participant S as Shared bytes and registers
    participant P as 8051
    M->>S: 0x5F8B = 2, going to sleep
    P->>S: light on, 0x5F8B = 3
    M->>S: request and flags, bell = 1
    M->>M: waits in an endless loop
    P->>S: reads the request
    P->>M: stopped (inferred)
    Note over P: waits for a reason to wake
    P->>S: reason, bell = 2
    P->>M: released (inferred)
    M->>S: starts afresh, reads the reason
```
