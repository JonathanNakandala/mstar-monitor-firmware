# Inspecting an unknown firmware

You have a firmware file for some monitor. Is it for an MStar [scaler](../glossary.md) of the kind this project reads,
which chip is it, what is inside, and what can you do with it? Everything on this page only reads files. [Set up your
computer](../setup.md) first.

The outputs below are from real files, shortened. File names were shortened too. A message that looks like a fault is
explained in [Messages and refusals](messages.md).

## The short way

```sh
poetry run mstarfw triage FILE     # what is in this file, how it is put together, what to run next
poetry run mstarfw check FILE      # is the MStar image whole and consistent
```

```mermaid
flowchart TD
    F["Your file"] --> T["triage FILE"]
    T --> Q{"Does it list an<br/>mstar-image?"}
    Q -- "yes" --> C["check"]
    C -- "result: ok or warnings" --> I["Run the next steps<br/>that triage printed"]
    C -- "FAILURES" --> D["Damaged, cut short,<br/>or a changed copy"]
    Q -- "no, a package it cannot open" --> U["Unpack it with the command<br/>that triage printed"]
    U --> T
    Q -- "no, and nothing to unpack" --> N["Not firmware, another chip,<br/>encrypted, or an<br/>unknown format"]
    I --> B{"Board known?"}
    B -- "yes" --> E["extract,<br/>run in the emulator"]
    B -- "no" --> W["board new,<br/>then emu discover"]
```

## What to do next, by kind of file

`triage` ends with **what to do next**: what the file is, and commands to copy. `identify`, `list` and `check` print the same advice, and
so does a command that fails because of the file.

| It says | It means | It suggests |
|---|---|---|
| `This is not firmware. It looks like ...` | A document, picture, text file, blank chip or empty file. Exit code 4 | Choose another file |
| `This is a package ...` | An update package or archive | The command that copies the image out, or one that unpacks the package |
| `... for a monitor the project knows` | An MStar image with an [emulator](emulator.md) profile | Running it, and that monitor's page |
| `... a monitor new to the project` | An MStar image without a profile | [A draft profile](add-monitor.md), then the emulator with that draft |
| `... as large as a whole flash chip` | The same two cases, for a file of the full size | Also: read a chip twice, and do not share a dump of your own |
| `... cut short`, `part of an MStar image` | The partition table is there, the rest is not all there | `check`, and getting the file again |
| `This file names a chip of another maker` | Realtek, Novatek and others | Nothing: these tools do not apply |
| `This is a program for an 8051 processor` | An older scaler or a helper chip | Nothing: these tools do not apply |
| `This file is not recognised` | Encrypted, another maker's, or a layout nobody here has seen | The maker's update package for your exact model |

For example, a macOS package:

```text
This is a package with 2 MStar firmware images in it.
  1. mstarfw triage up3218k.pkg --out out/images
       copies them out of the package
  2. mstarfw triage out/images/dc25f35062a591b7.bin
       copy-A (for dell-up3218k): what is in it and what to do next, the emulator included
  3. mstarfw triage out/images/5b6a81d04eb86e42.bin
       copy-B (for dell-up3218k-m2t102): what is in it and what to do next, the emulator included
```

and a Realtek image:

```text
This file names a chip of another maker: RTD2739 (Realtek). These tools read MStar firmware only, so they do not apply to it, and
neither does the emulator.
  The brand on the monitor says little: the same brand may use an MStar chip in another model.
```

The maker is found by a name in the file. A file that names no chip, or an encrypted one, is "not recognised".

## A picture of the file

```sh
poetry run mstarfw map FILE --svg out/map.svg            # several files give several bars
```

