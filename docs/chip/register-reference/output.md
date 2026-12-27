# Registers: Panel output and sound

Part of the [register reference](../register-reference.md), from the Dell UP2718Q's firmware. The reference explains the columns and how sure each word is.

> [!WARNING]
> **Knowing a register does not make it safe to write.** Some writes can damage hardware (the panel's power and clock,
> the LEDs, the fan), erase the flash chip or stop the monitor until mains power is removed. Never write a register on a
> real monitor because it is listed here. Reading a wrong address can also
> [hang the monitor](../registers.md#registers-that-are-dangerous-to-read).

The path to the panel: [Picture hardware](../picture-hardware.md).

## Panel clock and output stage

Banks `0x1106`, `0x1115`, `0x1116`, `0x1117`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x110602`–`0x110667` | `0xA0220C04`–`0xA0220CCD` |   | RW | Fixed panel link settings written at start-up, such as 7680 and 3840. | Inferred | picture |
| `0x111502`–`0x11150B` | `0xA0222A04`–`0xA0222A15` |   | RW | Fixed analog set-up of the panel clock generator, written from a table in the firmware. | Emulator | **hardware**, picture |
| `0x11150C`–`0x111511` | `0xA0222A18`–`0xA0222A21` | 0-23 | W | Limit on how far the clock generator may step while it locks to the input. | Emulator | **hardware**, picture |
| `0x111516`–`0x111517` | `0xA0222A2C`–`0xA0222A2D` |   | RW | Ratio between input and output frame rate, in two copies. | Inferred | **hardware**, picture |
| `0x111518` | `0xA0222A30` | 3 | RW | Lets the hardware adjust the panel clock to stay locked (bit 3). | Inferred | **hardware**, picture |
| `0x111519`–`0x11151C` | `0xA0222A31`–`0xA0222A38` |   | RW | Frame counts read back to scale the lock. | Inferred | **hardware**, picture |
| `0x11151E`–`0x111520` | `0xA0222A3C`–`0xA0222A40` | 0-23 | RW | The number that sets the panel pixel clock. A smaller value is a faster clock. The firmware does not limit it, and a clock outside the panel's limits is a risk to the panel. | Emulator | **hardware**, picture |
| `0x11152E`–`0x111531` | `0xA0222A5C`–`0xA0222A61` |   | RW | Spread spectrum (a small deliberate wobble of the clock, to lower interference): step and depth. The firmware limits the depth to 3.0 %. | Emulator | **hardware**, picture |
| `0x111532`–`0x111538` | `0xA0222A64`–`0xA0222A70` | 0-23 | RW | Input and output frame counts used to lock the output to the input. | Inferred | **hardware**, picture |
| `0x111542`–`0x111544` | `0xA0222A84`–`0xA0222A88` | 0-23 | R | Measured length of an output frame. The firmware only starts the lock between 57 and 63 frames per second. | Inferred | none known |
| `0x1115E1` | `0xA0222BC1` | 3,7 | RW | Loads the frame counts (bits 3 and 7). | Inferred | **hardware**, picture |
| `0x11160C` | `0xA0222C18` | 0-1 | RW | Cleared when the panel output is switched off. | Inferred | **hardware**, picture |
| `0x111630`–`0x111649` | `0xA0222C60`–`0xA0222C91` |   | W | Clock set-up of the panel output's electrical stage, chosen by panel mode. | Inferred | **hardware**, picture |
| `0x111700`–`0x111702` | `0xA0222E00`–`0xA0222E04` | 0-4 | RW | Panel output stage on and off. Part of switching the panel on and off, in a set order. | Inferred | **hardware**, picture |
| `0x111718`–`0x111721`<br>`0x111723`–`0x111737` | `0xA0222E30`–`0xA0222E41`<br>`0xA0222E45`–`0xA0222E6D` | 0-15 | W | Channel settings cleared when the output stage is switched on and off. | Inferred | **hardware**, picture |
| `0x111722` | `0xA0222E44` |   | RW | Analog adjustment of the output stage, taken from a factory value stored in the chip. | Inferred | **hardware**, picture |

## Panel link and its side channel

Banks `0x111C`, `0x1120`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x111C46`–`0x111C4A` | `0xA022388C`–`0xA0223894` |   | RW | Link clock setting of the panel link, chosen by the link rate. | Inferred | picture |
| `0x111C52`–`0x111C5A` | `0xA02238A4`–`0xA02238B4` |   | RW | Spread and divider of the panel link clock. Wrong values mean the link does not train (the two ends never agree and the screen stays dark). | Inferred | picture |
| `0x111C80`–`0x111C83` | `0xA0223900`–`0xA0223905` | 0-7 | W | Signal strength (swing) of each of the four lanes, taken from a fixed table in the firmware. | Emulator | picture |
| `0x111C84`–`0x111C87` | `0xA0223908`–`0xA022390D` | 0-7 | W | Pre-emphasis (extra strength on each change of the signal) of each lane, from a fixed table. | Emulator | picture |
| `0x111C88`–`0x111C8F` | `0xA0223910`–`0xA022391D` | 0-7 | W | Two more drive values per lane; the firmware's tables for them are all zero. | Emulator | picture |
| `0x111C94` | `0xA0223928` | 2 | RW | Toggled during link training. | Inferred | picture |
| `0x112010`<br>`0x112012` | `0xA0224020`<br>`0xA0224024` |   | R | Reply buffer of the side channel, and in the low four bits of 0x12 the reply status (0 means success). | Emulator | none known |
| `0x112016`–`0x11201A` | `0xA022402C`–`0xA0224034` |   | W | Request address, command and data of a side channel transfer. The firmware talks to the panel over this link all the time. | Emulator | picture |
| `0x112020` | `0xA0224040` |   | RW | Writing 0x7F clears the status bits. | Inferred | picture |
| `0x112022`–`0x112029` | `0xA0224044`–`0xA0224051` |   | W | Request length, start command and buffer control. | Emulator | picture |

## Sound

Banks `0x112B`, `0x112C`, `0x112D`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x112B00`–`0x112B01` | `0xA0225600`–`0xA0225601` | 12 | RW | Sound: pulsed before the filter numbers are loaded. | Inferred | none known |
| `0x112B06`–`0x112B0A` | `0xA022560C`–`0xA0225614` |   | RW | Sound: port that loads 32 filter numbers. | Inferred | none known |
| `0x112B10`–`0x112B11` | `0xA0225620`–`0xA0225621` |   | W | Sound: written when the output mode is chosen. | Inferred | none known |
| `0x112B40`–`0x112B41` | `0xA0225680`–`0xA0225681` |   | RW | Sound: on or off value. | Inferred | none known |
| `0x112C00`–`0x112C01` | `0xA0225800`–`0xA0225801` |   | RW | Sound: reset word, written at start-up only. | Inferred (driver code) | none known |
| `0x112C04`–`0x112C05` | `0xA0225808`–`0xA0225809` | 12-14 | RW | Sound: number of the audio input. | Inferred | none known |
| `0x112C14`–`0x112C17` | `0xA0225828`–`0xA022582D` |   | RW | Sound: path set-up for the chosen input. | Inferred | none known |
| `0x112C80`–`0x112C83` | `0xA0225900`–`0xA0225905` | 13-15,16-18 | RW | Sound: status bits of the digital sound output. | Inferred (driver code) | none known |
| `0x112C86`–`0x112C87` | `0xA022590C`–`0xA022590D` |   | W | Sound: a third channel status word of the digital output. | Inferred | none known |
| `0x112C88`–`0x112C8A` | `0xA0225910`–`0xA0225914` |   | RW | Sound: digital output configuration. | Inferred | none known |
| `0x112C98`–`0x112C9C` | `0xA0225930`–`0xA0225938` |   | RW | Sound: mute control words. | Inferred (driver code) | none known |
| `0x112CA2`–`0x112CA3` | `0xA0225944`–`0xA0225945` |   | W | Sound: reference clock of the sound clock generator. | Inferred (driver code) | none known |
| `0x112CB8`<br>`0x112CE2` | `0xA0225970`<br>`0xA02259C4` |   | RW | Sound: words written once at start-up. | Inferred (driver code) | none known |
| `0x112D00`–`0x112D01` | `0xA0225A00`–`0xA0225A01` | 15 | RW | Sound: audio block on (bit 15). | Inferred | none known |
| `0x112D20`–`0x112D2F` | `0xA0225A40`–`0xA0225A5D` | 0-9 | RW | Sound: eight volume words. Muting writes the largest reduction into each and unmuting puts the saved values back. | Inferred | none known |
| `0x112D30`–`0x112D35` | `0xA0225A60`–`0xA0225A69` |   | RW | Sound: adjustment of the output stage from a table. | Inferred | ? |
| `0x112D36`–`0x112D37` | `0xA0225A6C`–`0xA0225A6D` |   | RW | Sound: a ninth volume word. | Inferred | none known |
| `0x112D68`–`0x112D71` | `0xA0225AD0`–`0xA0225AE1` |   | RW | Sound: power-up sequence of the analog part. | Inferred | ? |
| `0x112DEA`–`0x112DEB` | `0xA0225BD4`–`0xA0225BD5` |   | RW | Sound: last step of that sequence. | Inferred | ? |

## Panel link: main stream and training

Banks `0x112E`, `0x1130`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x112E20`–`0x112E23` | `0xA0225C40`–`0xA0225C45` |   | W | Test pattern bytes used while the link is being trained. | Inferred | picture |
| `0x112E52` | `0xA0225CA4` | 2-3 | RW | Number of lanes, a second copy. | Inferred | picture |
| `0x113000`–`0x113001` | `0xA0226000`–`0xA0226001` | 0-1,4 | RW | Main control of the panel link, including the number of lanes (here 4). | Emulator | picture |
| `0x113008`–`0x113017` | `0xA0226010`–`0xA022602D` |   | W | Picture timing sent to the panel: totals and active sizes (4000 by 2222 total, 3840 by 2160 shown). | Emulator | **hardware**, picture |
| `0x11301A` | `0xA0226034` | 5-7 | RW | Colour depth code sent to the panel (bits 5 to 7). | Inferred | picture |

## Sound mute

Bank `0x1403`. Which other monitors' firmware uses these banks is not recorded.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x140340`–`0x140341` | `0xA0280680`–`0xA0280681` |   | W | Bits that record why sound is muted. | Inferred | none known |

## Looked at, not understood

The firmware's use of these was looked at, and what they do is still not known. Each line says only what was found, such as when the firmware touches them.

### Panel clock and output stage: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x111546`–`0x111552` | `0xA0222A8C`–`0xA0222AA4` |   | R | Two read-only values of the frame lock block. | none known |
| `0x111554` | `0xA0222AA8` | 2 | R | A status bit read in every run. | none known |
| `0x11155C`–`0x11156D` | `0xA0222AB8`–`0xA0222AD9` |   | RW | Bytes written in a few runs. | **hardware**, picture |
| `0x1115FD` | `0xA0222BF9` |   | RW | Cleared when the frame lock mode changes. | **hardware**, picture |
| `0x1116D1`–`0x1116DF` | `0xA0222DA1`–`0xA0222DBD` |   | W | Lane set-up of the panel output's electrical stage, written with the above. | **hardware**, picture |
| `0x111760`–`0x11177F` | `0xA0222EC0`–`0xA0222EFD` |   | RW | 32 bytes all written with the same value in every run. | **hardware**, picture |

### Panel link and its side channel: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x111C16`–`0x111C1C` | `0xA022382C`–`0xA0223838` | 0-7 | W | Switches for the blocks of the panel link's electrical stage, during set-up and panel on and off. | picture |
| `0x11200C`–`0x11200D` | `0xA0224018`–`0xA0224019` |   | R | Status of the transmitter that talks to the panel over its side channel (AUX). | none known |
| `0x112011` | `0xA0224021` |   | W | A fixed byte written for each transfer. | picture |

### Sound: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x112A02`–`0x112A05`<br>`0x112A10`–`0x112A19`<br>`0x112A21`<br>`0x112A48` | `0xA0225404`–`0xA0225409`<br>`0xA0225420`–`0xA0225431`<br>`0xA0225441`<br>`0xA0225490` |   | RW | One-time set-up of a panel output block. | picture |
| `0x112B20`–`0x112B21` | `0xA0225640`–`0xA0225641` |   | W | Sound: written once at start-up. | none known |
| `0x112C06`–`0x112C11` | `0xA022580C`–`0xA0225821` |   | RW | Sound: input settings written once at start-up. | none known |
| `0x112C1C`<br>`0x112C4C`<br>`0x112C50`<br>`0x112C5C`<br>`0x112C78`<br>`0x112C7A` | `0xA0225838`<br>`0xA0225898`<br>`0xA02258A0`<br>`0xA02258B8`<br>`0xA02258F0`<br>`0xA02258F4` |   | RW | Sound: words written once at start-up. | none known |
| `0x112C92` | `0xA0225924` |   | R | Sound: read to work out the routing of one input. | none known |
| `0x112CFC`–`0x112CFD` | `0xA02259F8`–`0xA02259F9` | 5 | RW | Sound: a bit set by one argument. | none known |
| `0x112D02`–`0x112D17` | `0xA0225A04`–`0xA0225A2D` |   | RW | Sound: switch-on and set-up sequences. | none known |
| `0x112D38`–`0x112D3A` | `0xA0225A70`–`0xA0225A74` |   | RW | Sound: three small fields. | none known |
| `0x112D58`–`0x112D63` | `0xA0225AB0`–`0xA0225AC5` |   | RW | Sound: six words written once at start-up. | none known |

## Copies this monitor does not use

The same code serves more ports or units than the Dell has. Some of these are still written at start-up, by code that sets all copies up alike. Their meaning is taken from the copy that is used.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x111A00`–`0x111BFF` | `0xA0223400`–`0xA02237FD` |   | W | Unused copy: Panel link electrical stage for two more ports. | Inferred | none known |
| `0x111E00`–`0x111FFF` | `0xA0223C00`–`0xA0223FFD` |   | RW | Unused copy: Side channel transmitters for two more ports. | Inferred | none known |
| `0x112200`–`0x1122A4` | `0xA0224400`–`0xA0224548` |   | W | Unused copy: Side channel transmitter for a fifth port, laid out like the panel's. | Inferred | none known |
| `0x114030`–`0x1142C1` | `0xA0228060`–`0xA0228581` |   | RW | Unused copy: Hot plug and interrupt block for a fifth panel port. | Inferred | none known |
