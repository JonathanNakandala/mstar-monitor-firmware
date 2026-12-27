# Fonts and characters

Which letters the menus of these monitors can show, how the letters are stored, how text becomes dots on the screen, and how to
look at, change or add a letter in a **file**.

> **No changed font was ever tried on a monitor.** The files were built and checked on a computer. [Read this first](../safety.md) before you
> think of writing one.

A font in the firmware is the maker's work: [do not share it](../safety.md#what-not-to-share), nor a full sheet drawn from it. The
letter pictured here is from the free font Roboto, turned into the monitor's format.

Three words: a **glyph** is the drawing of one character. A **cell** is the fixed box each glyph is drawn in. **Bits per pixel**
says how many shades a dot can have: 1 bit is on or off, 2 bits give four shades, 4 bits sixteen.

## Fonts by monitor

Counted in the firmware files with `mstarfw`. That a font is in the file does not prove that the menu uses it.

| Monitor | Fonts in the file | Cell | Bits | Glyphs | Used by the menu? |
|---|---|---|---|---|---|
| Dell UP2718Q | 6: two empty, two the same | 32 x 32 | 2 | 331, 959, 667 | Yes (seen) |
| Dell UP3218K, M2T102 | 6, the same kind | 32 x 32 | 2 | 331, 955, 667 | Yes (emulator) |
| Dell UP3218K, M2T204 | 6, the same kind | 32 x 32 | 2 | 331, 1,070, 826 | Yes (emulator) |
| Samsung Odyssey G5, 1005.3 | 60: four for each of 15 languages | 16 x 16, 24 x 24 (two), 32 x 32 | 2 | 211 to 576 | Yes (emulator) |
| Samsung Odyssey G5, 1012.1 | 64: four for each of 16 languages | The same | 2 | 226 to 581 | Yes (emulator) |
| LG 28MQ780 | 20 | 24 x 22 to 54 x 42 | 1, 2, 4 | 301 to 685 | Not known: nothing was drawn |
| LG 27GP950 | 16 | 24 x 18 to 40 x 26 | 4 | 301 to 610 | Not looked at |
| KTC M27P20P | One table inside the program | 12 x 18 | 1 | 1,068 | Yes (emulator) |
| Cooler Master GP27U | One table inside the program | 12 x 18 | 1 | 1,232 | Yes (emulator) |
| HP U28 | One table inside the program | 12 x 18 | 1 | 1,225 | Not known |
| Dough Spectrum One | Not found by the tool | - | - | - | Its menu [uses cells](approaches.md#character-cells) (emulator) |
| Dell S718QL, LG 27GL850 | Not looked at | | | | |

**KTC, Cooler Master and Dough also carry six font partitions**, the same in all three: four are empty, two have 228 and 303
glyphs of 18 x 18 dots at 1 bit. They look like the chip maker's samples. The menus take their letters from elsewhere, and nobody
saw these being read.

### Which characters

| Font | Latin | Greek | Cyrillic | Kana | Chinese characters | Korean |
|---|---|---|---|---|---|---|
| Dell `0111` and `0121` (identical) | Basic and accented | 1 | - | - | - | - |
| Dell UP2718Q `0112` | Basic, accented, phonetic signs | 76 | 63 | 170 | 151, for Japanese | - |
| Dell UP2718Q `0122` | Basic and accented | 1 | 63 | - | 265, simplified | - |
| Samsung, 13 of the 16 sets (identical) | Basic, about 50 accented | - | 68 | - | 5 | 3 |
| Samsung Japanese set, four sizes | Basic | - | 0 to 17 | 112 to 121 | 181 to 257 | 0 to 3 |
| Samsung Korean set | Basic | - | 6 to 17 | - | 0 to 5 | 256 to 351 |
| Samsung Chinese set | Basic | - | 0 to 17 | - | 341 to 449 | 0 to 3 |
| LG 28MQ780 `0171` to `0177` | Basic and accented | 59 | 65 | - | 9 | 3 |
| LG 28MQ780 `0161` to `0164` (identical) | Basic and accented | 58 | 62 | - | - | - |
| LG 28MQ780 `0131` to `0134` | Basic | 6 | 12 | 123 | 274 | 3 |
| LG 28MQ780 `0181` to `0187` | Basic | 6 | 12 | - | 9 | 380 |
| LG 28MQ780 `0141` to `0144` | Basic | 6 | 12 | - | 518, simplified | 3 |
| LG 28MQ780 `0151` to `0154` | Basic | 6 | 12 | - | 529, traditional | 3 |

Samsung's numbers are those of version 1012.1. All fonts have punctuation; larger sets also have arrows and other signs. The few
Chinese and Korean characters in Latin fonts write the names of those languages in the language list. In Samsung's
older version they were missing in two of the four sizes.

A font holds a few hundred characters, not a whole alphabet of thousands. It has what the maker's texts needed, and little else.

### Which language uses which

**Dell.** The program has two sets of three fonts and picks a set when the language changes (code):

| Set | Languages | Font number 3 | Number 4 | Number 5 |
|---|---|---|---|---|
| 0 | English, Spanish, French, German, Portuguese, Russian, **Japanese** | `0110`, empty | `0111` | `0112` |
| 1 | Chinese | `0120`, empty | `0121` | `0122` |

Each text in the menu tables names a font number. 388 of 393 use number 5. So `0112` and `0122` do nearly all the work.

**Samsung.** One set of four sizes per language, chosen by the language's number. The sets for German, English, Spanish, French,
Italian, Hungarian, Polish, Portuguese, Russian, Swedish, Turkish, Ukrainian and Kyrgyz are the same files, stored 13 times.
Japanese, Korean and Chinese have their own; the smallest Chinese one is 24 x 24, not 16 x 16.

**LG.** Read off the characters only: `013x` Japanese, `014x` simplified and `015x` traditional Chinese, `016x` and `017x`
European, `018x` Korean. Which one the menu picks is not known.

### Characters the maker forgot

| Monitor | Language | Missing |
|---|---|---|
| Dell UP2718Q | Chinese | 会, in one message about uniformity compensation |
| Dell UP3218K, M2T102 | Chinese | The same |
| | English | “ and ” |
| | Japanese | 光 and 化 |

`mstarfw` also reports gaps for the Samsung, many characters each in Japanese, Korean and
Chinese. It compares each text with one size only, so
most of them are probably not real.

## How text becomes dots

This is the way of the monitors that [draw their menus](approaches.md#drawn-pictures), read in the Dell's program and run in the
emulator.

```mermaid
flowchart TD
    N["Text number,<br/>from the menu table"] --> S[("Text partition")]
    L["Language setting"] --> S
    S -->|"character codes"| M["Code map:<br/>code to glyph number"]
    L --> SET["Font set"] --> F["One font"]
    T["Font number and colour,<br/>from the menu table"] --> F
    F --> M
    M -->|"not in the map"| SKIP["Skipped"]
    M --> W["Add up the widths:<br/>centre, or cut with ..."]
    W --> E["2D engine: each dot mixes the<br/>text colour over the background"]
    E --> B["Menu buffer"]
```

* **Text.** Texts are numbered and stored once per language in UTF-16, the common two-byte code. A text can instead say "same as
  that language": then it holds only the code 8 and the number of the other language. On the Dell, 127 to 162 of the 334 texts in
  each language other than English do that. Changing them: [Changing a menu](changing.md#example-rename-a-menu-entry).
* **Colour** is not in the font. The menu table names it; the font only says how strongly each dot takes it.
* **Soft edges.** With 2 bits a dot gets none, one third, two thirds or all of the text colour, over whatever is behind it
  (emulator).
* **Width.** Letters are not evenly spaced. The font holds a width for each glyph; the next letter starts after that width plus a
  gap of one dot (emulator). The program also has a list of 42 letter pairs, such as AV and LT, that it moves closer by one or two
  dots (code).
* **Size.** The Dell draws glyphs one to one. The table has a mark for scaling, and none of its texts uses it (code).
* **A missing character is skipped**: no box, no question mark, no gap (code; not seen on a screen). Text that is too wide ends in
  three dots (code).

## The format, field by field

A [font partition](../architecture/file-format.md#partition-numbers) is compressed as a whole with DEFLATE. Unpacked, it has four parts. All numbers are **little endian**; the rows
of a glyph are read from left to right.

| Part | Place | Size |
|---|---|---|
| Header | 0 | 128 bytes, the last 76 of them zero |
| Boxes | 128 | 4 bytes for each glyph |
| Code map | After the boxes | 6 bytes for each block |
| Glyphs | After the code map | Rows of dots |

### Header

13 numbers of 4 bytes:

| Offset | Meaning | Dell `0112` |
|---|---|---|
| 0x00 | Mark: the letters `tNoF` | |
| 0x04 | Bits per pixel: 1, 2 or 4 | 2 |
| 0x08 | Number of glyphs | 959 |
| 0x0C | Cell width | 32 |
| 0x10 | Cell height | 32 |
| 0x14 | Row unit in bytes; 1 in every font seen | 1 |
| 0x18 | 0: whole cells are stored. 1: only the rows inside each glyph's box | 0 |
| 0x1C | Where the boxes start | 128 |
| 0x20 | Where the code map starts | 3,964 |
| 0x24 | Number of blocks in the code map | 192 |
| 0x28 | Bytes for a whole cell | 256 |
| 0x2C | Where the glyphs start | 5,116 |
| 0x30 | Size of all glyphs | 245,504 |

**Is the 1 at 0x18 compression?** It is easily taken for that, in LG's fonts above all. It is not. In all 166 fonts with that mark
in the LG, KTC, Cooler Master, Dough and Samsung files, the glyph data has exactly the size of the rows inside the boxes. The dots
are stored as they are.

### Boxes

Four bytes for each glyph: left edge, **width**, top edge, height. In the Dell's fonts this is, for nearly every glyph, the
smallest box around the ink. The width is what moves the next letter along. LG's and Samsung's boxes include some white space
beside and above the letter.

### Code map

Each block has three 2-byte numbers: first code, last code, glyph number of the first. Codes in between count on. The codes are
Unicode: every character of the Dell's own texts, apart from the ones listed above, is found that way.

```text
codes 0x0020..0x007E -> glyph 0..94
codes 0x00A0..0x017F -> glyph 95..318
```

So `A` (0x41) is glyph 33.

### Glyphs

A row takes width / 8 bytes, rounded up, times the bits per pixel. For 32 dots at 2 bits that is 8 bytes, and 256 for the cell.
The **leftmost dot is in the highest bits** of the first byte.

From the stored dots to a line of text, with the letter g:

![The letter g of the font Roboto in four steps: its dots as two bits each with the bytes of every row, the four shades from background to text colour, the letter in its 32 x 32 cell with an orange box, and the letter in its place in the word Brightness](images/font-letter.svg)

First row: `00 00 01 10 11 11 01 10 11 00 00 00` is `0000 0110 1111 0110 1100 0000`, the bytes `06 F6 C0`. The other five bytes of
the row are zero.

## The other way: character cells

The KTC, the Cooler Master and probably the HP use a simpler table [inside the program](approaches.md#character-cells), with cells
of 12 x 18 dots at 1 bit. It has no code map: the **menu texts are glyph numbers**, not character codes.

| In a text | Meaning |
|---|---|
| A byte 1 to 254 | A glyph on the current page |
| `FF` and a number | Change the page. Glyph number = page x 256 + byte |
| `00` | End of the text |

| In the table | Meaning |
|---|---|
| A list of 2-byte offsets | Where each glyph starts |
| First 2 bytes of a glyph | Empty columns left (4 bits) and right (4 bits). The width of the letter is 12 less both |
| Then 2 bytes at a time | How often a row repeats (4 bits), and its 12 dots. `3000` is three empty rows; `10F0` is one row `....####....` |

On the KTC, glyph 1 is the space, 2 to 11 are the digits, 12 to 37 `A` to `Z`, 38 to 63 `a` to `z`. After that the order follows
the languages as they were added, not Unicode.

**What `font cjk-map` does.** To make those texts readable, the glyphs were compared with fonts of known characters, and with
Dell's Chinese and Japanese texts. The result comes with the tool:

| Monitor | Glyphs the texts use | Character known | Of these, confirmed two ways |
|---|---|---|---|
| KTC M27P20P | 700 | 482 (69 %) | 209 |
| Cooler Master GP27U | 809 | 552 (68 %) | 233 |
| HP U28 | 977 | 154 (16 %), and the words come out wrong | 7 |

A glyph without a known character is shown as `{glyph:0x13f}` and stays unchanged when you import a text. **HP and Dough:** the
letters seem to be in another order, which nobody has worked out.

Look at a glyph with `mstarfw app-strings menu-glyphs FILE --index 12`; change words with [`menu-export` and
`menu-import`](../reference/mstarfw.md#app-strings). There is no command to add a glyph to this table.

## Look at a font

The commands read a **file**. `fw.bin` is your copy of the firmware; the output shown is from the Dell UP3218K's M2T102 file,
shortened. Work under `.mstarfw/`, which git ignores.

```sh
poetry run mstarfw font map fw.bin                                    # which font draws which language, and what is missing
poetry run mstarfw extract fw.bin --out .mstarfw/parts --no-pictures  # unpack every partition
poetry run mstarfw font info .mstarfw/parts/parts/0112.bin            # size, shades, code map
poetry run mstarfw font sheet .mstarfw/parts/parts/0112.bin --out .mstarfw/sheet.png
```

```text
language  font  set  chars %  strings %  missing  also covers  evidence
en        0112  0    97.8     99.7       “”       0122 100.0%  [I]
ru        0112  0    100.0    100.0               0122 100.0%  [C]
zh        0122  1    99.7     99.5       会                     [C]
```

```text
32x32 px, 2 bpp, 955 glyphs, 256 bytes stored per glyph
```

**Will my translation work?** Ask before you write it:

```sh
poetry run mstarfw font coverage .mstarfw/parts/parts/0112.bin --text 'Größe ☺ 会'
```

```text
  8 distinct characters, 2 missing
    CJK ideographs: '会'(0x4F1A)
    Punctuation and symbols: '☺'(0x263A)
```

`--text-file` takes a whole file. `mstarfw strings coverage fw.bin` checks the texts already in the firmware.

## Change or add a letter

**Change one.** Save it as a picture, edit it, put it back. The picture must keep the size of the cell. White is the full text
colour, black is nothing, two greys lie between.

```sh
poetry run mstarfw font glyph .mstarfw/parts/parts/0112.bin --code 0x41 --scale 1 --out .mstarfw/a.png
poetry run mstarfw font set-glyph .mstarfw/parts/parts/0112.bin --code 0x41 --png .mstarfw/a.png --out .mstarfw/0112-new.bin
```

**Add one.** Here a made-up letter under the free code 0xE000:

```sh
poetry run mstarfw font add .mstarfw/parts/parts/0112.bin --png .mstarfw/letter.png --code 0xE000 --out .mstarfw/added.bin
```

```text
wrote .mstarfw/added.bin (249828 bytes, 956 glyphs, re-parsed OK); put it into an image with: ...
```

**Its box.** The tool works the box out from the drawing. On the Dell that is the ink itself, and its width decides where the next
letter starts. LG's and Samsung's boxes include some white space, which the tool can only estimate, so look at the spacing there. To set
a box yourself, export the font, change the four numbers, and import it:

```sh
poetry run mstarfw font export .mstarfw/added.bin --out .mstarfw/folder
# in .mstarfw/folder/manifest.json find "codes": [57344] and set "bbox" to left, width, top, height
poetry run mstarfw font import .mstarfw/folder --template .mstarfw/added.bin --out .mstarfw/letter.bin
```

**Many at once.** `font render` draws characters from a TrueType font file: `--ttf FILE --size 20 --text 'Ag'`. Use a font whose
licence allows it. A character that file lacks comes out as an empty box, so look at the result.

**Put it into an image file:**

```sh
poetry run mstarfw replace fw.bin --part 0112 --content .mstarfw/letter.bin --out .mstarfw/new.bin
```

```text
error: new stream needs 25801 bytes (stream + u32 size + BE EF + CRC-16), the slot is 25744; use --allow-resize
```

**One more letter is already too much.** The Dell's fonts fill their places, on the UP2718Q too. `--allow-resize` is refused for
this file as well, because nothing in it may move: the length of another partition (`0881`) is not in the partition table. What
worked was making room: `0112` has 89 phonetic signs that no menu text uses.

```sh
poetry run mstarfw font remove .mstarfw/letter.bin --codes 0x0250-0x02A8 --out .mstarfw/smaller.bin
poetry run mstarfw replace fw.bin --part 0112 --content .mstarfw/smaller.bin --out .mstarfw/new.bin
poetry run mstarfw check .mstarfw/new.bin
```

`check` ends with `result: ok`, and `font map` finds every language as complete as before. The new file was not run in the
emulator.

### Other font programs

| Command | What you get | What is lost |
|---|---|---|
| `font to-bdf`, `font from-bdf` | BDF, a text format that font editors read. There and back gives the same bytes | The boxes: letters look evenly spaced in the editor, and the tool works out the box of a new one |
| `font to-psf`, `font from-psf` | PSF2, the font of the Linux text console | Shades: only on or off |

All options: [command reference](../reference/mstarfw.md#font).

## Limits

* **Room.** The compressed font must fit its old place, see above.
* **Cell size.** The format allows other sizes, but the Dell draws one to one, and rows and boxes in its menu are made for 32
  dots. Larger letters would be cut or overlap (code; not tried). How much memory the program sets aside for fonts is not known.
* **Two copies.** Dell's `0111` and `0121` are the same font. Change both.
* **Signature.** The UP2718Q's image is signed. `replace` wants `--acknowledge-possible-signature`, and Dell's updater will refuse
  the new file.
* **Samsung.** `mstarfw` reads 31 of the 64 fonts, those with 16 and 32 dots. It refuses the ones with 24 dots. The emulator reads
  all.
* **The two sample fonts of the KTC, Cooler Master and Dough.** Do not edit them with `mstarfw`: it assumes 18 rows for every
  glyph, three have 17, and everything after the first of those comes out a row or more too high or low.

## Not known

* How a changed font looks on a monitor, and what the program does with a damaged one.
* The order of the letters in the HP's and the Dough's menus.
* Which fonts LG's menus use, and whether anything reads the six font partitions of the KTC, Cooler Master and Dough.
* About a third of the Chinese, Japanese and Korean glyphs of the KTC and Cooler Master.
