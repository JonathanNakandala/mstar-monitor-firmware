# Changing a menu

How to change the menu text, fonts and pictures of a monitor's on-screen menu in a firmware file, and see the result in the emulator.

> **As is, at your own risk.** Writing firmware can leave a monitor dead. Getting it back may need a chip programmer (SPI flash
> programmer) and opening the monitor. It has been seen to work on one Dell UP2718Q; no other monitor was tried.
> [Read this first](../safety.md).

This works on a **file**. Writing the result to a monitor is a separate, dangerous step: read
[Making flashing safe](../recovery.md). Changed files hold the maker's text and pictures: [do not share
them](../safety.md#what-not-to-share).

## What can be changed

"Partition" changes are data only. "Application" and "code" changes touch the program, where a mistake can stop the monitor
starting.

| Change | Where | How | Limits |
|---|---|---|---|
| Wording and translations | Partition | `mstarfw strings` | Characters must be in the font. Text wider than its window does not fit |
| Icons and logo | Partition | `mstarfw bitmaps` | Keep each picture's size: code may rely on it |
| Characters and [fonts](fonts.md#change-or-add-a-letter) | Partition | `mstarfw font` | Same cell size and shades |
| Colours, positions | Application | Preview only: the [menu simulator](../tools/menu-simulator.md#try-a-change) | `mstarfw` refuses to put them into the UP2718Q's file |
| Add a row | Code | `compiler/patchkit/menu/` | One row at the end of a list; tried on one Dell list, emulator only |
| A page of your own | Code | As the [Custom menu](#how-the-custom-menu-hooks-in) | Needs loaded code |

* **A row cannot be added by editing tables alone.** The tables have no spare window numbers or text slots, and the code
  refers to windows by number. A new row needs copies of the tables and small hooks in the program.
* **Space.** A partition is stored compressed in a fixed slot. A change that no longer fits needs `--allow-resize`, which
  moves the partitions after it; `mstarfw strings cost` estimates this for translations.
* **Checksums** are recalculated by the tools. **Signatures** are not: a changed image does not pass a signed updater.
* The text, font and picture tools above read the Dell formats. They do not apply to monitors with
  [character-cell menus](approaches.md#character-cells), whose text is inside the application, nor to the Samsung's fonts.

All options: [command reference](../reference/mstarfw.md).

## The start-up logo

The Dell's animated logo at power-on is 24 pictures, held as data in one partition. It can be decoded and replaced in a file, and
the replaced one shows in the emulator. The steps, and the picture formats: [Pictures and the start-up logo](pictures.md).

> [!WARNING]
> **A damaged logo can stop the stock firmware from starting.** A write that is cut off leaves such damage. **There is no
> supported way to flash a logo**: the project's tools refuse the change. Do not try.

A guard that skips a damaged logo was built but is not installed ([patch recipes](../dell-up2718q/patch-recipes.md#fixes)).

## Example: rename a menu entry

This renames **Color** to **Colour** in the Dell **UP3218K** update file M2T102, which needs no monitor to
[get](../firmwares.md#getting-a-firmware-file). Run from the repository root; `fw.bin` is your copy of the file. The
`.mstarfw/` folder is ignored by git.

Look at the text (number 6; `mstarfw strings list fw.bin` lists them all):

```sh
poetry run mstarfw strings get fw.bin 6
```

```
en         literal   'Color'
es         alias:en  'Color'
fr         literal   'Couleur'
...
```

Change it, put the new text partition into a new image, and check the image:

```sh
poetry run mstarfw strings set fw.bin 6 --set en=Colour --out .mstarfw/demo/strings
poetry run mstarfw replace fw.bin --part 0821 --content .mstarfw/demo/strings/0821.bin --out .mstarfw/demo/new.bin
poetry run mstarfw check .mstarfw/demo/new.bin
```

`strings set` reports the change, `replace` reports that no other partition moved, and `check` ends with:

```
  [OK  ] whole-file-crc32: CRC-32 of the whole file (0x5e1e5cd5, in the last four bytes) matches. ...
  [INFO] trailer-crc32: no trailer CRC-32 is stored (the field is zero; ...
result: ok
```

`replace` also says `for the emulator only, never flash`. It says so for every monitor but the Dell UP2718Q: nobody has tested a changed
file on one.

Spanish changes too, because it was "same as English". A character the font lacks is reported as a warning:
`--set 'en=Colour ☺'` gives `id 6 en: characters not in the font: ☺`.

Now look at it: [build the emulator](../setup.md#required), open the menu with two presses of OK and draw it:

```sh
printf 'plug\nwait 10000\ntap ok\ntap ok\n' > .mstarfw/demo/open.keys
emulator-rs/target/release/emu keys .mstarfw/demo/new.bin \
  --script .mstarfw/demo/open.keys --osd-render .mstarfw/demo/shot --osd-crop 2300,1400,1500,760
```

`.mstarfw/demo/shot/final.png` shows the main menu with **Colour** in the left column. The same part of the menu, before and
after (emulator):

| Before | After |
|---|---|
| ![Left column of the menu. The third entry reads Color](images/rename-before.png) | ![The same column. The third entry reads Colour](images/rename-after.png) |

## How the Custom menu hooks in

The [Custom menu](../chip/modes.md#custom-menu) on the Dell UP2718Q is a row under Others with its own lists. It is loaded
into memory after start-up ([how](../dell-up2718q/custom-firmware.md#how-it-is-built)); the menu tables in flash are not
edited.

1. It makes a copy of the main menu page's tables in memory, adds its windows there and points the page at the copy.
2. It hooks five places in the firmware: opening the menu, showing a window, moving a window, drawing a text window and
   acting on a key.
3. Through those hooks it draws its own labels, since there are no spare text slots, and handles its own rows. Everything
   else goes to Dell's code as before.

It installs its hooks only if every place still holds the stock bytes, and keeps nothing after power-off. The source is
in `firmware/menu/`.
