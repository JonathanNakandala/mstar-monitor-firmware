# Registers: Video scaler and picture processing

Part of the [register reference](../register-reference.md), from the Dell UP2718Q's firmware. The reference explains the columns and how sure each word is.

> [!WARNING]
> **Knowing a register does not make it safe to write.** Some writes can damage hardware (the panel's power and clock,
> the LEDs, the fan), erase the flash chip or stop the monitor until mains power is removed. Never write a register on a
> real monitor because it is listed here. Reading a wrong address can also
> [hang the monitor](../registers.md#registers-that-are-dangerous-to-read).

What the picture blocks do: [Picture hardware](../picture-hardware.md) and [Colour and HDR blocks](../colour.md).

## The scaler's sub-banks

Most scaler registers are known only by their [sub-bank](../registers.md#sub-banks): the page of registers they stand in. This says what a page is for, not what each register in it does. Do not read a meaning for one register out of it.

| Sub-bank | What the page is for | How known |
| --- | --- | --- |
| `00` | Chip-wide control of the scaler: interrupts and double buffering. | Inferred |
| `01` | Input settings shared by the capture paths. | Not understood |
| `02` | Input processing of the main window: shrinking filter and input colour conversion. | Inferred |
| `04` | The same input processing for the second window. | Inferred |
| `05` | A picture quality block; its job is not established. | Not understood |
| `06` | Noise reduction tables. | Inferred |
| `07` | Noise reduction, continued. | Not understood |
| `08` | Line buffer and line count control. | Not understood |
| `0A` | De-interlacing and film mode. | Inferred |
| `0B` | Detection of black bars and noise, used by de-interlacing. | Inferred |
| `0C` | Detection of blocking and noise, and removal of blocking. | Inferred |
| `0D` | Limits of the picture memory the scaler may write. | Inferred |
| `0F` | The scaled picture on its way to the output. | Inferred |
| `10` | Video output: total size, visible window, colour matrix, background colour. | Inferred |
| `11` | Set-up of a second picture memory that this firmware does not use. | Not understood |
| `12` | Picture memory of the scaler: addresses, line lengths, how much is read and written. | Inferred |
| `14` | One register; job not known. | Not understood |
| `16` | Panel overdrive (speeding up pixel changes): switches and tables. | Inferred |
| `18` | Contrast, saturation and related colour adjustments. | Inferred |
| `19` | Sharpness filter numbers. | Inferred |
| `1A` | Dynamic contrast: brightness histogram and tone curve. | Inferred |
| `1B` | Colour processing next to dynamic contrast. | Not understood |
| `1C` | Separate hue, saturation and brightness adjustment for each colour. | Inferred |
| `1E` | Picture quality numbers; job not established. | Not understood |
| `1F` | Dynamic scaling control and its buffer. | Inferred |
| `20` | How memory and line buffers are divided between the windows. | Not understood |
| `21` | Filling in colour detail (chroma up-sampling) and edges. | Not understood |
| `22` | Motion-compensated de-interlacing. | Inferred |
| `23` | Scaling: ratios, starting points and filters. | Inferred |
| `24` | Panel gamma control. | Inferred |
| `25` | Gamut matrix, gain and offset of red, green and blue, gamma tables, test output. | Inferred |
| `26` | Removal of mosquito and spike noise. | Inferred |
| `27` | A large block of picture quality numbers; job not established. | Not understood |
| `2A` | Motion-compensated noise reduction. | Not understood |
| `2B` | Colour saturation. | Inferred |
| `2D` | Ports that load tables. | Inferred |
| `2E` | Local dimming of the backlight. | Inferred |
| `2F` | Written while capture and scaling are set up. | Not understood |
| `30` | Spare registers used as flags by the software. | Inferred |
| `31` | Picture memory control. | Not understood |
| `32` | Picture memory of the windows: addresses and format. | Inferred |
| `33` | Picture memory control. | Not understood |
| `38` | Picture quality numbers. | Not understood |
| `3D` | Picture quality numbers. | Not understood |
| `40` | Splitting the work over two paths. | Inferred |
| `42` | Control of the HDR path. | Inferred |
| `47` | Statistics used to remove blocking. | Inferred |
| `4C` | Capture of a rectangle or a frame. | Inferred |
| `4E` | Scaling in the capture path. | Not understood |
| `4F` | One register; job not known. | Not understood |
| `51` | Choice of memory unit. | Not understood |
| `52` | A second set of picture memory addresses. | Inferred |
| `54` | Job not known. | Not understood |
| `55` | A block that no code found writes; job not known. | Not understood |
| `57` | Set-up for loading registers from memory. | Not understood |
| `58` | Set-up for loading registers from memory. | Not understood |
| `59` | Picture quality numbers. | Not understood |
| `5A` | Picture quality numbers. | Not understood |
| `5B` | Picture quality numbers. | Not understood |
| `5C` | Used by the switch-over at the next picture (double buffering). | Not understood |
| `5E` | Picture quality numbers. | Not understood |
| `5F` | Picture quality numbers. | Not understood |
| `60` | Detection of the width of blocking patterns. | Inferred |
| `65` | Capture rectangle of a window. | Inferred |
| `67` | Engine that copies tables from memory into the video blocks. | Inferred |
| `6A` | Written at start-up only. | Not understood |
| `6B` | Written at start-up only. | Not understood |
| `70` | Picture quality numbers. | Not understood |
| `76` | Picture quality numbers. | Not understood |
| `77` | Panel uniformity correction. | Inferred |
| `79` | HDR input stage. | Inferred |
| `7A` | HDR: 3D colour table and tone tables. | Inferred |
| `7B` | HDR: colour matrices and curves. | Inferred |
| `7C` | HDR: points of the tone curve. | Inferred |
| `7F` | Choice of memory unit. | Not understood |
| `82` | Second-window copy of sub-bank 02. | Inferred |
| `8C` | Second-window copy of sub-bank 0C. | Inferred |
| `98` | Second-window copy of sub-bank 18. | Inferred |
| `C2` | Second-window copy of sub-bank 42. | Inferred |
| `C7` | Written by picture tables only; job not known. | Not understood |
| `D4` | Second-window copy of sub-bank 54. | Not understood |
| `F9` | Second-window copy of sub-bank 79. | Inferred |
| `FA` | Second-window copy of sub-bank 7A. | Inferred |
| `FB` | Second-window copy of sub-bank 7B. | Inferred |
| `FC` | Second-window copy of sub-bank 7C. | Inferred |

## Second window

Bank `0x102B`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x102B00` | `0xA0205600` |   | RW | Chooses the page seen in the second-window copy of the scaler. | Emulator | picture |

## Video scaler

Bank `0x102F`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x102F00` | `0xA0205E00` |   | RW | Chooses which page (sub-bank) of the video scaler the rest of bank 0x102F shows. | Code | picture |

## Scaler sub-bank 0A

Bank `0x102F`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| sub `0A`, `42` | `0xA0205E84` |   | ? | Written about once per picture. | Inferred (driver code) | picture |

## Scaler sub-bank 0F

Bank `0x102F`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| sub `0F`, `0E`–`15` | `0xA0205E1C`–`0xA0205E29` |   | W | Position of the stock white test pattern. | Emulator | picture |
| sub `0F`, `2F` | `0xA0205E5D` |   | W | Colour and mode of that test pattern. | Inferred | picture |
| sub `0F`, `A8`–`A9` | `0xA0205F50`–`0xA0205F51` | 0-11 | W | Line at which the output frame waits for the input. A constant of the FreeSync mode (2225 lines) is used in that mode. | Emulator | picture |

## Scaler sub-bank 10

Bank `0x102F`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| sub `10`, `03`–`09` | `0xA0205E05`–`0xA0205E11` |   | W | Widths of the output sync pulses, and where the vertical sync starts and ends. | Inferred (driver code) | picture |
| sub `10`, `10`–`17` | `0xA0205E20`–`0xA0205E2D` |   | W | Where the picture is shown: horizontal and vertical start and end. | Inferred | picture |
| sub `10`, `18`–`1B` | `0xA0205E30`–`0xA0205E35` |   | RW | Total width and height of the output picture, the width stored as one less. In FreeSync mode the height is 2235 lines instead of 2222. | Inferred | picture |
| sub `10`, `1F` | `0xA0205E3D` | 2 | W | Set when the FreeSync mode starts. | Inferred | picture |
| sub `10`, `21` | `0xA0205E41` | 1 | W | Manual control of the output vertical sync, rewritten often to keep output in step with input. Bit 1 is set when the FreeSync mode starts. | Inferred | picture |
| sub `10`, `33`–`35` | `0xA0205E65`–`0xA0205E69` |   | RW | Colour of the area outside the picture (red, green, blue). | Inferred | picture |
| sub `10`, `39`–`3D` | `0xA0205E71`–`0xA0205E79` |   | W | Panel timing mode, set when the output is kept in step with the input. Bit 7 of 0x3D is set in FreeSync mode. | Inferred | picture |
| sub `10`, `46`–`47` | `0xA0205E8C`–`0xA0205E8D` |   | W | Whether the menu layer passes through this output path. | Inferred | picture |
| sub `10`, `48` | `0xA0205E90` |   | W | Cleared while a stock test pattern is shown and put back after. | Inferred (driver code) | picture |
| sub `10`, `4C`–`5D` | `0xA0205E98`–`0xA0205EB9` |   | W | Output colour matrix: nine numbers that mix red, green and blue. Their values change with HDR. | Inferred | picture |
| sub `10`, `5E`–`5F` | `0xA0205EBC`–`0xA0205EBD` |   | W | Enable and range bits of the matrix. | Inferred | picture |
| sub `10`, `8C`–`8D` | `0xA0205F18`–`0xA0205F19` |   | W | Set up once when the video output is initialised. | Inferred | picture |
| sub `10`, `A0`–`A1` | `0xA0205F40`–`0xA0205F41` |   | RW | Which menu layers are mixed in, changed by the colour code. | Inferred | picture |

## Scaler sub-bank 1A

Bank `0x102F`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| sub `1A`, `08`–`09` | `0xA0205E10`–`0xA0205E11` |   | W | Brightness histogram: enable and a per-picture request and ready exchange. | Inferred | picture |
| sub `1A`, `10`–`11` | `0xA0205E20`–`0xA0205E21` |   | W | Black and white level stretching. | Inferred | picture |
| sub `1A`, `28`–`29` | `0xA0205E50`–`0xA0205E51` |   | W | Colour strength correction. | Inferred | picture |

## Scaler sub-bank 1C

Bank `0x102F`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| sub `1C`, `F2`–`F5` | `0xA0205FE4`–`0xA0205FE9` |   | RW | Port that loads the table of the saturation adjustment (address, data, control). | Inferred | picture |
| sub `1C`, `FA`–`FD` | `0xA0205FF4`–`0xA0205FF9` |   | RW | Port that loads the table of the hue adjustment (address, data, control). | Inferred | picture |

## Scaler sub-bank 20

Bank `0x102F`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| sub `20`, `20`–`2B` | `0xA0205E40`–`0xA0205E55` | 1-2 | W | Bits set while a test pattern is shown. | Inferred | picture |
| sub `20`, `34`–`37` | `0xA0205E68`–`0xA0205E6D` |   | W | Two values used in the FreeSync mode and two others otherwise. | Emulator | picture |

## Scaler sub-bank 23

Bank `0x102F`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| sub `23`, `82`–`8B` | `0xA0205F04`–`0xA0205F15` |   | RW | Port that loads the filter numbers of the picture resizer. | Inferred | picture |

## Scaler sub-bank 25

Bank `0x102F`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| sub `25`, `02`–`03` | `0xA0205E04`–`0xA0205E05` |   | W | Enable bits of the first gain and offset stage after the picture processing. | Inferred | picture |
| sub `25`, `22`–`23` | `0xA0205E44`–`0xA0205E45` |   | W | Enable bits of the second gain and offset stage. | Inferred | picture |
| sub `25`, `24`–`35` | `0xA0205E48`–`0xA0205E69` |   | W | Gamut matrix: nine numbers that map one set of colours onto another. | Inferred | picture |
| sub `25`, `48`–`59` | `0xA0205E90`–`0xA0205EB1` |   | W | Gain and offset for each channel after the matrix (the menu's colour gain and offset). | Inferred | picture |
| sub `25`, `60`–`69` | `0xA0205EC0`–`0xA0205ED1` |   | W | Show one solid colour in place of the picture; used by stock test screens. | Inferred | picture |
| sub `25`, `78`–`7F` | `0xA0205EF0`–`0xA0205EFD` |   | W | Set together with the tables that undo the gamma curve. | Inferred | picture |
| sub `25`, `F0`–`F5` | `0xA0205FE0`–`0xA0205FE9` |   | RW | Port that loads the gamma tables (enable, address, data). | Inferred | picture |

## Scaler sub-bank 2D

Bank `0x102F`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| sub `2D`, `C0`–`E3` | `0xA0205F80`–`0xA0205FC5` |   | RW | Table port: start, poll, address and data. Which tables go through it is only partly known. | Inferred | picture |

## Scaler sub-bank 77

Bank `0x102F`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| sub `77`, `20`–`5D`<br>sub `77`, `5F`–`A9` | `0xA0205E40`–`0xA0205EB9`<br>`0xA0205EBD`–`0xA0205F51` |   | RW | Numbers and picture geometry of the uniformity correction. | Inferred | picture |
| sub `77`, `5E` | `0xA0205EBC` | 0-2 | RW | Panel uniformity compensation: 7 is on, 0 is off. | Emulator | picture |

## Scaler sub-bank 79

Bank `0x102F`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| sub `79`, `06`–`0D` | `0xA0205E0C`–`0xA0205E19` |   | RW | Per-window enable and control of the HDR input stage. | Inferred | picture |
| sub `79`, `0E` | `0xA0205E1C` | 4-7 | W | Colour format path of the HDR block. | Inferred | picture |
| sub `79`, `10`–`13` | `0xA0205E20`–`0xA0205E25` |   | W | Picture size given to the HDR block. | Emulator | picture |

## Scaler sub-bank 7A

Bank `0x102F`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| sub `7A`, `02`–`03` | `0xA0205E04`–`0xA0205E05` | 0,12-15 | W | HDR stage: off bit (1 is off) and path code. | Inferred | picture |
| sub `7A`, `04`–`05` | `0xA0205E08`–`0xA0205E09` | 0-3,5,6 | W | Enable bits of the parts of the HDR stage. | Inferred | picture |
| sub `7A`, `40`–`63` | `0xA0205E80`–`0xA0205EC5` |   | W | A curve of 32 points and two numbers. | Inferred | picture |
| sub `7A`, `70`–`75` | `0xA0205EE0`–`0xA0205EE9` |   | RW | Values of one HDR part. | Inferred | picture |
| sub `7A`, `80`–`99` | `0xA0205F00`–`0xA0205F31` |   | W | Input range and scaling of the 3D table stage. | Inferred | picture |
| sub `7A`, `A0`–`B3` | `0xA0205F40`–`0xA0205F65` |   | W | Fixed reset values of the 3D table stage, and one separate switch. | Inferred | picture |
| sub `7A`, `C2`–`C5` | `0xA0205F84`–`0xA0205F89` |   | W | Port that loads a curve of 512 points: address, data, and a handshake. | Inferred | picture |
| sub `7A`, `E0`–`E5` | `0xA0205FC0`–`0xA0205FC9` |   | W | Set-up for loading the 3D colour table from memory; several values differ with HDR. | Inferred | **data**, **hang** |
| sub `7A`, `E8`–`FB` | `0xA0205FD0`–`0xA0205FF5` |   | W | Colour conversion numbers of the HDR path, per window. | Inferred | picture |

## Scaler sub-bank 7B

Bank `0x102F`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| sub `7B`, `10`–`2D` | `0xA0205E20`–`0xA0205E59` |   | W | Colour conversion numbers of the HDR path; they differ between SDR and HDR. | Emulator | picture |
| sub `7B`, `40`–`51` | `0xA0205E80`–`0xA0205EA1` |   | W | A 3x3 colour matrix of the HDR path. | Inferred | picture |
| sub `7B`, `70`–`75` | `0xA0205EE0`–`0xA0205EE9` |   | W | Upper limits written with a colour matrix. | Inferred | picture |
| sub `7B`, `80`–`8F` | `0xA0205F00`–`0xA0205F1D` |   | W | Lower and upper limits of a colour matrix. | Emulator | picture |

## Scaler sub-bank 7C

Bank `0x102F`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| sub `7C`, `04`–`7F` | `0xA0205E08`–`0xA0205EFD` |   | W | Codes and point positions of a first curve table. | Inferred | picture |
| sub `7C`, `A0`–`AF` | `0xA0205F40`–`0xA0205F5D` |   | W | Codes for eight parts of the tone curve. | Inferred | picture |
| sub `7C`, `B0`–`DF` | `0xA0205F60`–`0xA0205FBD` |   | W | Positions of the points of the tone curve. | Inferred | picture |

## Direct windows into the scaler

Bank `0x131A`. Which other monitors' firmware uses these banks is not recorded.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x131A06`–`0x131A07` | `0xA026340C`–`0xA026340D` |   | W | Set to 1 at start-up from a table. | Inferred | picture |
| `0x131A60`–`0x131A6F` | `0xA02634C0`–`0xA02634DD` |   | W | Direct window to the dynamic contrast curve: high 8 bits of points 1 to 16. | Inferred | picture |
| `0x131AEC`–`0x131AEF` | `0xA02635D8`–`0xA02635DD` |   | W | The two end points of the same curve, 10 bits. | Inferred | picture |
| `0x131AF0`–`0x131AF4` | `0xA02635E0`–`0xA02635E8` |   | RW | Low two bits of the curve points, packed. | Inferred | picture |

## Looked at, not understood

The firmware's use of these was looked at, and what they do is still not known. Each line says only what was found, such as when the firmware touches them.

### Scaler sub-bank 7A: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| sub `7A`, `06`–`0B` | `0xA0205E0C`–`0xA0205E15` |   | W | Three values of one HDR part. | picture |
| sub `7A`, `76`–`7B` | `0xA0205EEC`–`0xA0205EF5` |   | W | Values and a flag of another HDR part. | picture |
| sub `7A`, `B6`–`B7` | `0xA0205F6C`–`0xA0205F6D` |   | W | A flag and a small value. | picture |

### Scaler sub-bank 7B: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| sub `7B`, `6E`–`6F` | `0xA0205EDC`–`0xA0205EDD` |   | W | Written for each window. | picture |
| sub `7B`, `7E`–`7F` | `0xA0205EFC`–`0xA0205EFD` |   | W | One value when enabled. | picture |

### Direct windows into the scaler: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x1318FC` | `0xA02631F8` |   | W | Set to 1 at start-up from a table. | picture |

### Direct window into the HDR block: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x137A94`–`0x137A95` | `0xA026F528`–`0xA026F529` |   | W | Direct window to one HDR register, written by the colour format code. | picture |
