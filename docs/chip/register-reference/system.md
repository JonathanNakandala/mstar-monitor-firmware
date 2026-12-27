# Registers: Start-up, flash, timers, clocks and memory

Part of the [register reference](../register-reference.md), from the Dell UP2718Q's firmware. The reference explains the columns and how sure each word is.

> [!WARNING]
> **Knowing a register does not make it safe to write.** Some writes can damage hardware (the panel's power and clock,
> the LEDs, the fan), erase the flash chip or stop the monitor until mains power is removed. Never write a register on a
> real monitor because it is listed here. Reading a wrong address can also
> [hang the monitor](../registers.md#registers-that-are-dangerous-to-read).

What sits where in memory: [Memory map](../memory.md).

## Hand-over from the standby processor

Bank `0x0003`. Which other monitors' firmware uses these banks is not recorded.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x038C`–`0x038D` | `0xA0000718`–`0xA0000719` |   | RW | Used by an analog adjustment search at start-up: the value is stepped while a result is watched. | Inferred | ? |
| `0x03A1`–`0x03A2` | `0xA0000741`–`0xA0000744` | 0-2,14 | R | One status bit for each input, read by the HDMI status check. | Inferred | none known |

## Flash read controller

Bank `0x0008`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, Samsung G5.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x0802` | `0xA0001004` |   | ? | Boot flash controller: the command byte (3 means read). | Inferred (driver code) | **data**, **hang** |
| `0x0804`–`0x0807` | `0xA0001008`–`0xA000100D` |   | ? | Boot flash controller: address to read, low and high half. | Inferred (driver code) | **data**, picture |
| `0x080A` | `0xA0001014` |   | ? | Boot flash controller: the byte that was read. | Inferred (driver code) | **data** |
| `0x0810` | `0xA0001020` |   | W | Boot flash controller: releases the chip select, ending the command. | Inferred (driver code) | **data** |
| `0x0818` | `0xA0001030` | 0 | ? | Boot flash controller: asks for the next byte. | Inferred (driver code) | **data** |

## Flash command engines

Banks `0x0009`, `0x000D`, `0x000E`. Which other monitors' firmware uses these banks is not recorded.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x09C0`–`0x09C9` | `0xA0001380`–`0xA0001391` |   | W | Flash command engine for the boot flash: opcode, address and data of a command. A wrong command can erase the boot flash and leave the monitor dead. | Code | **data**, **hang** |
| `0x09DA` | `0xA00013B4` | 0 | W | Writing 1 sends the staged command to the boot flash. No stock run-time path writes the flash. | Code | **data**, **hang** |
| `0x09DC` | `0xA00013B8` | 0 | R | Flash engine: a flag the firmware polls, with a time limit, before going on. | Inferred | none known |
| `0x09DE` | `0xA00013BC` |   | W | Flash engine, first chip select: done bit. | Inferred | **data**, **hang** |
| `0x09F0`–`0x09F3` | `0xA00013E0`–`0xA00013E5` |   | W | Flash engine, first chip select: settings that depend on the selected chip. | Inferred | **data**, **hang** |
| `0x0DC0`–`0x0DC9` | `0xA0001B80`–`0xA0001B91` |   | W | The same command engine for the second chip select. | Code | **data** |
| `0x0DDA` | `0xA0001BB4` | 0 | W | Writing 1 sends the staged command on the second chip select. | Code | **data** |
| `0x0DDE` | `0xA0001BBC` |   | W | Flash engine, second chip select: done bit. | Inferred | **data**, **hang** |
| `0x0DF0`–`0x0DF3` | `0xA0001BE0`–`0xA0001BE5` |   | W | Flash engine, second chip select: the same settings. | Inferred | **data**, **hang** |
| `0x0EF4` | `0xA0001DE8` | 0-1 | W | Which flash chip the engine talks to. | Inferred | **data**, **hang** |

## Small start-up registers

Bank `0x0010`. Which other monitors' firmware uses these banks is not recorded.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x10FC`–`0x10FE` | `0xA00021F8`–`0xA00021FC` |   | R | Polled until not zero; probably a ready flag from the standby side. | Inferred | none known |

## Timers, watchdog and power-down

Bank `0x002C`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780, HP U28.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x2C00` | `0xA0005800` | 0 | W | Watchdog: writing bit 0 starts its count again. A watchdog restarts the chip if the program stops doing this. | Inferred (driver code) | **hang** |
| `0x2C08`–`0x2C0B` | `0xA0005810`–`0xA0005815` |   | W | Watchdog: time limit, low and high half; 0 switches it off. The Dell firmware writes 0. | Code | **hang** |
| `0x2C20` | `0xA0005840` | 0,1 | RW | Delay timer control: bit 1 starts one count, bit 0 makes it run freely (the free-running mode is known from driver code only). | Code | none known |
| `0x2C22` | `0xA0005844` | 0 | R | Delay timer: set when the count has reached the limit. | Code | none known |
| `0x2C24`–`0x2C27` | `0xA0005848`–`0xA000584D` |   | W | Delay timer limit, low and high half. The boot loader counts 12 to the microsecond. | Code | none known |

## Copy engine

Bank `0x1009`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780, HP U28.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x100900` | `0xA0201200` | 0 | RW | Copy engine: writing bit 0 starts the job. | Code | **data** |
| `0x100902` | `0xA0201204` | 3 | R | Copy engine: done bit. | Inferred | none known |
| `0x100904`–`0x100905` | `0xA0201208`–`0xA0201209` | 0-15 | W | Copy engine: kind of job (copy from flash or DRAM, or CRC-32 check). | Inferred | **data** |
| `0x100908`–`0x10090B` | `0xA0201210`–`0xA0201215` | 0-31 | W | Copy engine: source address. | Code | **data** |
| `0x10090C`–`0x10090F` | `0xA0201218`–`0xA020121D` | 0-31 | W | Copy engine: destination address. A wrong value overwrites memory in use. | Code | **data** |
| `0x100910`–`0x100913` | `0xA0201220`–`0xA0201225` | 0-31 | W | Copy engine: number of bytes. | Code | **data** |
| `0x100914`–`0x100917` | `0xA0201228`–`0xA020122D` | 0-31 | W | Copy engine: CRC-32 polynomial. | Inferred | none known |
| `0x100918`–`0x10091B` | `0xA0201230`–`0xA0201235` | 0-31 | RW | Copy engine: CRC-32 start value; reading gives the result. | Inferred | none known |

## Hardware lock and interrupt controller

Banks `0x1018`, `0x1019`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780, HP U28.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x10181A` | `0xA0203034` |   | RW | Hardware lock shared by the processors: write a number, read it back to see whether the lock was won, write 0 to let go. | Code | **hang** |
| `0x101948`–`0x10194F` | `0xA0203290`–`0xA020329D` |   | RW | Interrupt controller: mask of the fast interrupts (1 means masked, that is switched off). | Inferred (driver code) | **hang** |
| `0x101958`–`0x10195F` | `0xA02032B0`–`0xA02032BD` |   | RW | Status of the fast interrupts, cleared by writing the value back. | Inferred (driver code) | **hang** |
| `0x101968`–`0x10196F` | `0xA02032D0`–`0xA02032DD` |   | RW | Interrupt mask. | Inferred (driver code) | **hang** |

## Chip identification, clock switches and routing

Banks `0x101E`, `0x101F`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780, HP U28.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x101E40`–`0x101E4D` | `0xA0203C80`–`0xA0203C99` |   | RW | Settings of a second clock generator. Purpose of the clock not known. | Inferred | **hardware**, **hang**, picture |
| `0x101EF0`–`0x101EF1`<br>`0x101EF6`–`0x101EFA` | `0xA0203DE0`–`0xA0203DE1`<br>`0xA0203DEC`–`0xA0203DF4` |   | RW | Factory adjustment values read to set up the DisplayPort analog parts. They belong to the single chip. | Inferred | ? |
| `0x101EF2`–`0x101EF5` | `0xA0203DE4`–`0xA0203DE9` |   | R | Chip identification and revision, read by the firmware. | Code | none known |
| `0x101F85`–`0x101F86` | `0xA0203F09`–`0xA0203F0C` |   | RW | Routes an input to each window. | Inferred | **hardware**, **hang**, picture |
| `0x101F8D`–`0x101F90` | `0xA0203F19`–`0xA0203F20` | 2-6 | RW | Source code of each of the four capture pipes (which input feeds it). | Emulator | **hardware**, **hang**, picture |

## Memory controllers and clock generators

Banks `0x1220`, `0x1221`, `0x1223`, `0x1225`, `0x1226`, `0x1228`, `0x122A`, `0x122B`, `0x122D`. Which other monitors' firmware uses these banks is not recorded.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x122000`–`0x122001` | `0xA0244000`–`0xA0244001` | 15 | RW | Memory controller 1: written at start-up; bit 15 says that its start-up test or training is done. | Inferred | **hang** |
| `0x122128`–`0x12212B`<br>`0x122628`–`0x12262B`<br>`0x122B28`–`0x122B2B` | `0xA0244250`–`0xA0244255`<br>`0xA0244C50`–`0xA0244C55`<br>`0xA0245650`–`0xA0245655` | 14-15 | RW | One of three clock generators (banks 0x1221, 0x1226, 0x122B): spread spectrum step, depth and two bits, set once at start-up. Which clock each drives is not known. | Inferred | **hardware**, **hang**, picture |
| `0x122130`–`0x122132` | `0xA0244260`–`0xA0244264` |   | RW | A frequency number, only read, used to work out the spread of all three. | Inferred | **hardware** |
| `0x122306`–`0x122307`<br>`0x122806`–`0x122807`<br>`0x122D06`–`0x122D07` | `0xA024460C`–`0xA024460D`<br>`0xA024500C`–`0xA024500D`<br>`0xA0245A0C`–`0xA0245A0D` | 12-15 | RW | Bits 12 to 15 set at start-up from a table, two banks above each of the three clock generators. | Inferred | **hardware**, picture |
| `0x122500`–`0x122501` | `0xA0244A00`–`0xA0244A01` | 15 | RW | Memory controller 2: the same. | Inferred | **hardware**, **hang** |
| `0x1225F0`–`0x1225F1` | `0xA0244BE0`–`0xA0244BE1` | 14 | RW | A bit set at start-up from the same table. | Inferred | **hardware**, picture |
| `0x122A00`–`0x122A01` | `0xA0245400`–`0xA0245401` | 15 | RW | Memory controller 3: the same. | Inferred | **hardware**, **hang** |

## Looked at, not understood

The firmware's use of these was looked at, and what they do is still not known. Each line says only what was found, such as when the firmware touches them.

### Hand-over from the standby processor: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x0383`–`0x0384` | `0xA0000705`–`0xA0000708` |   | RW | Written at start-up as the main processor takes over from the standby processor. | ? |
| `0x0385`–`0x0386` | `0xA0000709`–`0xA000070C` |   | R | Standby processor: polled while waiting for a wake signal. | ? |
| `0x038A` | `0xA0000714` | 6 | RW | Set at the end of one start-up sequence. The standby processor also sets bit 7 here to release the main processor. | ? |
| `0x038B` | `0xA0000715` |   | R | Standby processor: polled while waiting for a wake signal. | ? |
| `0x038E` | `0xA000071C` | 0-4 | RW | Part of an input routine that works with one nibble (half byte) for each input. | ? |
| `0x0391` | `0xA0000721` |   | RW | Written when the boot chip is set up. | ? |
| `0x0394`–`0x0395` | `0xA0000728`–`0xA0000729` |   | RW | One nibble for each input, cleared one at a time. | ? |
| `0x0398`–`0x0399` | `0xA0000730`–`0xA0000731` |   | W | A fixed value written between two edges of a strobe bit. | ? |
| `0x039D` | `0xA0000739` | 6 | RW | Strobe bit for 0x398. | ? |
| `0x039F` | `0xA000073D` | 0-3 | RW | One bit for each input. | ? |
| `0x03A3` | `0xA0000745` |   | R | Standby processor: polled while waiting for a wake signal. | ? |
| `0x03A6` | `0xA000074C` |   | W | Written by the analog adjustment search at start-up. | ? |
| `0x03AF` | `0xA000075D` |   | RW | Written by one start-up routine. | ? |
| `0x03BC` | `0xA0000778` |   | RW | Written by the analog adjustment search at start-up. | ? |

### Small start-up registers: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x10E0`–`0x10E6` | `0xA00021C0`–`0xA00021CC` |   | W | Four bytes written by one standby routine. | ? |
| `0x10F4` | `0xA00021E8` |   | W | Written at the start of one start-up sequence. | ? |

### Timers, watchdog and power-down: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x2B08`–`0x2B19` | `0xA0005610`–`0xA0005631` |   | W | Two words written when the chip powers down. | ? |
| `0x2B28`–`0x2B29` | `0xA0005650`–`0xA0005651` |   | RW | Written when the control-message block is set up and on power-down. | ? |
| `0x2B39` | `0xA0005671` |   | R | Read by one function. | none known |

### Early start-up: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x100F90`–`0x100FB3` | `0xA0201F20`–`0xA0201F65` |   | W | Written once by an early start-up function. | ? |

### Chip identification, clock switches and routing: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x101F05`–`0x101F22`<br>`0x101F24`–`0x101F84`<br>`0x101F87`–`0x101F8C`<br>`0x101F91`–`0x101FE1` | `0xA0203E09`–`0xA0203E44`<br>`0xA0203E48`–`0xA0203F08`<br>`0xA0203F0D`–`0xA0203F18`<br>`0xA0203F21`–`0xA0203FC1` |   | RW | Many small switches, probably clock gates (they stop a block's clock), set up once at start-up. What each one controls is not known; changing one could hang the chip. | **hardware**, **hang**, picture |
| `0x101F23` | `0xA0203E45` |   | RW | A small field whose meaning is not known. | **hardware**, **hang** |

### Memory controllers and clock generators: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x122266` | `0xA02444CC` | 3 | RW | A status bit read by the output clock code. | **hardware** |
