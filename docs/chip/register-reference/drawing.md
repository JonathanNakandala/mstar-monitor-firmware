# Registers: Menu drawing and graphics layers

Part of the [register reference](../register-reference.md), from the Dell UP2718Q's firmware. The reference explains the columns and how sure each word is.

> [!WARNING]
> **Knowing a register does not make it safe to write.** Some writes can damage hardware (the panel's power and clock,
> the LEDs, the fan), erase the flash chip or stop the monitor until mains power is removed. Never write a register on a
> real monitor because it is listed here. Reading a wrong address can also
> [hang the monitor](../registers.md#registers-that-are-dangerous-to-read).

How a program draws: [Drawing on the screen](../../osd/drawing.md).

## 2D drawing engine

Bank `0x1028`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x102800`–`0x102801` | `0xA0205000`–`0xA0205001` | 0 | RW | 2D drawing engine: bit 0 switches it on; other bits are set for each operation (blending, dithering, clipping). | Inferred | **hang** |
| `0x102802`–`0x102803` | `0xA0205004`–`0xA0205005` | 1 | RW | 2D engine configuration. Bit 1 set means the engine was already set up. | Inferred | **hang** |
| `0x10280E`–`0x10280F` | `0xA020501C`–`0xA020501D` |   | R | Status of the 2D engine. The firmware waits here until it is idle. | Inferred | none known |
| `0x102820`–`0x102827` | `0xA0205040`–`0xA020504D` |   | RW | How drawing combines with what is already there: raster operation, blend factor and fixed alpha (transparency). | Inferred | picture |
| `0x102828`–`0x102837` | `0xA0205050`–`0xA020506D` |   | RW | Colour keys: the range of colours treated as see-through, for source and destination. | Inferred | picture |
| `0x102838`–`0x102839` | `0xA0205070`–`0xA0205071` |   | RW | How the colour key compares. | Inferred | picture |
| `0x102840`–`0x102843` | `0xA0205080`–`0xA0205085` |   | RW | Address in memory of the bitmap to copy from. The engine reads wherever this points. | Inferred | **data**, **hang** |
| `0x10284C`–`0x10284F` | `0xA0205098`–`0xA020509D` |   | RW | Address in memory where menu pixels are written. A wrong value overwrites memory in use. | Inferred | **data**, **hang** |
| `0x102850`–`0x102855` | `0xA02050A0`–`0xA02050A9` |   | R | Queue of commands kept in memory: start and size. 0x854 also holds the blend operation. | Inferred | **data**, **hang** |
| `0x102856`–`0x102859` | `0xA02050AC`–`0xA02050B1` |   | R | Blend flags and a constant colour. | Inferred | picture |
| `0x10285A`–`0x10285F` | `0xA02050B4`–`0xA02050BD` |   | RW | Port that loads a palette of 256 colours. | Inferred | picture |
| `0x102860`–`0x102861` | `0xA02050C0`–`0xA02050C1` |   | RW | Bytes per row of the source bitmap. | Inferred | picture |
| `0x102864`–`0x102865` | `0xA02050C8`–`0xA02050C9` |   | RW | A number the driver writes and then waits to read back, to know a job is finished. | Inferred | **hang** |
| `0x102866`–`0x102867` | `0xA02050CC`–`0xA02050CD` |   | RW | Bytes per row of the destination. | Inferred | **data**, **hang** |
| `0x102868`–`0x102869` | `0xA02050D0`–`0xA02050D1` |   | RW | Pixel format of source (low byte) and destination (high byte). | Inferred | picture |
| `0x1028AA`–`0x1028B1` | `0xA0205154`–`0xA0205161` |   | RW | Clip rectangle: nothing is drawn outside it. It is the only limit on a wrong rectangle. | Inferred | **data** |
| `0x1028B2`–`0x1028B3` | `0xA0205164`–`0xA0205165` | 0-1 | RW | Rotation (0, 90, 180 or 270 degrees) and colour key mode of a copy. | Inferred | picture |
| `0x1028B8`–`0x1028BB` | `0xA0205170`–`0xA0205175` |   | R | Constant colour used by the copy's colour key. | Inferred | picture |
| `0x1028BC`–`0x1028BF` | `0xA0205178`–`0xA020517D` |   | RW | Position offset of a copy. | Inferred | picture |
| `0x1028C0`–`0x1028C1` | `0xA0205180`–`0xA0205181` |   | RW | Writing this starts the drawing (line, rectangle or copy). It starts a memory write. | Inferred | **data**, **hang** |
| `0x1028C2`–`0x1028C7` | `0xA0205184`–`0xA020518D` |   | RW | Line drawing: step, style and length. | Inferred | picture |
| `0x1028C8`–`0x1028CB` | `0xA0205190`–`0xA0205195` |   | RW | Source step per destination pixel, for copies that stretch. | Inferred | picture |
| `0x1028CC`–`0x1028CF` | `0xA0205198`–`0xA020519D` |   | R | Slant used for italic text. | Inferred | picture |
| `0x1028D0`–`0x1028DB` | `0xA02051A0`–`0xA02051B5` |   | RW | Corner coordinates of rectangle, line or copy. | Inferred | **data** |
| `0x1028DC`–`0x1028DF` | `0xA02051B8`–`0xA02051BD` |   | RW | Width and height of the source of a copy. | Inferred | picture |
| `0x1028E0`–`0x1028E3` | `0xA02051C0`–`0xA02051C5` |   | RW | Colour of a fill or line. | Inferred | picture |
| `0x1028E4`–`0x1028FF` | `0xA02051C8`–`0xA02051FD` |   | RW | Colour change per pixel, for gradient fills. | Inferred | picture |

## Overlay (menu) engine

Bank `0x1029`. Which other monitors' firmware uses these banks is not recorded.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x102902` | `0xA0205204` | 0-2,4-5 | RW | Overlay (menu) engine: a count and a colour depth code. | Inferred | none known |

## Graphics layers

Banks `0x1202`, `0x1203`, `0x1204`, `0x1205`, `0x1207`, `0x1208`, `0x1209`, `0x120A`, `0x120B`, `0x120C`, `0x120D`, `0x120F`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x120200`–`0x120201` | `0xA0240400`–`0xA0240401` |   | RW | Graphics layer block: mode and enable. | Inferred | picture |
| `0x1202FE`–`0x1202FF` | `0xA02405FC`–`0xA02405FD` |   | RW | Chooses which page of the graphics layer registers is seen at banks 0x1202 and 0x1203. | Inferred | picture |
| `0x120300`–`0x120301` | `0xA0240600`–`0xA0240601` |   | RW | Graphics window: enable and pixel format. | Inferred | picture |
| `0x120302`–`0x120305` | `0xA0240604`–`0xA0240609` |   | RW | Memory address of the window's picture. | Inferred | **data** |
| `0x12030A`–`0x12030B` | `0xA0240614`–`0xA0240615` |   | RW | Where the window starts and ends across. | Inferred | picture |
| `0x120310`–`0x120315` | `0xA0240620`–`0xA0240629` |   | RW | Where the window starts and ends down, and bytes per row. | Inferred | picture |
| `0x120452`–`0x120461`<br>`0x120752`–`0x120761`<br>`0x120A52`–`0x120A61`<br>`0x120D52`–`0x120D61` | `0xA02408A4`–`0xA02408C1`<br>`0xA0240EA4`–`0xA0240EC1`<br>`0xA02414A4`–`0xA02414C1`<br>`0xA0241AA4`–`0xA0241AC1` |   | RW | Vertical stretch of a layer: source height, destination height, ratio. One per layer at 0x1204, 0x1207, 0x120A and 0x120D. | Inferred | none known |
| `0x120502`–`0x120503` | `0xA0240A04`–`0xA0240A05` |   | RW | Which output the layer is mixed into. | Inferred | picture |
| `0x120564`–`0x120569` | `0xA0240AC8`–`0xA0240AD1` |   | RW | Window position and size, read and written by the firmware's geometry code. | Inferred (driver code) | picture |
| `0x120576`–`0x120577` | `0xA0240AEC`–`0xA0240AED` |   | RW | Controls writing of the layer's palette. | Inferred | picture |
| `0x120802`–`0x120869`<br>`0x120B02`–`0x120B69` | `0xA0241004`–`0xA02410D1`<br>`0xA0241604`–`0xA02416D1` |   | RW | Layer control: where the layer goes and window values (banks 0x1208 and 0x120B). | Inferred | none known |
| `0x120900`–`0x12091B` | `0xA0241200`–`0xA0241235` |   | RW | Graphics layer 2 window: on or off, position, size, format and transparency. Layout as layer 0. | Inferred | none known |
| `0x12093C`–`0x12093F` | `0xA0241278`–`0xA024127D` |   | W | Memory address of the window's picture (layer 2). | Inferred | none known |
| `0x120C00`–`0x120C1B` | `0xA0241800`–`0xA0241835` |   | RW | Graphics layer 3 window, laid out like layer 2. | Inferred | none known |
| `0x120C3C`–`0x120C3F` | `0xA0241878`–`0xA024187D` |   | W | Memory address of the window's picture (layer 3). | Inferred | none known |
| `0x120F22`–`0x120F27` | `0xA0241E44`–`0xA0241E4D` |   | RW | Two-bit destination fields for the four layers. | Inferred | none known |

## Looked at, not understood

The firmware's use of these was looked at, and what they do is still not known. Each line says only what was found, such as when the firmware touches them.

### 2D drawing engine: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x102804`–`0x102807` | `0xA0205008`–`0xA020500D` |   | RW | Debug and buffer-level settings of the 2D engine. | **hang** |

### Overlay (menu) engine: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x10293E`–`0x10293F`<br>`0x10295E`–`0x10295F`<br>`0x10297E`–`0x10297F` | `0xA020527C`–`0xA020527D`<br>`0xA02052BC`–`0xA02052BD`<br>`0xA02052FC`–`0xA02052FD` | 0-12 | RW | Three 13-bit sizes or positions of the overlay engine. | none known |

### Graphics layers: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x120202`–`0x120203` | `0xA0240404`–`0xA0240405` |   | RW | Only read. | none known |
| `0x120248`–`0x12024B` | `0xA0240490`–`0xA0240495` |   | W | Written often with fixed small values. | picture |
| `0x120264`–`0x120269` | `0xA02404C8`–`0xA02404D1` |   | RW | Window size used when stretching. | picture |
| `0x120318`–`0x12031B` | `0xA0240630`–`0xA0240635` |   | RW | Only read. | none known |
| `0x12031C`–`0x120323` | `0xA0240638`–`0xA0240645` |   | RW | Position offset and transparency of the window. | picture |
| `0x12050A`–`0x12050B` | `0xA0240A14`–`0xA0240A15` |   | RW | Set with palette writes. | picture |
| `0x120532`–`0x120533` | `0xA0240A64`–`0xA0240A65` |   | RW | Set up at boot. | picture |
