# How different monitors make their menus

Monitors with the same chip do not all build their menus the same way. Two ways were found and a third is only suspected. Which one
yours uses decides which tools work on it, and what can be changed.

*Code* means read in the firmware, *emulator* seen when it ran there. **Only the Dell UP2718Q's menu was seen on a real monitor.**

## The two ways in short

| | **Drawn pictures** (window toolkit and graphics layer) | **Character cells** |
|---|---|---|
| Idea | The program paints boxes, pictures and text into a buffer in memory. A layer shows the buffer over the video | The program fills a grid with character numbers. The hardware looks up each character's shape and shows the grid |
| Like | A web page on a canvas | An old home computer's text screen |
| Used by | Dell UP2718Q and UP3218K, Samsung Odyssey G5; LG 28MQ780 probably | KTC M27P20P, Cooler Master GP27U, Dough Spectrum One |
| Memory | About 17 MB per full 4K buffer | A few KB inside the chip |
| Colours | 16-bit colour (32 levels each of red, green and blue), or 32-bit | A palette; each cell uses 2 to 8 entries of it |
| Text and pictures | In partitions of their own | Inside the program |
| Smooth letters | Yes, four shades | Text no; icons have up to 4 or 8 colours |
| Easy to change | Words, pictures, fonts: data only | Words, if the letters exist: but that changes the program |
| Recognised by | Picture and text partitions | No text partition; `app-strings menu` finds tables |

HP U28, Dell S718QL, LG 27GP950 and LG 27GL850: **not worked out**.

## Drawn pictures

```mermaid
flowchart TD
    T[("Tables: windows,<br/>places, colours, keys")] --> W["Window toolkit"]
    R[("Partitions: texts,<br/>fonts, pictures")] --> W
    W --> E["2D engine<br/>fills, copies, text"]
    E --> H["Hidden buffer"]
    H -->|"changed parts"| S["Shown buffer"]
    S --> L["Graphics layer,<br/>mixed over the video"]
```

The toolkit comes with the chip maker's software; Dell changed it a little and supplied the content. Everything on screen is a window in a
table. How the engine and the layer work, and what else they can do, is under [Drawing on the screen](drawing.md).

| | Dell UP2718Q | Dell UP3218K | Samsung Odyssey G5 |
|---|---|---|---|
| Layer | 3840 x 2160, one | 7680 x 4320 out of two layers side by side, enlarged twice | As large as each page needs, for example 856 x 480 |
| Colour | 16-bit, see-through on or off per pixel | 16-bit | 32-bit, with soft see-through |
| Languages | 8 | 8 | 15 or 16, by version |
| Texts | 334 | 349 | 884 or 886 |
| Pictures | 169 | 228 | 452 |
| Fonts | One 32 x 32 set, another for Chinese | The same kind | Four fonts per language |

(Texts and pictures: code. Layers: emulator.)

