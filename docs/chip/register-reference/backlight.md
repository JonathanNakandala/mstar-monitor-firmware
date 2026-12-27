# Registers: Backlight: local dimming and the LED link

Part of the [register reference](../register-reference.md), from the Dell UP2718Q's firmware. The reference explains the columns and how sure each word is.

> [!WARNING]
> **Knowing a register does not make it safe to write.** Some writes can damage hardware (the panel's power and clock,
> the LEDs, the fan), erase the flash chip or stop the monitor until mains power is removed. Never write a register on a
> real monitor because it is listed here. Reading a wrong address can also
> [hang the monitor](../registers.md#registers-that-are-dangerous-to-read).

How dimming works: [Backlight and dimming](../backlight.md).

The LED serial link's chip select, data and clock decide what reaches the LEDs. The firmware's limits on drive are [software only](../backlight.md#limits-and-heat).

## Local dimming (scaler sub-bank 2E)

Bank `0x102F`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| sub `2E`, `02` | `0xA0205E04` | 0 | W | Local dimming on or off (bit 0). | Inferred | picture |
| sub `2E`, `03` | `0xA0205E05` | 7 | R | Reset of the local dimming block (bit 7). | Inferred | picture |
| sub `2E`, `06`–`07` | `0xA0205E0C`–`0xA0205E0D` |   | RW | Size of the grid used to measure the picture: width minus 1 and height minus 1. | Inferred | picture |
| sub `2E`, `08`–`0B` | `0xA0205E10`–`0xA0205E15` |   | RW | Memory address of the per-zone measurements, first buffer. A wrong address makes the block write over memory. | Inferred | **data**, **hang** |
| sub `2E`, `0C`–`0F` | `0xA0205E18`–`0xA0205E1D` |   | RW | Memory address of the per-zone measurements, second buffer. | Inferred | **data**, **hang** |
| sub `2E`, `10`–`13` | `0xA0205E20`–`0xA0205E25` |   | RW | Memory address of the per-zone measurements, third buffer. | Inferred | **data**, **hang** |
| sub `2E`, `14`–`17` | `0xA0205E28`–`0xA0205E2D` |   | RW | Memory address of the per-zone measurements, fourth buffer. | Inferred | **data**, **hang** |
| sub `2E`, `32`–`35` | `0xA0205E64`–`0xA0205E69` |   | W | How much the picture is shrunk across before it is measured. | Inferred | picture |
| sub `2E`, `36`–`39` | `0xA0205E6C`–`0xA0205E71` |   | W | How much the picture is shrunk down before it is measured. | Inferred | picture |
| sub `2E`, `3A` | `0xA0205E74` |   | W | Threshold of a horizontal smoothing filter before measuring. | Inferred | picture |
| sub `2E`, `3B` | `0xA0205E75` | 4-5 | W | Smoothing filter on (bit 4) and its step (bit 5). | Inferred | picture |
| sub `2E`, `3E` | `0xA0205E7C` |   | W | How a zone's level is picked between the average and the brightest point of its area (0 in Normal, 8 in Vivid). | Emulator | none known |
| sub `2E`, `3F` | `0xA0205E7D` | 0-1 | RW | Write the brightest value of each block to memory. | Inferred | picture |
| sub `2E`, `44` | `0xA0205E88` |   | RW | Test pulse: number of the LED to light. | Inferred | **hardware**, picture |
| sub `2E`, `45` | `0xA0205E89` | 4-7 | RW | Test pulse: mode, and the high bits of the LED number. | Inferred | **hardware** |
| sub `2E`, `46` | `0xA0205E8C` |   | RW | Test pulse: LED level. | Inferred | **hardware** |
| sub `2E`, `47` | `0xA0205E8D` |   | RW | Test pulse: compensation level. | Inferred | picture |
| sub `2E`, `48` | `0xA0205E90` |   | RW | Strength of the first smoothing across neighbouring zones. | Inferred | picture |
| sub `2E`, `4A` | `0xA0205E94` |   | W | Local dimming strength. 0 gives an evenly lit backlight (stock SDR); 255 is full dimming (stock HDR). Both looks were seen on the monitor; that this register makes the difference is from the firmware. | Emulator | picture |
| sub `2E`, `4B` | `0xA0205E95` |   | W | Scales the backlight copy of the levels, as value/255. | Inferred | picture |
| sub `2E`, `52` | `0xA0205EA4` |   | RW | Largest change of a zone's level from one picture to the next. | Inferred | picture |
| sub `2E`, `60`–`63` | `0xA0205EC0`–`0xA0205EC5` |   | W | How the zone grid is stretched back to picture size, across. | Inferred | picture |
| sub `2E`, `64`–`67` | `0xA0205EC8`–`0xA0205ECD` |   | W | How the zone grid is stretched back to picture size, down. | Inferred | picture |
| sub `2E`, `68`–`69` | `0xA0205ED0`–`0xA0205ED1` |   | W | Step through the table of how light spreads, across. | Inferred | picture |
| sub `2E`, `6A`–`6B` | `0xA0205ED4`–`0xA0205ED5` |   | W | Step through the table of how light spreads, down. | Inferred | picture |
| sub `2E`, `6E` | `0xA0205EDC` | 0-2,4-5 | RW | Modes for edge-lit backlights, and the packing of data sent to the LEDs. | Inferred | **hardware**, picture |
| sub `2E`, `6F` | `0xA0205EDD` |   | RW | Edge-lit mode type. | Inferred | picture |
| sub `2E`, `70`–`73` | `0xA0205EE0`–`0xA0205EE5` |   | W | Starting point in the light spread table, left side. | Inferred | picture |
| sub `2E`, `74`–`77` | `0xA0205EE8`–`0xA0205EED` |   | W | Starting point in the light spread table, vertical. | Inferred | picture |
| sub `2E`, `78` | `0xA0205EF0` |   | W | Edge handling of the light spread, and part of the compensation blend. | Inferred | picture |
| sub `2E`, `79` | `0xA0205EF1` | 2,5,7 | W | Dithering of the compensation and blend, and right-edge handling. Picture tables also set it. | Inferred | picture |
| sub `2E`, `7E` | `0xA0205EFC` |   | W | Address of the pixel compensation table. | Inferred | picture |
| sub `2E`, `7F` | `0xA0205EFD` | 2-4 | W | Writes and reads the compensation table. | Inferred | picture |
| sub `2E`, `82`–`83` | `0xA0205F04`–`0xA0205F05` |   | W | Size of the LED grid: two bytes, each stored as one less (24 by 16 zones on this monitor). It indexes the zone map, so a wrong value is untested ground. | Inferred | **hardware** |
| sub `2E`, `84` | `0xA0205F08` |   | RW | Strength of a fourth smoothing across zones. | Inferred | picture |
| sub `2E`, `85` | `0xA0205F09` |   | RW | Strength of a fifth smoothing across zones. | Inferred | picture |
| sub `2E`, `86` | `0xA0205F0C` |   | RW | Lowest level a zone may have. | Inferred | picture |
| sub `2E`, `87`<br>sub `2E`, `49` | `0xA0205F0D`<br>`0xA0205E91` |   | W | How fast a zone follows a change: one weight for getting brighter (0x87) and one for getting darker (0x49). | Emulator | none known |
| sub `2E`, `88` | `0xA0205F10` | 0-5 | RW | Bits 0 to 3 switch the four steps of each picture on (calculate, read measurements, send LED data, write compensation). Bits 4 and 5 give the LED type. | Inferred | **hardware** |
| sub `2E`, `8C` | `0xA0205F18` | 6 | W | Pixel compensation on or off (bit 6). Stock leaves it off. | Inferred | picture |
| sub `2E`, `8E` | `0xA0205F1C` |   | W | First block handled by the second unit. | Inferred | picture |
| sub `2E`, `8F` | `0xA0205F1D` |   | W | Last block handled by the first unit. | Inferred | picture |
| sub `2E`, `94`–`96` | `0xA0205F28`–`0xA0205F2C` |   | W | Written at set-up; 0x96 is an overall backlight gain. | Inferred | picture |
| sub `2E`, `97` | `0xA0205F2D` | 0-2 | W | How the overall gain works, and how LED data is lined up. | Inferred | **hardware** |
| sub `2E`, `98` | `0xA0205F30` |   | RW | Width of the light spread grid, minus 1. | Inferred | picture |
| sub `2E`, `99` | `0xA0205F31` |   | RW | Height of the light spread grid, minus 1. | Inferred | picture |
| sub `2E`, `9A`–`9D` | `0xA0205F34`–`0xA0205F39` |   | RW | Memory address of the compensation buffer, first. | Inferred | **data**, **hang** |
| sub `2E`, `9E`–`A1` | `0xA0205F3C`–`0xA0205F41` |   | RW | Memory address of the compensation buffer, second. | Inferred | **data**, **hang** |
| sub `2E`, `A2`–`A5` | `0xA0205F44`–`0xA0205F49` |   | RW | Memory address of the compensation buffer, third. | Inferred | **data**, **hang** |
| sub `2E`, `A6`–`A9` | `0xA0205F4C`–`0xA0205F51` |   | RW | Memory address of the compensation buffer, fourth. | Inferred | **data**, **hang** |
| sub `2E`, `AA`–`AD` | `0xA0205F54`–`0xA0205F59` |   | W | Starting point in the light spread table, right side. | Inferred | picture |
| sub `2E`, `C0`–`C1` | `0xA0205F80`–`0xA0205F81` |   | RW | Size of the grid sent to the LED drivers, minus 1. | Inferred | **hardware**, picture |
| sub `2E`, `C6`–`C7` | `0xA0205F8C`–`0xA0205F8D` |   | RW | Size of the compensation grid, minus 1. | Inferred | picture |
| sub `2E`, `E0`–`E1` | `0xA0205FC0`–`0xA0205FC1` |   | W | Picture width, minus 1. | Inferred | picture |
| sub `2E`, `E2`–`E3` | `0xA0205FC4`–`0xA0205FC5` |   | W | Picture height, minus 1. | Inferred | picture |
| sub `2E`, `E4` | `0xA0205FC8` | 0-5 | W | Debug bit and output modes of light spread and compensation. | Inferred | picture |
| sub `2E`, `EC` | `0xA0205FD8` | 2-3 | RW | Style of the smoothing across zones and over time. | Inferred | picture |
| sub `2E`, `ED` | `0xA0205FD9` | 0-7 | RW | Curve applied to the input and output of the backlight path. | Inferred | picture |
| sub `2E`, `EE`–`F1` | `0xA0205FDC`–`0xA0205FE1` |   | R | Memory address of the LED data buffer. | Inferred | **data**, **hang** |
| sub `2E`, `F2`–`F5` | `0xA0205FE4`–`0xA0205FE9` |   | RW | Memory address of a buffer for edge-lit panels. | Inferred | **data**, **hang** |
| sub `2E`, `F7` | `0xA0205FED` | 7 | W | What the LED output is timed by. | Inferred | **hardware**, picture |

## Backlight side registers

Bank `0x0033`. Which other monitors' firmware uses these banks is not recorded.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x3340` | `0xA0006680` | 3-5,7 | RW | The same switches for a third port with no connector. | Inferred | picture |
| `0x33EC` | `0xA00067D8` | 0 | RW | Set first when the LED link is initialised. | Inferred | picture |

## Backlight frame engine

Bank `0x1010`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x101000`–`0x101003` | `0xA0202000`–`0xA0202005` |   | RW | The engine that sends the backlight frame: mode, a busy bit, and the length in 16-bit entries. A wrong length or source garbles what the LED drivers get. | Emulator | **hardware** |
| `0x101008`–`0x10100C` | `0xA0202010`–`0xA0202018` | 0 | RW | Start and enable of that engine. | Emulator | **hardware**, picture |

## LED serial link

Bank `0x1011`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x101190` | `0xA0202320` |   | W | LED serial link: number of bytes per transfer. | Inferred | **hardware**, picture |
| `0x101192` | `0xA0202324` | 0-2,6,7 | RW | LED serial link: enable, reset and interrupt bits (0 to 2), and clock phase and polarity (6 and 7). | Inferred | **hardware**, **data**, picture |
| `0x101193` | `0xA0202325` | 0-2 | RW | LED serial link: clock divider (the firmware sets about 9 MHz). A faster clock than the drivers allow would garble the data. | Inferred | **hardware** |
| `0x101194`–`0x101197` | `0xA0202328`–`0xA020232D` |   | W | LED serial link: delays between parts of a transfer. | Inferred | **hardware**, picture |
| `0x101198`–`0x10119F` | `0xA0202330`–`0xA020233D` | 0-11 | RW | LED serial link: bits per byte for each position in the buffer. | Inferred | **hardware**, picture |
| `0x1011BE` | `0xA020237C` | 0 | RW | Chip select of the LED drivers: low means selected. | Emulator | **hardware**, picture |

## Looked at, not understood

The firmware's use of these was looked at, and what they do is still not known. Each line says only what was found, such as when the firmware touches them.

### Local dimming (scaler sub-bank 2E): not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| sub `2E`, `7A`–`7B` | `0xA0205EF4`–`0xA0205EF5` |   | W | Written at set-up. | picture |
| sub `2E`, `80` | `0xA0205F00` |   | R | Read but never written. | picture |
| sub `2E`, `8D` | `0xA0205F19` |   | W | Written at set-up. | picture |
| sub `2E`, `AE`–`B1` | `0xA0205F5C`–`0xA0205F61` |   | RW | Read and written at set-up. | picture |
| sub `2E`, `BE`–`BF` | `0xA0205F7C`–`0xA0205F7D` |   | W | Written with the test override. | picture |
| sub `2E`, `C2`–`C3` | `0xA0205F84`–`0xA0205F85` |   | W | Written at set-up. | picture |
| sub `2E`, `F8`–`F9` | `0xA0205FF0`–`0xA0205FF1` |   | W | Written with the test override. | picture |
| sub `2E`, `FC`–`FF` | `0xA0205FF8`–`0xA0205FFD` |   | RW | Read and written together. | picture |

### Backlight side registers: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x3304`–`0x3305` | `0xA0006608`–`0xA0006609` |   | RW | Read and written when the dimming statistics are read. | picture |
| `0x3343` | `0xA0006685` |   | W | Written once for the third port. | ? |
| `0x3344`–`0x3347` | `0xA0006688`–`0xA000668D` | 0-15 | W | Values cleared together with a test override of the backlight. | ? |
| `0x338C` | `0xA0006718` | 6 | W | Set and cleared with the same test override. | ? |

### Backlight frame engine: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x101054`–`0x10105D` | `0xA02020A8`–`0xA02020B9` |   | W | Three words written when the pins are set up. | **hardware** |

### LED serial link: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x1011B8` | `0xA0202370` | 0 | W | Written once when the LED link is initialised. | **hardware**, picture |
