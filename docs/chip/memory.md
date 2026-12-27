# Memory map

A processor sees everything as numbered addresses: memory, the flash chip and the hardware's controls. Here is what
sits where on the Dell UP2718Q's main processor. Addresses are those the program uses while it runs. They come from the
firmware and the [emulator](../tools/emulator.md), not from a data sheet.

What single registers do: the [register reference](register-reference.md).

## The big picture

![Three bars of memory at growing scale. All addresses: main memory at the bottom addresses, the same memory again from 0x80000000, registers from 0xA0000000, memory in the chip from 0xB0000000, the flash chip from 0xC0000000. Main memory: the program's part at 2 to 8 MiB, a protected area from 10 MiB, menu picture buffers at about 37 to 85 MiB, frame buffers from 202 to 802 MiB. The program's part: start-up code, program, variables, main stack, heap, then 2 MiB without a known owner. Below, the registers, the memory in the chip and the flash chip enlarged](images/memory-map.svg)

*The stock firmware M2T102 on a Dell UP2718Q. The end of the frame buffers is calculated from their start and size. The dotted
parts are not free memory: only no use of them is known.*

| Address | What is there | How it is known |
|---|---|---|
| `0x00000000` upwards | [DRAM](../glossary.md), the main memory. Flash is here at power-on, until the boot code switches the low addresses over to DRAM | Code and emulator |
| `0x80000000` upwards | The same DRAM read without the cache (an *alias*) | Inferred |
| `0xA0000000` upwards | The [register window](registers.md): the controls of the hardware | Code |
| `0xB0000000` upwards | A small memory inside the chip ([SRAM](../glossary.md)), used before DRAM works | Code |
| `0xC0000000` upwards | The flash chip, readable as if it were memory | Code |

The size of the on-chip SRAM is not known. The first boot code clears about 2.7 KB of it and puts its stack about 8 KB in.

## DRAM while the monitor runs

| From | To | Used for | How it is known |
|---|---|---|---|
| `0x00200000` | `0x00203800` | Start-up code and interrupt entry points | Code |
| `0x00203800` | about `0x0046A6E0` | The application, about 2.4 MB unpacked | Code |
| about `0x0046A6E0` | `0x005324F0` | Its variables | Inferred |
| `0x005324F0` | `0x00800000` | The heap, memory handed out as needed. The main stack, 128 KB, is taken from it | Code |
| `0x00800000` | `0x00A00000` | No owner found | Not known |
| `0x00A00000` | | Belongs to the secure processor. Not described | Code |
| about `0x02564000` | about `0x054D0000` | Buffers for drawing the menu | Emulator |
| `0x0CA00000` | 600 MiB further | The pool for [frame buffers](picture-hardware.md#the-frame-memory) | Code |

The program memory sits far below every address that was seen given to hardware that writes. So the video engines do not
overwrite the program. That is a conclusion from the engines that were found, not a proof (inferred).

A stretch of the application's own memory, `0x00208000` to `0x00382000`, is set up as write-protected in the memory
controller (code; the meaning of that setting is inferred).

The statistics of the backlight zones begin at `0x0CFC2000` (emulator). That is inside the range of the frame buffers' pool. How the
two share it is not known.

## On another monitor

| What | On others |
|---|---|
| The five windows of the first table | Probably the same. The emulator uses one set for all the monitors it starts, with the chips MST9U3, MST9U4 and MST9U5 (emulator) |
| Boot stage 2 at `0x01000100` | The same in every firmware started so far (emulator) |
| Start-up code at `0x00200000` | The same on the MST9U4 and MST9U5 monitors started so far; `0x00180000` on the Dell S718QL (emulator) |
| Everything after it: size of the program, variables, heap, stack, buffers | Different for each firmware, also between versions. **Never carry an address over** |
| Amount of DRAM | Two controllers or one on some, see below |

## How much DRAM

The boot code sets up **three memory controllers of 1 GB each**, so 3 GB in all (inferred). It tests each one, but does not
measure its size, and nobody has read the labels on the memory chips. Other monitors of the family set up two controllers
or one.

That is far more than the program needs. Most of it is for pictures.

## Flash

The Dell has a 16 MB SPI flash chip. Its layout is on
[Architecture](../architecture/index.md#flash-layout-of-a-typical-image). What the chip itself does with it:

| Way of reading or running | Used by | How it is known |
|---|---|---|
| Read as memory at `0xC0000000` (*execute in place*) | Boot stage 1 | Code |
| Read through the same kind of window by address | The running application | Code |
| Run directly by the 8051, through its own window | The standby processor | Inferred |
| Command engine (read, erase, write) | At run time, only to identify the chip at boot | Code |

The command engine can erase and write, but no path in the stock firmware was found that does.

**Free space.** Above `0x2d0000` the Dell's chip is blank, about 13.2 MiB (seen in two dumps). The application's own flash
reader refuses addresses of 8 MiB and above; that is one check in software, and the chip can be read there: the installed
[custom firmware](../dell-up2718q/custom-firmware.md) is stored above it (seen). No code was found by which the main
processor checks its program again after start-up (code; not proof that nothing does).

## Caches

A [cache](../glossary.md) is a small fast copy of recently used memory inside the processor.

| Cache | Size | Detail | How it is known |
|---|---|---|---|
| Data | 8 KB | Four ways, lines of 16 bytes | Code |
| Instructions | 8 KB | Line size not established | Code |

Both are on in the running program. The video engines write to DRAM behind the processor's back, so the program must
*flush* (write out) or *invalidate* (forget) cached lines around such transfers. Whether the data cache writes straight
through to memory or holds changes back is not known. The [emulator](../tools/emulator.md) has no cache. It has an
optional checker that flags missing flushes.

## Moving data: the copy engine

A [DMA](../glossary.md) engine copies blocks between flash and DRAM without the processor, and can compute a CRC-32 on the
way (code). Separate engines move the tables that go to the picture blocks and the backlight messages: see
[Picture hardware](picture-hardware.md). The [other ways of moving data](../architecture/what-runs-when.md#how-a-change-reaches-the-hardware)
are for registers and tables.

## The 8051's view

The [standby processor](../standby/index.md) has its own, much smaller world: its program in flash, 16 KB of RAM, and the chip's registers. It
sees the same registers as the main processor, under different numbers (code). It cannot reach the DRAM.
