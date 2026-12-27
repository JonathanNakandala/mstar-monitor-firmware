# mstarfw

A library and a command line for MStar MST9U-class monitor firmware images. It reads files and writes new files. It never talks to
a monitor and never writes flash.

It was tested on real files of the Dell UP2718Q, LG 28MQ780, Dough Spectrum One, KTC M27P20 Pro and Cooler Master GP27U, and
reads other images of the same family as far as it recognises them. No firmware is included.

## Install

From the repository root:

```sh
poetry install
poetry run mstarfw --help
```

On its own: `pip install ./mstarfw`. Extras: `png` (pictures, fonts) and `analysis` (function matching in `mstarfw matrix`).

## Start here

```sh
mstarfw triage firmware.bin                      # any file: what it is, how it is put together, what works on it
mstarfw identify firmware.bin                    # chip, model, version, kind of image; also looks inside a ZIP
mstarfw list firmware.bin                        # descriptor, application, partitions
mstarfw check firmware.bin                       # checksums, sizes, streams, signature
mstarfw extract firmware.bin --out mstarfw/out/mine
mstarfw where "Settings" firmware.bin            # find a string, bytes (hex:de ad) or an address
```

## Commands by task

Every option is in the [command reference](../docs/reference/mstarfw.md).

| Task | Commands |
|---|---|
| Look at a file | `triage`, `identify`, `list`, `check`, `verify`, `map`, `components`, `toolchain`, `trust-map`, `classify` |
| Find things in it | `where`, `code` (needs the compiled module `mstar_native`), `rawstrings`, `resources`, `edid`, `fald info`, `regs who-touches`, `pm` |
| Text, pictures, fonts | `strings`, `app-strings`, `bitmaps`, `bitmappack`, `font`, `osd` |
| Colour and tone tables | `tables`, `picture` |
| Compare images | `compare`, `matrix`, `tables compare`, `names transfer` |
| Change an image | `replace`, `patch`, `unpack` and `pack`, `build`, `rebase`, `fixcrc` |
| Judge a change | `preflight`, `flash-plan`, `impact`, `bisect`, `fault-sweep`, `slot`, `attest` |
| DDC/CI messages | `ddc list`, `ddc lint`: a reference and a check of command lines; nothing is sent |
| Work with other tools | `ghidra prepare`, `emu` |
| Keep track of files | `library`, `board`, `doctor`, `publish-check` |

`impact`, `bisect`, `fault-sweep` and `emu` need the emulator program from `emulator-rs/`, or its path in `EMU_BIN`.

## Reports and exit codes

Every command takes `--json`, `--format text|json|md|html`, `--quiet` and `--no-color`.

| Exit code | Meaning |
|---|---|
| 0 | fine |
| 1 | something was found |
| 2 | wrong usage |
| 3 | the input cannot be read, or the operation is refused |
| 4 | the file is certainly not firmware (`identify` and `triage` only) |

`check` differs: 0 fine, 1 warnings, 2 failures, 3 unreadable. With `--json`, an error is
`{"error": {"type", "message", "exit_code"}}`.

Evidence tags in reports: `[C]` confirmed in the bytes or by a run, `[I]` inferred, `[U]` unknown.

## Changing an image

* The result is always a new file. Nothing is overwritten.
* Streams are packed again with the same method the makers used, so an unchanged part gives back the original bytes. Lengths and
  checksums are fixed.
* A full flash dump keeps its layout: a part that no longer fits its place is an error.
* An image with a signature needs `--acknowledge-signature` (or `--acknowledge-possible-signature`). A signature is never made
  or updated, so the changed image does not verify.

Small changes are best kept as a patch file: TOML with the old and new bytes, and the image it belongs to. `patches/` has
examples. They name the public Dell update image by hash; add the hash of your own dump to `image-sha256` to use them on it.

```sh
mstarfw patch check mstarfw/patches/osd-plus-sign.toml firmware.bin
mstarfw patch apply mstarfw/patches/osd-plus-sign.toml firmware.bin --to changed.bin
mstarfw preflight changed.bin --reference firmware.bin
```

## Areas it protects