Each file becomes one bar, divided by kind of data: start code, program, menu data, input chip firmware, signature, protected,
unknown, empty. Below it every region is listed with its place, size and what the file or the tool says about it, so a file from an
unknown monitor loses nothing. What no command can name is *unknown*, never a guess. Protected parts have a place and a size only.
The usual output of `map` is printed as well; an existing SVG file is not overwritten. [Eleven products
compared](../architecture/file-format.md#files-compared).

`--format svg` draws another picture: the partitions by name, to one common scale.

## One page with everything

`report` writes what the reading commands find into one web page. It opens without a network, holds no script, follows your light or dark
setting and can be printed.

```sh
poetry run mstarfw report FILE --out out/report.html
poetry run mstarfw report FILE --out out/report-share.html --share
```

The page says what the file is and draws the flash. Then come the parts and dates, the [EDIDs](../glossary.md), the first menu texts, the
control codes, the dimming settings, the main program, what works with this monitor, and what was not read and why. Each section
ends with the commands that tell more. A section that does not apply, or fails, says so, and the others are still there. A large file can
take a minute.

**The first page is for you.** It holds the maker's texts and the path of your file. **`--share` makes a page to pass on.** It is put together
from a fixed list of harmless facts: sizes, counts, places, the chip, and names this project gave. Texts, pictures, dates, serial numbers,
file names and paths are not on that list.

The shared page gives the file's hash only for a file that is clearly a maker's update: under 8 MiB, both checksums right, and nothing
unknown behind the end. An update that has extra bytes at its end, such as that of the Dell UP3218K, gets its hash when
`firmware-library/catalog.json` lists it as a published update. In every other case the file may be a copy of a flash chip, whose hash would
identify one monitor, and the page says that no hash is given. A file of 8 MiB or more never gets one, listed or not.

An existing file is overwritten only with `--force`, and the firmware itself never.

## What makes a file an MStar image here

The tool looks for this layout, and needs all of it:

| Sign | What it is |
|---|---|
| Partition table | A table with a fixed 8-byte mark, at the start of a [sector](../glossary.md) |
| Image descriptor | A block near the start of the flash that gives the load address and the end of the checked range, with a [CRC-32](../glossary.md) |
| Application | A compressed program that unpacks to the size it says |
| Partitions | Named blocks after it, each with its own checksum |

How the layout fits together is under [The firmware file format](../architecture/file-format.md). An image of
an MStar chip laid out some other way would be reported as not MStar. The other chips' formats are not parsed at all.

## Step 1: identify and triage

`identify` answers in one object. `"kind": "mstar-image"` or `"unknown"` is the line that matters:

```json
{
  "kind": "unknown",
  "size": 4100,
  "sha256": "28d88068ba59...",
  "not_mstar_image": "partition table magic 54 45 4c 09 58 33 69 00 not found",
  "hint": "`mstarfw check FILE` says why a damaged or cut-off image fails; `mstarfw triage FILE` opens packages that hold images"
}
```

(That was a plain text file, so the exit code was 4. A file of random bytes gives the same reason with exit code 0, because it could be
an encrypted firmware.)

`triage` goes further: it opens ZIP files and macOS installer packages and reports each image it finds. For the update
package of the Dell UP3218K:

```text
container chain
member                            kind         size
up3218k.pkg                       xar          13145415
  FirmwareUpdater.pkg/Payload     gzip         13101694
    FirmwareUpdater.pkg/...       cpio         20164096
      M2T204/UP3218K_..._.upg     upg3         4672345   UPG3 manifest not read
        copy-A                    mstar-image  2334756
        copy-B                    mstar-image  2334756
```

`identify` calls the same `.pkg` **unknown**. Use `triage` when the file is a package. For an image inside a package, the
next steps start by copying it out with `triage FILE --out out/images`.

## From an unknown file to its pictures and text

For each MStar image, `triage` prints the chip, build stamps, matching [emulator](emulator.md) board profile, the nearest
known images, how the image is put together, and commands that work on this file. This run is on a Dell UP2718Q update
with one byte added, so that the project does not know it:

```text
mstar-image, 2892997 bytes, sha256 376ab61dd7b56019; SoC MST9U4 [C] (SoC string in the boot code)
  boot build date: Apr 14 2017
  boards: dell-up2718q
part         address   stored   unpacked  crc16  holds
boot         0x0       196736   -         -      boot code, loader and the 8051 standby program
application  0x33880   1223668  2518752   -      main program, with 38 menu language tables and 59 coded menu strings
0109         0x15e478  131080   -         good   protected, not opened
0112         0x1800c0  25856    250620    good   font (959 glyphs, 32x32 px)
0810         0x18e820  81688    2851591   good   menu pictures (169)
0820         0x1a2738  23312    71374     good   menu text (334 strings in 8 languages)
0880         0x1a8248  1155088  9624450   good   menu pictures (24)
...
next steps unknown.bin
  mstarfw extract unknown.bin --out out/unknown_extracted
  mstarfw bitmaps list out/unknown_extracted/parts/0810.bin
  mstarfw strings list unknown.bin
  mstarfw osd render unknown.bin --out-dir out/unknown_menu
  ...
```

Run the steps in the order printed. Here are the menu pictures:

```sh
poetry run mstarfw extract unknown.bin --out out/unknown_extracted
```

```text
out/unknown_extracted/images/0810/bmp_000_20x20_ARGB1555.png
out/unknown_extracted/images/0810/bmp_001_156x54_ARGB1555.png
...
```

And here is the text, first as a list, then drawn with the firmware's own fonts:

```sh
poetry run mstarfw strings list unknown.bin
poetry run mstarfw osd render unknown.bin --out-dir out/unknown_menu
```

```text
     1  literal   'Menu'
     2  literal   'VGA Input'
     3  literal   'Brightness/Contrast'
...
72 picture(s) in 8 language(s)
```

`[C]` means read from the bytes, `[I]` inferred, `[U]` unknown. `holds` says `unknown data` where the format shows nothing.

Not every image keeps its resources this way:

| `triage` says | Where to look |
|---|---|
| The menu text is inside the application (KTC, Cooler Master, Dough, LG) | `app-strings menu` and `app-strings list`. On the KTC, Cooler Master, Dough and LG 28MQ780, partition `0827` is a small second set: `strings list` prints it |
| Partition `0817` is a small set of menu pictures (KTC, Cooler Master, Dough) | `extract` writes its 20 pictures. They look like the chip maker's samples; the menu is drawn from [font characters](../osd/pictures.md#where-pictures-are) |
| No menu picture partition in a known format (both MST9U3 files) | Not known. No command finds pictures there yet |
| A partition holds `unknown data` | `map` and `list` give its place and size. `extract` does not write it out |

## Files the project has not listed

The project records, for known firmware files, which areas hold keys or other protected data. A file is matched by its
exact contents (its SHA-256 hash), so a new or changed file is not listed. The reading commands work on it anyway, with
these limits:

| Kept closed | Effect |
|---|---|
| Partitions with a protected or sealed id | Listed with id, place, size and checksum result. Never unpacked, searched or written out |
| The 8051 standby program area | Only build stamps, the chip name and compiler traces are reported from it |
| For `rawstrings`: the whole boot area and everything outside the partitions | Not read |

Partition `010f` on the listed KTC M27P20P, Cooler Master GP27U and Dough Spectrum One files is the program of an input
chip and is read like other partitions, apart from a few dense blocks
([why](../other-monitors.md#partition-010f)). On a file that is not listed it is labelled "probably input chip
firmware" and stays closed.

Partitions 0816 and 0826 are opened only when they turn out to hold menu pictures or menu text, as on the Samsung G5.
Changing and flashing a file that is not listed is still refused.

A new monitor could keep such data somewhere unexpected: look through output before you share it.

### What is left out, and how you see it

Copy-protection code and keys are left alone here, and some places are left out only because nobody can rule them out. The commands
that read a firmware file say what they skipped. This is `where` on a full Dell UP2718Q dump:

```text
[INFO] left-out: UP2718Q-full-1: 9 areas left out, 133,186 bytes: 9 copy protection (identified by what it does)

in           from      to        bytes   grade            what it is
application  0x2328e0  0x232a1c  316     copy protection  code that passes HDCP messages
file         0x12568   0x12709   417     copy protection  key area of the standby program
```

(Two of the nine rows.)

| Grade | Meaning |
|---|---|
| `copy protection` | Identified by what it does |
| `precaution` | It may be ordinary data: a partition known only by its number, a register in the same block as protected ones, an area nobody has worked out. **Something you are looking for can be in there** |

* `where` adds to every "no match" how many areas it did not search, and says so when the address you ask for lies in one.
* `code` counts the uses of left-out registers and the calls into left-out areas that it does not list. (Calls are counted by the current
  `mstar_native` module. With an older one the command works and tells you how to build the new one.)
* `code` does list the uses of registers that are closed only as a precaution, marked `[precaution]`: the HDMI and DisplayPort input banks nobody
  has worked out, and the standby processor's mailbox. This is about reading a file. On a monitor these registers stay refused.
* `extract` writes the main program complete and says so. The other commands see zeros in its closed areas.
* In the file for Ghidra the areas are zeros. Each has a label (`left_out_...`) and a comment such as `left out by mstarfw: copy protection`;
  `memory_map.json` lists them too. They are not the firmware's data.
* `--json` has the same rows under `left_out`.
* "Nothing left out" means that no such area is recorded for this file. Its copy-protection code, if it has any, is then not marked.

**What is open in which file:**

| Place | Open for reading | Closed |
|---|---|---|
| `0817` and `0827`, menu pictures and texts | In the listed files of the KTC M27P20P, Cooler Master GP27U and Dough Spectrum One, and `0827` in the LG 28MQ780 | In every other file: there only the number is known |
| Boot code and standby program | Dell UP2718Q, UP3218K, LG 28MQ780 and HP U28: all but the recorded key areas. On the HP one more bank, without a record, is closed | Dell S718QL, Samsung G5, LG 27GL850, Dough, and files that are not listed: closed whole for `where`, `rawstrings` and `edid` |
| The same on the KTC and GP27U | Boot code and bank 0, but for the key area | Bank 1, whole: no key area is recorded there, so nobody can say where it would be |
| `0881` of the Dell UP3218K, pictures | Yes. Its length is not in the partition table but in its own header. The size, end mark and checksum at its end agree with it | |
| `0109`, firmware of the secure processor | | Always |
| The routine of the main program that loads `0109` | | Dell UP2718Q and UP3218K, where its place is recorded |

"Listed" goes by the file's hash: change one byte and the file is not listed any more. A full dump of your own is recognised by its
partition table instead.

`toolchain`, `components` and `triage` have always read chip names and build dates from the boot code of more files. They still do, without
the areas recorded for the file. One exception: a file that looks like **another version of a listed monitor** (the same partition ids, the
table at the same place) keeps its standby program closed in `toolchain` and `components`. There is a key area in it, and its place in that version is not
recorded.

Open means **readable only**. `replace`, `patch`, `strings set`, the build and the flash tool refuse `0817`, `0827` and the start-up area as before.

### What it could not open

| Package | What happened |
|---|---|
| Windows updater (`.exe`), Dell U2718Q | Seen as `pe-exe`, nothing inside is looked at. The advice is to unpack it with 7-Zip |
| macOS disk image (`.dmg`), Dell UP2718Q | The advice is to mount it, copy the `.dat` out and eject the image. Then run `triage` on the copy |
| LG's ZIP with encrypted members | `triage` lists them as `encrypted member (not read)`. `identify` lists them under `encrypted_members` |
| `.upg` of the Dell U2722DE | Seen as `upg3`, but no MStar image is in it |

So **"unknown" means "not recognised", not "not MStar"**: perhaps a package the tool does not open, an encrypted or
damaged file, another maker's chip, or an MStar format nobody here has seen.

## Step 2: which chip and what is on the board

```sh
poetry run mstarfw components FILE
poetry run mstarfw toolchain FILE      # build dates and program strings
```

```text
scaler
component  detail                presence  evidence  source
MST9U4     boot string 'MST9U4'  identity  [C]       boot+0xff00
```

`triage` takes the chip name from the boot code. Only when the boot code names none does it fall back to a name found in
the application, and marks it `[I]`: an application can name other chips than the one it runs on.

Chips seen so far:

| Boot string | In |
|---|---|
| `MST9U4` | Dell UP2718Q and UP3218K, KTC, Cooler Master, LG 28MQ780 and 27GP950, Samsung G5, HP U28, Dough |
| `MST9U3` | Dell S718QL projector |
| `MST9U5` | LG 27GL850 |

The other two rows parse with the same tool, but nothing learned about the MST9U4's hardware should be assumed for them.

Read the rest of `components` with care:

* `presence` says how much a line means. `identity` is stated by the image; `candidate` is one of a list of parts the same
  firmware can drive, so it is **not a parts list**. The LG 28MQ780 gave 40 candidate rows.
* The [EDIDs](../glossary.md) in a firmware are often other products' samples. The KTC draft board was named
  `FREESYNC70-40` from one. On the KTC, Cooler Master and Dough files the products' own are in partition `010f`.
* A panel name that appears in several makers' firmware is a leftover default.

## Step 3: is the image whole

`check` recomputes every checksum and size.

```text
[OK  ] table-magic: partition table magic at 0x32080 (prefix 0x30080), 11 entries [C]
[OK  ] boot-crc32: boot CRC-32 over [0x30080, 0x15e474) = 0xefe7399d matches the descriptor (the stock value) [C]
[OK  ] app-inflate: application inflates (1223662 -> 2518752 bytes) and its size field matches [C]
[OK  ] part-0810: partition 0810: stream, size field, BE EF and CRC-16 all good (2851591 bytes inflated) [C]
[OK  ] trailer-crc32: trailer CRC-32 over [0, 0x2c2260) = 0x4781fdc6 matches [C]
[INFO] possible-signature: a 264-character hex string follows the trailer CRC: probably an ECDSA signature ...
result: ok
```

A copy with four bytes overwritten in the application, and one cut off after 1,000,000 bytes, were both called `unknown`
by `identify`. `check` says why:

```text
[FAIL] boot-crc32: boot CRC-32 over [0x30080, 0x15e474) is 0x3a7c3633 but the descriptor holds 0xefe7399d: ...
[FAIL] descriptor-end: descriptor image end 0x15e474 is outside the 0xf4240-byte image [C]
```

The wording about the Dell updater and the "stock" CRC value appears only for a file recognised as Dell UP2718Q
firmware, original or changed. `trust-map` labels any other image without HP's signature `family mstar-generic`, and marks
who checks what as `unknown`.

A signature, where there is one, shows as `possible-signature`. It does not stop reading or emulating. It does stop the
maker's updater from accepting a changed file, and nothing here signs or bypasses one ([signatures](../signatures.md)). A file
without a signature is **not** thereby safe to write.

## Step 4: what is inside

```sh
poetry run mstarfw list FILE        # parts, addresses, sizes
poetry run mstarfw map FILE         # a picture of the flash layout
poetry run mstarfw verify FILE      # can the tool rebuild it byte for byte?
```

```text
[BBBBAAAAAAAAAAAAAAAAAAAAAAAAAAA###RRRRRRRRRRRRRRRRRRRRRRRRRRRRR?]  B boot, A application, R resource, # opaque
|-- 0x0033880  application         1,223,668 B  inflated  2,518,752
|-- 0x015e478  partition 0109        131,080 B  opaque: Secure R2 CPU firmware (off limits)
|-- 0x018e820  partition 0810         81,688 B  inflated  2,851,591  mst-bitmaps
|-- 0x01a2738  partition 0820         23,312 B  inflated     71,374  mst-strings
```

`identical: True` from `verify` means the tool understands the container well enough to write it back. It did for the Dell,
KTC, LG, Samsung and MST9U3 files tried here.

What the parts tell you about the firmware:

| You see | It suggests | Then try |
|---|---|---|
| `mst-strings` partitions | Menu text in its own block (Dell, Samsung) | `mstarfw strings list` |
| No string partition; `strings list` exits 3 | Menu text inside the application (KTC, Cooler Master, Dough) | `mstarfw app-strings list` |
| `mst-bitmaps`, `tnof-font` | Menu pictures and fonts | `mstarfw bitmaps`, `mstarfw font` |
| `fald info` finds a config | Backlight dimming settings, with the zone grid | [Backlight](../chip/backlight.md) |

`mstarfw fald info FILE` exits 1 if there is no such structure, `tables list FILE` lists gamma, tone curve and matrix
tables, and `compare summary A B` says whether two files share an application.

For the KTC file `fald info` reports `32x18 (576 zones)`; for the Dell, `24x16 (384 zones)`; for the two MST9U3 files, no
structure. It shows what the firmware holds, not what the panel has. `tables list` and `app-strings list` exit 0 even on
random bytes, with nothing found: they are no test of what a file is.

## Exit codes

| Command | 0 | Other |
|---|---|---|
| `identify`, `triage`, `report` | Ran, **including on files that are not MStar** | 4: certainly not firmware, such as a text file or a picture. `report`: 1 when a section failed; the page is written in both cases |
| `toolchain` | Ran, including on files that are not MStar | |
| `check` | All good | 1 warnings, 2 failures, 3 unreadable input |
| `list`, `map`, `verify`, `components`, `extract` | Done | 3: not an image it can read |
| `fald info` | Found | 1 none, 3 unreadable |
| `library lookup` | This exact file is catalogued | 1 not catalogued |

In a script, test the `kind` field of `identify --json`, not its exit code.

## An EDID you can share

An [EDID](../glossary.md) saved from a monitor can hold its serial number. `--share` writes a copy without it:

```sh
poetry run mstarfw edid read monitor-edid.bin --share monitor-edid-share.bin
```

For an invented monitor:

```text
Blanked (values are not shown)
block  what            where
0      serial number   serial number field
0      week of making  date field
0      serial text     descriptor 3
2      serial number   DisplayID product identification
2      week of making  DisplayID product identification
2      container id    DisplayID container id

Still in the file
what                  value
maker / product code  ABC 0x1234
model name            EXAMPLE 27
year                  2022
resolutions           3840x2160@60, 1920x1080@60
everything else       as in the original; checksums made right again
```

* **Blanked:** serial numbers and serial texts, the container id (a number for one unit, for the computer), free texts, the maker's own
  descriptors in the first block (common in laptop panels), bytes in unused space, and the week of making. The year stays: it says
  which version of a model it is, not which unit.
* **Look at the model name yourself.** It stays as it is.
* **Refused:** a damaged file, any other part that the tool does not know, and a serial number that also occurs in a part that would
  stay. The message names the place, and no copy is written.
* The tool reads the finished copy again and compares its picture facts with the original's. It overwrites an existing file only with `--force`,
  and never the original.
* It takes the binary form, as Linux gives it, not a text dump. The file's own name is yours to check too.

It was tried on invented EDIDs and on those inside firmware files, not on a file saved from a monitor.

## What to do next

| Goal | Command or page |
|---|---|
| See what each command makes of each monitor's firmware | [What works on which monitor](../support.md) |
| Look at the parts and pictures | `mstarfw extract FILE --out FOLDER`. [Keep the output to yourself](../safety.md#what-not-to-share) |
| See whether it boots on your computer | [Emulator](emulator.md) |
| The emulator has no profile for it | [Adding a monitor](add-monitor.md) |
| Find the code that uses a text | [Finding code](finding-code.md): `mstarfw code summary FILE` |
| Look at its gamma, HDR and backlight tables | [Picture tables](picture-tables.md) |
| Change something in a copy | [A first patch](first-patch.md) |
| Has someone looked at it already? | [Firmwares](../firmwares.md), `mstarfw library lookup FILE` |

## What the tool cannot tell you

* That the file is for **your** monitor, or which version your monitor runs. Compare hashes with what the maker publishes.
* What the hardware does with it: a text, a table or a driver in a firmware does not prove that the product uses it.
* Whether the maker's updater, or the monitor, would accept a changed copy. Only the Dell UP2718Q's side of this is known.
* That writing it is safe. See [Making flashing safe](../recovery.md).
* Anything about protected partitions beyond where they are.

All options: [command reference](../reference/mstarfw.md).