* **Text** is a list of numbered texts per language. **Fonts** hold only the characters the menus need.
* **Pictures** are stored as plain pixels in one compressed partition: [formats and tools](pictures.md).
* **Moving things.** Anything can be redrawn at any time. The Dell's start-up logo is an
  [animation of 24 pictures](pictures.md#the-dells-start-up-logo). In the menus themselves none was seen (emulator).

| Easy | Hard |
|---|---|
| Rename, translate, replace icons, edit fonts: [data only](changing.md) | A new row: tables have no free places, so they must be copied and the program hooked |
| Fade the menu: a setting | Characters that the font lacks: a new glyph is needed |
| Put something new on top with code | Making a menu run on another monitor: every address differs |

**The window tables are laid out the same.** A decoder written for the Dell UP2718Q reads the tables of the UP3218K, the LG 28MQ780 and the
Samsung, two versions each of the UP3218K and Samsung, and found no broken entry (code). Only for the Samsung two of its checks had to be
loosened. The tables say which windows a page has and where each arrow key goes.

| | Dell UP2718Q | Dell UP3218K | LG 28MQ780 | Samsung Odyssey G5 |
|---|---|---|---|---|
| Pages of windows | 6 | 6 | 5 | 35 |
| Predicted moves of the highlight that came true in the emulator | 15 of 15 | 3 of 3 | Not tried | Not tried |

The KTC, the Cooler Master and three Dough versions have no such tables in any of eight layouts tried. They keep the number of the current
page in one byte instead (code).

**LG 28MQ780.** A routine like the Dell's was found, with 346 pictures and 20 fonts, but no text tables. The part that draws windows is switched
off in every state the emulator reached, and nothing was ever drawn. So "like the Dell" is **probable**, not shown.

## Character cells

```mermaid
flowchart TD
    P[("Inside the program:<br/>text, letters, icons,<br/>colours")] --> C["Program fills<br/>the cells"]
    C --> G["Grid: which character,<br/>which colour"]
    C --> F["Shapes and palette<br/>in the chip"]
    G --> H["Menu hardware,<br/>mixed over the video"]
    F --> H
```

The chip has a simpler block for menus. It knows no pictures, only cells of **12 x 18 dots** (KTC, Cooler Master: code and emulator).

| Part | How it works |
|---|---|
| Cell | A character number (up to 4,095) and one byte of colour |
| Shapes | 1, 2 or 3 bits per dot: 2, 4 or 8 colours. The number decides which kind a character is |
| Palette | 244 entries. That the bytes are red, green, blue in this order is inferred |
| Windows | Rectangles on a canvas of 2400 x 1350 (KTC) or 2560 x 1440 (Cooler Master), each showing a run of cells |
| Scaling | How the canvas is fitted to the 4K panel was not found |

* **Text** looks proportional although cells are fixed: the program composes a line of letters dot by dot and loads the result as new
  shapes (code). So letters need not line up with cells.
* **Where it is.** One table of about 1,000 to 1,200 letter shapes, one table of texts per menu page with all languages, and a list saying which page
  uses which. The texts are numbers of letters, not a normal text code.
* **Icons** are groups of cells whose shapes are loaded when the menu opens.
* **Languages:** 9 on the KTC, 12 on the Cooler Master. The Dough has 16 tables of text; `mstarfw` shows wrong letters because their order is not known.
* **What can move:** cells, colours, whole windows, and shapes by loading new ones. A smooth animation of a large picture is not what it is made for
  (inferred).

| Easy | Hard |
|---|---|
| Change a word with letters that exist: `app-strings menu-export` and `menu-import` (KTC, Cooler Master) | Large pictures, soft shadows, many colours |
| Change a colour in the palette, once found | Pixel-exact lines anywhere: a line runs through cells, and each different cell needs a shape |
| Very little memory and drawing work | Adding letters: more shapes, in the program |

These monitors also switch on **two graphics layers** like the Dell's, but nothing drew into them in any state the emulator reached. What they
are for is not known. The picture partition in these files looks like the [chip maker's samples](pictures.md#where-pictures-are), not the menu's icons.

## Which monitor uses which, and how that is known

| Monitor | Way | How it is known |
|---|---|---|
| Dell UP2718Q | Drawn | Seen on the monitor. In the emulator, two separate models give almost the same picture |
| Dell UP3218K | Drawn | Menu drawn in the emulator |
| Samsung Odyssey G5 | Drawn | Source list, button guide and "no signal" box drawn in the emulator. Not the main settings menu |
| KTC M27P20P | Cells | Input, game assist, KVM and factory menus drawn in the emulator; the same letters found in the program |
| Cooler Master GP27U | Cells | Input, gaming, KVM and factory menus drawn in the emulator |
| Dough Spectrum One | Cells | Main menu drawn in the emulator, on all 13 versions tried |
| LG 28MQ780 | Drawn, probably | Matching routine in the code. Nothing drawn |
| HP U28 | Not worked out | `mstarfw` finds text tables and letters inside the program, as with character cells, but shows them poorly. Nothing drawn. So cells are a guess |
| Dell S718QL | Not worked out | Its pictures are JPEG files (code), so perhaps a third way |
| LG 27GP950, 27GL850 | Not worked out | Not looked at |

No emulated picture was compared with a photograph of a monitor.

## Find out which way yours uses

No monitor is needed, only a firmware **file**. The [commands](../reference/mstarfw.md) only read it.

```sh
poetry run mstarfw list FILE                 # which partitions there are
poetry run mstarfw resources FILE            # languages, texts, pictures, fonts
poetry run mstarfw app-strings menu FILE     # texts inside the program
```

| You see | It suggests |
|---|---|
| `mst-strings` and `mst-bitmaps` with hundreds of entries, fonts with hundreds of characters, and `app-strings menu` says `0 language tables` | Drawn pictures (Dell, Samsung) |
| `app-strings menu` finds tables, such as `21 language tables, glyph store 1068 glyphs` on the KTC, and most fonts have no characters | Character cells |
| Neither | Something else, or a format the tool does not know. Look at it by hand |

These are hints. The proof is what the firmware draws with: run it in the emulator and compare
`emu run FILE --ticks N --gfx-render DIR` (drawn pictures) with `--cell-render DIR` (cells). Only one of them should give a picture. A menu
may need [button presses](tools.md#scripted-pictures) first.

## A small menu of your own

You do not have to replace the maker's menu. Three sizes of the job:

| | What it takes | Example here |
|---|---|---|
| **One more row** | A hook where a list is drawn and where a key is handled | [`examples/menu-row`](../examples/index.md), Dell, emulator |
| **A list of screens inside the stock menu** | A copy of the page's tables in memory (55 KB on the Dell), new windows added to the copy, five hooks | The [Custom menu](changing.md#how-the-custom-menu-hooks-in), running on a Dell |
| **A menu that owes nothing to the stock one** | Everything below | Not built |

The Custom menu **uses the stock toolkit**: Dell's code draws its rows, moves the highlight and closes it after a time. It draws its own labels
because there are no free text numbers, and all its screens share the same few rows of windows. Its code and data, features included, are about
25 KB in the plain version.

A menu without the stock toolkit would need:

1. **A place to draw.** On a drawn-picture monitor a buffer and a layer; on a cell monitor a window, some cells and free character numbers.
2. **A font.** 96 characters of 16 x 32 dots at 1 bit each are 6 KB (arithmetic).
3. **Fill and copy.** A few lines of C, or the maker's own functions, if found.
4. **Keys**, taken before the stock menu sees them, and given back afterwards.
5. **A time-out**, and a way to notice that the stock program wants the screen, for example for "no signal".
6. **A way to run code at all** on that monitor. So far that exists [only for the Dell UP2718Q](../dell-up2718q/custom-firmware.md).

For cells, item 1 is less work and item 5 more: the chip has one set of cells, and the stock menu reloads it when it opens (inferred).