* **Keys and the secure processor.** Partitions and code ranges that hold HDCP keys, the secure processor's program or the
  key range of the standby processor are listed by place and length. They are never opened, shown or written to a
  file of their own, and any change to them is refused. No option turns this off. `pm extract` blanks the key range, and refuses an image
  where that range is not known. Only a command that writes a **whole image** (`patch apply`, `pack`, `fixcrc`, `build run`, `pm repack`,
  `triage --out` and similar) copies these areas along, unread, because the monitor needs them: such a file holds whatever the original held.
  The protection goes by place. A copy of such data that a maker left somewhere else, for example in the main program, is not recognised, so
  look through what you extract before you share it.
* **Settings that could damage hardware** (backlight power, zone backlight drive, power sequence, panel timing). A change is
  refused unless the patch or build names a row of your own settings catalogue that allows it, with an approval id. No
  catalogue is included. Put yours in `private/settings_catalogue.tsv`, or name it in `MSTARFW_CATALOGUE`.
* **Unknown images**, with a layout that is not listed, can be explored but not changed: the protected areas are not known.

The lists are in `src/mstarfw/data/protected_domains/`.

## Files of your own

| File | For |
|---|---|
| `firmware-library/` | your firmware files. Tests look for a Dell dump at `firmware-library/UP2718Q-full-1.bin` |
| `private/settings_catalogue.tsv` | approvals, see above |
| `private/function_aliases.tsv`, or `--alias-file` | your other names for functions, shown by `--alias` |
| `--index FILE` | a list of functions of an image (TSV: `address`, `size`, `name`), used by `where`, `matrix`, `names`, `impact` |

## As a library

```python
from mstarfw.image import edit
from mstarfw.image.model import FirmwareImage
from mstarfw.image.writer import write_new

img = FirmwareImage.read("fw.bin")
assert img.to_bytes() == open("fw.bin", "rb").read()       # an untouched image writes back the same bytes
strings = img.part(0x820).content                          # unpacked; None for a protected partition
res = edit.patch_partition(img, 0x820, 0x40, b"\x01\x02", expected_old=b"\x00\x00")
write_new(res.image, "patched.bin")                        # a new file with lengths and checksums fixed
```

An edit returns a new image and never changes the one it was given. It fails if the old bytes differ.

```text
src/mstarfw/
  core/      errors, bounds-checked reading, checksums, the low-level image parser
  codecs/    deflate, gzip133 (the makers' compressor), bitmap, string and font containers
  formats/   fonts, strings, pictures, picture tables, EDID, menu text
  image/     the image model, editing, identifying, checking, comparing, planning
  matrix/    the report over many images
  picture/   colour curves and their export formats
  unpack/    update packages
  report/    the report model and its text, JSON, Markdown and HTML output
  build/     building an image from a manifest, and an independent verifier
  commands/  one module per command; registry.py lists them
```

To add a command, write `commands/NAME.py` with a `register(app)` function (`commands/edid.py` is a small one), list it in
`commands/registry.py`, and add a sample call to `tests/jsoncases.py`.

## Rust core

The optional module `mstar_native` ([mstar-py](../mstar-py/README.md)) speeds up the slow parts. Without it, plain Python code
does the same work and gives the same results.

| Variable | Part |
|---|---|
| `MSTAR_IMAGE_CORE` | checksums and the image layout |
| `MSTAR_GZIP_CORE` | the makers' compressor |
| `MSTAR_ISA_CORE`, `MSTAR_MATCH_CORE` | instruction decoding, function matching |
| `MSTAR_PM_CORE`, `MSTAR_BULK_CORE` | 8051 scans, bitmaps and fonts |

Values: `auto` (default: Rust if installed), `rust`, `python`. The verifier `mstarfw.build.verify` never uses the Rust code.

## Tests

```sh
poetry run pytest mstarfw/tests                    # made-up images; tests on real images are skipped without them
MSTARFW_SLOW=1 poetry run pytest mstarfw/tests     # adds the slow ones
poetry run pytest mstarfw/tests --update-golden    # rewrite tests/golden/ after an intended change of output
```

## More

* [The firmware file format](../docs/architecture/file-format.md), and [notes on the codecs](docs/formats.md)
* [Firmware families compared](docs/firmware_families.md)
* [Picture tables](docs/picture_tables.md)
