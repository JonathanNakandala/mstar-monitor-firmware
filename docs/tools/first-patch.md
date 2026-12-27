# A first patch

Changing one character of one menu word, from the file to a picture of the result. Nothing here reaches a monitor. The
file is the Dell UP2718Q's update image (`M2T102`, [how to get it](../firmwares.md#getting-a-firmware-file)), called
`up2718q.dat` below; [set up](../setup.md#required) the tools and build the emulator first.

The finished patch is in `examples/change-one-character/`. For larger changes to menus see [Changing a menu](../osd/changing.md); for changes to the program, the
[compiler](compiler.md).

## 1. Find the bytes

```sh
poetry run mstarfw where "Brightness/Contrast" up2718q.dat
```

```text
region     kind      offset  file  run-time  enc      function  context
part 0820  inflated  0x2c60  -     -         utf16le  -         Brightness/Contrast
```

The word is in partition `0820`, the menu text, as UTF-16 (two bytes a character). The `/` is the 11th character, so it is
at `0x2c60 + 20 = 0x2c74`, and its first byte is `2f`. A `+` is `2b`.

## 2. Write the patch

A patch is a small text file. It names the exact image it was made for by its hash and lists the old and new bytes, so it
can be shared without any firmware. Save this as `plus.toml`:

```toml
name = "my-plus-sign"
description = "Main menu item Brightness/Contrast reads Brightness+Contrast (English)"
reason = "A first, harmless change: one character of one menu string"
evidence = "[C]"

[applies-to]
family = "MST9U4"
image-sha256 = ["8c11000b63e1d23f41dd157861a0badad027c684b76c652332e1f0f918079fa2"]

[[edit]]
target = "0820"
offset = 0x2C74
old = "2f"
new = "2b"
evidence = "[C]"
note = "UTF-16LE, English string 3"
```

`evidence` says how sure you are (`[C]` confirmed by bytes or a run, `[I]` inferred, `[U]` unknown). Never guess `old`
bytes: if they do not match, the patch is refused. The template is `mstarfw/patches/template.toml.example`.

## 3. Check, then apply

```sh
poetry run mstarfw patch check plus.toml up2718q.dat
poetry run mstarfw patch apply plus.toml up2718q.dat --to new.dat --acknowledge-signature
```

`check` writes nothing. `apply` writes a new file and recalculates the checksums:

```text
field            where           file offset  old         new
partition-crc16  partition 0820  0x1a8246     0x37d8      0x62de
trailer-crc32    trailer         0x2c2260     0x4781fdc6  0x5fc14e98
result: preflight NO-GO
```

Two things look like failure and are not:

* **`preflight NO-GO` and exit code 1.** The tool also asks whether the [USB flasher](firmware-tool.md#the-flasher)
  could write the result. It could not: the checksum at the end of the image changed, and that sector the flasher
  refuses. The file itself is good.
* **`--acknowledge-signature`.** Dell signs its update. The signature stays as it was, so it no longer matches and Dell's
  updater will refuse the file. [Nothing here signs](../safety.md#signatures).

Some places cannot be patched without an approval, among them the backlight drive settings.

## 4. Look at the result

```sh
poetry run mstarfw check new.dat --against up2718q.dat
poetry run mstarfw strings get new.dat 3
poetry run mstarfw osd render new.dat --lang en --limit 6 --out-dir out/pictures
```

`strings get` now says `Brightness+Contrast` for English, and the other languages are unchanged. `out/pictures/en_sheet01.png`
shows the row drawn with the monitor's own font. The pictures hold the maker's artwork: keep them to yourself.

`check --against` reports **thousands of differing bytes** for this one-character change. The partition is compressed, so
everything after the change in it packs differently. `strings get` shows what really changed.

```sh
E=emulator-rs/target/release/emu
$E boot new.dat
$E menu new.dat --press menu,menu,button2,exit
```

The boot reaches the application entry and the key presses are handled. That shows the image starts in the emulator, not
that the menu shows the new word: the picture above comes from the text and font, not from the running firmware. To see
the firmware draw it, use [scripted pictures](../osd/tools.md#scripted-pictures); the example there uses a full dump.

## Checking a change to the program

A change to text, as here, is data. A change to the program code needs more care. The **patch gate**
(`firmware/recipes/gate.py`) runs the same button presses, messages and signals on stock and patched firmware and
reports every difference you did not declare. Stock's own results change a little with timing, so it runs stock several times
with slightly different timer speeds and does not count what varies between them. What a pass is worth is under
[Testing patches](../how/patch-testing.md). It is emulator evidence only.

A recompressed program normally changes about 300 blocks of flash. `compiler/flashfit.py` re-encodes a
patched program so that all but a few blocks stay as stock; three example patches went to 3 or 4
([why](../how/reading.md#the-compressor)).

## 5. Undo, keep, share

```sh
poetry run mstarfw patch revert plus.toml new.dat --to back.dat --acknowledge-signature
```

`back.dat` has the same hash as the file you started with. Share `plus.toml`, never `new.dat`.
[Writing a changed image to a monitor](../recovery.md) is a different and dangerous step.
