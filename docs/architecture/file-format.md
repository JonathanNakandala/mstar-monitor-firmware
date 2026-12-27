# The firmware file format

How a firmware file for a monitor with an MStar [scaler](../glossary.md) is built, byte by byte where that is known. It is for
reading an unknown file with a hex viewer and for writing a tool of your own. [Inspecting an unknown firmware](../tools/inspecting.md)
does the same work with the `mstarfw` commands.

The facts come from 26 update images of 11 products: Dell UP2718Q, UP3218K, U2718Q and S718QL (a projector), KTC M27P20P,
Cooler Master GP27U, Dough Spectrum One (13 builds), LG 28MQ780 and 27GP950, Samsung Odyssey G5 and HP U28. The S718QL and
U2718Q have the older chip MST9U3 (inferred for the U2718Q). In the tables:

| Mark | Meaning |
|---|---|
| **files** | Read in the files, and the same in every one of the 26 unless a row says otherwise |
| **code** | Read in the start-up code or an update program, on the models named |
| **inferred** | Fits what is seen, not shown |
| **unknown** | Not worked out |

Numbers that start with `0x` are hexadecimal. A field is **little endian** (LE) when its lowest byte comes first and **big
endian** (BE) when its highest does; this format uses both.

> [!WARNING]
> A file that is well formed is not safe to write to a monitor. Read [Safety](../safety.md) first.

## The kinds of file

```mermaid
flowchart TD
    P["Update package<br/>.exe, .dmg, .pkg, .zip"] -- "unpack" --> W["Maker's wrapper<br/>on some models"]
    P -- "unpack" --> I["Update image"]
    W -- "unpack" --> I
    I -- "is written to the start of" --> C["Flash chip"]
    C -- "read back whole" --> D["Full chip dump"]
```

| Kind | What it is | Seen with |
|---|---|---|
| Update package | What the maker offers for download: a program or an archive that holds one or more images | Dell (`.dmg`, `.pkg`, `.exe`), Dough and LG (`.zip`) |
| Maker's wrapper | A second container inside a package. Dell's `UPG3` begins with `UPG3`, a version (u32 LE) and the length of a manifest (u32 LE); the manifest is not read. In the UP3218K file, two images of equal size follow it (inferred) | Dell UP3218K |
| Update image | The start of the flash chip, byte for byte: start-up code, programs and partitions. From under one to about eight million bytes | All |
| Full chip dump | Everything on the chip, 16 MiB on the Dell UP2718Q. On the one dump compared, it starts with exactly the bytes of the update image and then holds only `00` and `FF` | Dell UP2718Q |

`mstarfw triage` opens `.zip` files (also one behind the stub of a Windows program), macOS `.pkg` files, 7-Zip archives (with
`7zz` installed) and `UPG3`. A macOS disk image (`.dmg`) has to be mounted first.

A dump read from your own monitor holds things that belong to that unit alone. [Do not share it](../safety.md#what-not-to-share).

## The image at a glance

`D` is the place of the descriptor, `P` the start of the program area (the *prefix*), `E` the end of the compressed program
and `T` the place of the trailer checksum.

| From | What is there | Stored as | Known from |
|---|---|---|---|
| `0x000000` | Start-up stub of the [standby processor](../standby/index.md) (an 8051). Begins `C2 AF E4 F5`; in the Samsung files the first 256 bytes are zero | Plain | files |
| `0x000100` | Boot code of the main processor, in two stages. It holds a chip name such as `MST9U4` | Plain | files, code (Dell) |
| `D` - `0x20` | A 32-byte stamp that begins `MSVC`. Its place differs, see below | Plain | files |
| `D` | [Image descriptor](#image-descriptor) | 12 numbers, LE | files, code (Dell) |
| `D` + `0x80` | Program of the standby processor, in banks of 64 KiB | Plain | files (not HP, where it was not worked out) |
| `P` | Start code of the main program, `0x3800` bytes, with a few [fields](#fields-in-the-start-code) | Plain | files |
| `P` + `0x2000` | [Partition table](#partition-table), inside the start code | BE | files |
| `P` + `0x3800` | [Main program](#compressed-program), called the *application* | DEFLATE | files |
| `E` | A gap before the first partition | - | files |
| after the gap | [Partitions](#partition-numbers): fonts, pictures, texts and more, one directly after another | Mostly DEFLATE | files |
| `T` | [Trailer checksum](#checksums), 4 bytes | BE | files |
| `T` + 4 | Nothing, or [text and more](#after-the-trailer) | - | files |

The first partition starts at a multiple of 8, so the gap is 1 to 7 bytes, mostly zeros. The LG files are different: their
first partition is at `0x1B0008`, far behind the program, and the gap is about 100,000 bytes, not all zeros.

### How to find the parts in an unknown file

1. Search for the 8 bytes `54 45 4C 09 58 33 69 00`. That is the partition table. Subtract `0x2000`: that is `P`.
2. Before `P`, search for two neighbouring LE numbers: `P`, then `00 00 20 00` (the load address `0x200000`). The place, a
   multiple of 4, is `D`. The S718QL uses the load address `0x180000` instead.
3. Read the descriptor. It gives `E` and `T`.

### Differences between families

| Model | `D` | `P` | Table | Load address | Table rows | After the trailer |
|---|---|---|---|---|---|---|
| Dell UP2718Q | `0x10000` | `0x30080` | `0x32080` | `0x200000` | 11 | 608 bytes |
| Dell UP3218K | `0x10000` | `0x30080` | `0x32080` | `0x200000` | 12 | a partition and a checksum |
| KTC M27P20P, Cooler Master GP27U | `0x10000` | `0x30080` | `0x32080` | `0x200000` | 10 | nothing |
| Dough Spectrum One | `0x10000` | `0x30080` | `0x32080` | `0x200000` | 11 (10 in two builds) | nothing |
| LG 28MQ780, 27GP950 | `0x11000` | `0x31080` | `0x33080` | `0x200000` | 24, 23 | nothing |
| Samsung Odyssey G5 | `0x11000` | `0x31080` | `0x33080` | `0x200000` | 68 (1012.1), 64 (1005.3) | nothing |
| HP U28 | `0x20000` | `0x40080` | `0x42080` | `0x200000` | 7 | 1,042 bytes |
| Dell U2718Q | `0x10000` | `0x20080` | `0x22080` | `0x200000` | 2 | 12 bytes |
| Dell S718QL | `0x10000` | `0x20080` | `0x22080` | `0x180000` | 4 | nothing |

`P` is `D` + `0x20080`, and `D` + `0x10080` on the two MST9U3 products. The `MSVC` stamp ends where the descriptor starts
(`D` - `0x20`), except on LG, where it is at `0xFFE0` while `D` is `0x11000`.

### Files compared

![One bar for each of eleven firmware files, divided into start code, program, menu data, input chip firmware, signature, protected, unknown and empty parts](images/flash-map-firmwares.svg)

The bars come from the offsets and sizes that `mstarfw map` reads in each file ([your own file](../tools/inspecting.md#a-picture-of-the-file)),
one version of each product. *Unknown* means that the tool does not name the content, such as partitions `c100` and `c500` of the
S718QL and most of the HP ones. *Protected* parts are shown by place and size only. Partitions `0817` and `0827` on KTC, Cooler Master, Dough and
LG (`0827`) are menu data, although some labels in the tool still say otherwise; in a file not listed by its hash, such as the
27GP950 one here, they stay closed. The start code holds some protected places that the bars do not split out.

## Image descriptor

Twelve 32-bit numbers, all **little endian**.

| Offset | Meaning | Known from |
|---|---|---|
| `+0x00` | `P`, the place of the prefix in the file | files, code (Dell) |
| `+0x04` | Load address in memory: `0x200000`, or `0x180000` | files, code (Dell) |
| `+0x08` | Load address + (`E` - `P`) | files |
| `+0x0C` | `E`, the place where the compressed program and its end fields stop | files, code (Dell) |
| `+0x10` | Zero | files; meaning unknown |
| `+0x14` | [CRC-32](#checksums) of the bytes from `P` up to `E` | files, code (Dell) |
| `+0x18` | Place of a second descriptor, for a second copy of the program. Zero in every file | code (Dell) |
| `+0x1C` | Belongs to the second copy. Zero in every file | code (Dell) |
| `+0x20` | `T`, the place of the trailer checksum | files |
| `+0x24` | `D`, the descriptor's own place | files |
| `+0x28`, `+0x2C` | Zero | files; meaning unknown |

## Fields in the start code

The `0x3800` bytes at `P` are program code, with these fields in it:

| Offset from `P` | Size | Value | Meaning | Known from |
|---|---|---|---|---|
| `+0x1100` | 4, LE | `0x55AA5678` | A start mark | files; the Dell start-up code asks for it in a second copy |
| `+0x1147` | 3 | `BE AD DE` | The program that follows is compressed | files, code (Dell) |
| `+0x114A` | 4, LE | `E` - `P` | Length of start code plus compressed program | files |
| `+0x114E` | 4, LE | `0x3800` | Points to where a second copy would be checked for an end mark | files; use inferred |

## Partition table

A [partition](../glossary.md) is a named block of the flash. The table starts at `P` + `0x2000`.

| Offset | Size | Byte order | Content | Known from |
|---|---|---|---|---|
| `+0` | 8 | - | `54 45 4C 09 58 33 69 00` (reads as `TEL`, then `X3i`) | files |
| `+8` | 4 | - | `00 7B 00 00`. On the Dell, the start-up code reads it as a BE number, a size limit for a second copy | files; meaning code (Dell) |
| `+12` | 2 | BE | Number of entries | files |
| `+14` | 11 each | BE | The entries | files |
| after the last | 4 | - | `F0 00 CC CC` | files; meaning unknown |

One entry:

| Offset | Size | Field |
|---|---|---|
| `+0` | 2 | Number (identifier) of the partition |
| `+2` | 4 | Where it starts, from the start of the file |
| `+6` | 4 | Stored length in bytes |
| `+10` | 1 | Flags: `4` compressed, `0` stored as it is. No other value was seen for a real partition |

The partitions lie back to back, in the order of the rows. Their numbers need not rise. The space between `P` + `0x2000`
and `P` + `0x3800` allows at most 557 entries.

**Two exceptions on the Dell UP3218K.** A row numbered `7777` has `0xCCCCCCCC` as address and length and `0xCC` as flags: an
unused place. Partition `0881` has `0xCCCCCCCC` as length only. It lies behind the trailer checksum, at `0x120000`, and begins
with a 16-byte header of its own: the length of what follows (u32 BE), the flags (1 byte), 7 zero bytes, then `12 34 56 78`.
The checksum at its end covers what follows the header, not the header.

## Partition numbers

What a number holds is the same within a family and differs between families. `mstarfw triage` names what it can recognise from
the contents.

| Number | Usual content | Models |
|---|---|---|
| `0107` | Protected, not described | Dell U2718Q, S718QL |
| `0109` | Protected, not described | Dell UP2718Q and UP3218K, Dough, HP, LG, Samsung |
| `010f` | Program for a separate input chip, stored as it is ([more](../other-monitors.md#partition-010f)) | KTC, Cooler Master, Dough |
| `0110` to `0122` | [Fonts](../osd/fonts.md); some are empty on some models | Dell, KTC, Cooler Master, Dough |
| `0110` to `0203` | Fonts, four or so to a language | Samsung |
| `0131` to `0197` | Fonts | LG |
| `0810`, `0880` | Menu pictures; start-up logo | Dell UP2718Q |
| `0820` | Menu text in eight languages | Dell UP2718Q |
| `0811`, `0821`, `0881` | Pictures, text, start-up logo | Dell UP3218K |
| `0816`, `0826` | Menu pictures; menu text | Samsung |
| `0817`, `0827` | Menu pictures and texts. Opened for reading only, and only in files listed by their hash; protected in all other files; never changed | KTC, Cooler Master, Dough; `0827` also LG |
| `0819` to `081c` | [Pictures](../osd/pictures.md) | LG (`081a` to `081c` on the 27GP950 only) |
| `b001`, `b003`, `b005`, `b007` | Data that unpacks to something starting like a Windows bitmap file (`BM` and a length) | HP |
| `c002` | Unknown | HP |
| `c100`, `c500` | Pictures; `c500` starts like a JPEG file | Dell S718QL |
| `d000` | End marker: always the 8 bytes `55 AA AB CD 00 00 BB B7`. The last two are the CRC-16 of the first six. It is always the last partition | All |

## Compressed program

The only compression found is raw **[DEFLATE](../references.md)**: the method of `.zip` files, without any header around it.
Decompressors call this a window setting of -15.

| What | Layout from start to end | Recognised by | Known from |
|---|---|---|---|
| Main program, `P` + `0x3800` to `E` | DEFLATE stream; unpacked size (u32 LE); 2 bytes, unknown | The `BE AD DE` field, and it unpacks to exactly that size | files |
| Partition with flag 4 | DEFLATE stream; unpacked size (u32 LE); `BE EF`; 1 to 8 zero bytes so that the block's length is a multiple of 8; CRC-16 (BE) | The flag | files |
| Partition with flag 0 | Stored as it is. `c002`, `c100`, `c500` and `d000` end in a CRC-16; others need not | The flag | files |

The unpacked program is placed at **load address + `0x3800`**, so usually at `0x203800`. On the Dell the start-up code puts the
start code at the load address, unpacks the program behind it and jumps to load address + `0x100` (code).

The maker's compressed streams are reproduced byte for byte by the compressor of GNU gzip 1.3.3 at level 9, on the Dell, LG,
Dough and KTC files checked with `mstarfw verify`. Most other compressors give a valid stream of another length. That matters
only for a changed file that should look like the original.

## Resources inside partitions

After unpacking, three kinds of content can be recognised by their first four bytes.

| Begins with | Kind | Layout |
|---|---|---|
| `MST` and a zero byte, type 1 | Pictures | [Pictures and the start-up logo](../osd/pictures.md#the-container) |
| `MST` and a zero byte, type 2 | Menu text | Below |
| `74 4E 6F 46` (`tNoF`, the number `0x466F4E74` LE) | Font | [Fonts and characters](../osd/fonts.md) |

The type is a BE number at offset 12.

**Menu text** (Dell UP2718Q `0820`, Dell UP3218K `0821`, Samsung `0826`). Numbers are BE, the letters are UTF-16LE.

| Offset | Size | Content |
|---|---|---|
| `0x00` | 4 | `MST` and a zero byte |
| `0x04` | 4 | Header size: where the letters begin |
| `0x08` | 4 | Size of the letters |
| `0x0C` | 4 | Type, 2 |
| `0x10` | 2 | Compression inside the container, 0 |
| `0x12` | 4 | Size of the letters again |
| `0x16` | 2 | Encoding, 3 for UTF-16LE |
| `0x40` | 4 | Number of languages |
| `0x44` | 4 each | For each language, the place of its table, counted from the start of the container |
| table | 4, then 4 x (n + 1) | Number of texts n, then n + 1 places counted from the header size. Text number i runs from place i to place i + 1 |

A text that is the backspace character (code 8) followed by a number N means "the same as in language N".

## After the trailer

| Files | What follows the 4 bytes of the trailer checksum |
|---|---|
| Dell UP2718Q update | Text fields separated by zero bytes (model, version, date and time, a 4-digit hexadecimal tag), then a signature. In the one file read, the tag equals the [byte sum](#checksums) of everything up to and including the trailer checksum |
| Dell UP3218K | Zeros, then partition `0881`, then a CRC-32 of the whole file in the last 4 bytes |
| HP U28 | 1,042 bytes that belong to its signature |
| Dell U2718Q | 12 bytes of text; meaning unknown |
| All others read | Nothing: the file ends at the checksum |

Some monitors have a signature. Who checks it, and what that means for changed firmware, is under
[Signature checking](../signatures.md).

## Checksums

A checksum finds damage. It gives no protection against a deliberate change.

| Name | Calculation | Value for the text `123456789` |
|---|---|---|
| CRC-32 | Polynomial `0x04C11DB7`, start value 0, highest bit first (not reflected), no final inversion. **Not the CRC-32 of zip files** | `0x89A1897F` |
| CRC-16 | Polynomial `0x8005`, start value 0, highest bit first, no final inversion | `0xFEE8` |
| Byte sum | All bytes added up, lowest 16 bits | `0x01DD` |

| Checksum | Covers | Stored at | Who checks it |
|---|---|---|---|
| Start-up CRC-32 | `P` up to `E` | Descriptor `+0x14`, LE | The start-up code: Dell UP2718Q, KTC, Cooler Master, LG 28MQ780, Samsung and HP (code). On the Dell, if it is wrong the monitor tries again for ever and stays dark |
| Partition CRC-16 | The stored partition without its last 2 bytes | Its last 2 bytes, BE | No reader was found on the Dell (inferred); unknown elsewhere |
| Trailer CRC-32 | The start of the file up to `T` | At `T`, BE | HP: the first boot stage (code). Dell UP2718Q: not the start-up code (code), and no reader found in the main program (inferred). Unknown elsewhere. The UP3218K leaves it zero |
| Whole-file CRC-32 | Everything but the last 4 bytes | The last 4 bytes, BE | Unknown. Only the UP3218K has one as a separate field |
| Byte sum | The file | Not stored in the image | Dell's update program compares the file with what it reads back (code) |

To check them:

```sh
poetry run mstarfw check FILE       # everything: table, sizes, unpacking, all checksums
poetry run mstarfw fixcrc FILE      # stored and computed value of each checksum; writes nothing without --out
poetry run mstarfw trust-map FILE   # each checked range and who checks it
poetry run mstarfw verify FILE      # unpack, repack and rebuild: the result should be the same bytes
```

`trust-map` says when its "who checks" column comes from another model. None of these commands computes or changes a signature.

## A worked example

The file here is made up by the project's own builder, which is used by its tests. No byte of it comes from a maker. It has the
layout above with three partitions, and leaves out a few fields (`+0x1100`, `+0x114E`). Sizes and checksums can differ with
another version of the zlib library.

```sh
poetry run python -c "from mstarfw import synthetic as s; open('example.bin','wb').write(s.build_image({0x820: s.make_strings()}))"
poetry run mstarfw list example.bin
```

```text
example.bin: 344353 bytes, sha256 c473ba4c678834ff6b1976d1264c6d2b70c41f1ff243fa85bb530c8b080f4b3e
prefix 0x30080, table 0x32080, image end 0x34049, checks {'descriptor_crc32': True, 'trailer_crc32': True, 'descriptor_trailer_position': True}
application: 1987 stored, 6000 inflated
  0109  0x003404d    131080  opaque (Secure R2 CPU firmware (off limits))
  0820  0x0054055       128  deflate
  d000  0x00540d5         8  opaque (end marker, 8 raw bytes)
```

The command prints more below this. The descriptor, at `D` = `0x10000` (`xxd -s 0x10000 -l 48 -g1 example.bin`):

```text
00010000: 80 00 03 00 00 00 20 00 c9 3f 20 00 49 40 03 00
00010010: 00 00 00 00 34 f1 52 1d 00 00 00 00 00 00 00 00
00010020: dd 40 05 00 00 00 01 00 00 00 00 00 00 00 00 00
```

| Bytes | Value | Field |
|---|---|---|
| `80 00 03 00` | `0x30080` | `P` |
| `00 00 20 00` | `0x200000` | Load address |
| `c9 3f 20 00` | `0x203FC9` | Load address + `0x3FC9` |
| `49 40 03 00` | `0x34049` | `E` |
| `34 f1 52 1d` | `0x1D52F134` | CRC-32 from `0x30080` to `0x34049` |
| `dd 40 05 00` | `0x540DD` | `T` |
| `00 00 01 00` | `0x10000` | `D` |

The marker and length at `P` + `0x1147` = `0x311C7`:

```text
000311c0: 00 00 00 00 00 00 00 be ad de c9 3f 00 00 00 00
```

`be ad de`, then `c9 3f 00 00` = `0x3FC9` = `E` - `P`.

The table at `0x32080`:

```text
00032080: 54 45 4c 09 58 33 69 00 00 7b 00 00 00 03 01 09
00032090: 00 03 40 4d 00 02 00 08 00 08 20 00 05 40 55 00
000320a0: 00 00 80 04 d0 00 00 05 40 d5 00 00 00 08 00 f0
000320b0: 00 cc cc
```

| Bytes | Field |
|---|---|
| `54 45 4c 09 58 33 69 00`, `00 7b 00 00` | Mark and fixed bytes |
| `00 03` | Three entries |
| `01 09`, `00 03 40 4d`, `00 02 00 08`, `00` | Partition `0109` at `0x3404D`, `0x20008` bytes, stored as is |
| `08 20`, `00 05 40 55`, `00 00 00 80`, `04` | Partition `0820` at `0x54055`, 128 bytes, compressed |
| `d0 00`, `00 05 40 d5`, `00 00 00 08`, `00` | Partition `d000` at `0x540D5`, 8 bytes |
| `f0 00 cc cc` | End of the table |

The end of the program. `70 17 00 00` is the unpacked size, 6000. Two bytes follow (`00 00` here), then `E` = `0x34049`, four
bytes of gap, and at `0x3404D` the first partition (`a5` bytes):

```text
00034040: 8b ff 02 70 17 00 00 00 00 00 00 00 00 a5 a5 a5
```

The end of the compressed partition `0820`, then `d000` and the trailer checksum:

```text
000540c5: 77 79 6a 75 ca f3 1d f0 00 00 00 be ef 00 cc 96
000540d5: 55 aa ab cd 00 00 bb b7 9a 00 80 08
```

| Bytes | Field |
|---|---|
| `f0 00 00 00` | Unpacked size, 240 |
| `be ef`, `00` | Mark and one zero byte |
| `cc 96` | CRC-16 of the block before it |
| `55 aa ab cd 00 00 bb b7` | `d000` |
| `9a 00 80 08` | Trailer CRC-32 `0x9A008008`, BE |

```sh
poetry run mstarfw fixcrc example.bin
```

```text
example.bin: 3 checksum fields, 0 stale
  [OK  ] no-change: every checksum field is consistent; nothing to change [C]
signatures, Secure R2 and opaque partitions are never read, recomputed or changed

Fields
values as read, before any fix
field            where           offset   stored    computed  state
partition-crc16  partition 0820  0x540d3  cc96      cc96      ok
boot-crc32       descriptor      0x10014  1d52f134  1d52f134  ok
trailer-crc32    trailer         0x540dd  9a008008  9a008008  ok
```

`mstarfw check` on the same file ends with `result: warnings`: the made-up content of `0109` has no CRC-16.

## What is not known

* The 2 bytes after the program's unpacked size.
* Why the table has `00 7B 00 00` and ends in `F0 00 CC CC`, and the zero words of the descriptor.
* The use of `+0x114E`, and whether the start mark at `+0x1100` matters for the first copy.
* Who reads the partition checksums, and on most monitors the trailer checksum. The UP3218K's whole-file checksum likewise.
* Why the Samsung files start with 256 zero bytes, and what the LG files keep in their long gap.
* The layout of `b001` to `b007`, `c002`, `c100` and the 12 bytes after the U2718Q trailer.
* Whether other models use flag values or compression methods not seen here.
* The older 8051-only scalers have [another layout](../firmwares.md), not described here.

The files of other makers' chips (Realtek, Novatek and others) have nothing to do with this format.
