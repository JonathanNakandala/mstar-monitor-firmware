# Firmware tool

`mstarfw` reads, unpacks, checks and rebuilds the firmware images of monitors with MStar scaler chips. It only reads files and writes new files; it never
talks to a monitor. It lives in `mstarfw/` and can be installed on its own (`pip install ./mstarfw`).

## What it does

* **Identify** a file: chip, model, version, kind of image ([how to read the answer](inspecting.md)), and say what to do next with it.
* **List and extract** the application, partitions, menu pictures, fonts and text.
* **Verify** that it can rebuild the image byte for byte.
* **Check** an image for broken checksums and sizes.
* **Change** pictures, text or bytes and write a new image with its checksums fixed. Changes can be kept as small patch
  files that name their base image by hash, so they can be shared without firmware.
* **Compare** images, including colour and tone tables.

## How an image is taken apart and put together

Most parts are stored compressed, each with only the room it takes up now. So a small change can have three effects: the compressed part
gets another size, its checksum changes, and a signature no longer fits.

```mermaid
flowchart TD
    F["Image"] --> U["Unpack one part"]
    U --> C["Change it"]
    C --> P["Pack it again"]
    P --> Q{{"Fits its slot?"}}
    Q -- "no" --> N["Refused, unless you<br/>allow parts to move"]
    Q -- "yes" --> S["Correct the checksums"]
    S --> O["New image"]
    O -.-> G["Signature, if any:<br/>no longer valid"]
```

The tool never writes over the file you gave it, and it does not make signatures ([signature checking](../signatures.md)). The option that
allows parts to move is `--allow-resize`.

## Example

```sh
poetry run mstarfw triage firmware.bin       # what is it, and what to do next
poetry run mstarfw report firmware.bin --out out/report.html   # everything it finds, as one web page
poetry run mstarfw check firmware.bin
poetry run mstarfw extract firmware.bin --out mstarfw/out/mine
```

`identify`, `triage`, `list`, `check`, `extract`, `unpack` and `board new` end with advice for that file, with commands to copy. So does a
command that cannot read the file you gave it. `triage` and `doctor` print it as part of the report; the others print it on the error
channel, so a script that reads the output does not see it. `--quiet`, `--json` and the other formats leave it out; `triage --json` has it
as `data.guide`.

Keep extracted files to yourself ([why](../safety.md#what-not-to-share)).

## Questions for people changing firmware

These commands only read and write files. Their options are in the [command reference](../reference/mstarfw.md).

| Command | Answers |
|---|---|
| `bisect` | Which edit of a patch makes the emulated run stop? |
| `impact` | Which changed bytes did the emulator actually run? |
| `fault-sweep` | If a write of this image were cut off, would it still start? |
| `rebase` | Does my patch still fit a newer firmware? |
| `matrix` | How do several firmware images differ? |
| `regs who-touches` | Which firmwares use a given hardware register, and where? |
| `names transfer` | Which function names from one image could apply to another? (proposals only) |

Two Rust tools read other things from a firmware: `edid-modes` lists the screen modes its built-in
[EDIDs](../glossary.md) offer, and `boot-logo` decodes the Dell's [start-up logo](../osd/changing.md#the-start-up-logo). Both
are under `emulator-rs/crates/`.

## Your own table of function names

The names of functions here are this project's own. If you know other names for them, for example from a vendor's documents you have
the right to use, four commands can show yours beside this project's: `impact`, `regs who-touches`, `names transfer` and `ghidra prepare`. **No
such table is included.** Keep yours out of git.

Write a text file with tabs between the columns and exactly this first line:

```text
address	repo_name	alias	source_pointer	confidence
0x2157c0	0x002157c0	my_hpd_setup	my notes, page 3	sure
```

| Column | Holds |
|---|---|
| `repo_name` | The name this project prints for the function, spelled the same. This is what is matched |
| `alias` | Your name for it |
| `source_pointer` | Where your name comes from. Shown in the JSON output |
| `address`, `confidence` | For your own use; not checked |

```sh
poetry run mstarfw regs who-touches hdmi.hpd --family dell --alias-file my-names.tsv
```

```text
register  sequence  function    operation  alias
hdmi.hpd  SEQ-boot  0x002157c0  write      my_hpd_setup
```

If a name appears twice, the first line counts.

To avoid naming the file each time, save the table as `private/function_aliases.tsv` in the repository. Then `--alias` alone is enough.
Git ignores the `private/` folder.

## Your own list of approved settings

The tool refuses changes to settings that could damage hardware, such as the drive of the backlight. It allows one only if your own list,
`private/settings_catalogue.tsv`, has a row for it with an approval id, and the patch names that row. No list is included, so by default
all of these are refused. `mstarfw/README.md` says more. Changes to key areas are always refused; no list allows them.

## Limits

* MStar images only. Other chips are not parsed.
* Protected areas are listed by position and length, never opened, and no option opens them. `pm extract` writes the 8051 standby program
  with its key range blanked, and refuses a file where it does not know that range.
* A command that writes a **whole image** copies those areas along unread, because the monitor needs them. So a rebuilt or patched image,
  and one copied out with `triage --out`, holds whatever the original held.
* It cannot sign an image, so a changed image does not pass a [signed updater](../signatures.md).
* Rebuilding was tested on one file of each monitor here, and gave the same file each time: [the table](../support.md#the-firmware-tool-by-firmware).

## The flasher

> **As is, at your own risk.** Writing firmware can leave a monitor dead. Getting it back may need a chip programmer (SPI flash
> programmer) and opening the monitor. It has been seen to work on one Dell UP2718Q; no other monitor was tried.
> [Read this first](../safety.md).

A second tool, `fwtool`, writes an image to a Dell UP2718Q over its USB cable. It works on that model only, is
experimental and can destroy a monitor: read [Making flashing safe](../recovery.md) first. Without `--write` it is a dry
run. How to use it, what it refuses and why: [The flash tool](flash-tool.md). What it has been used for is on the
[Dell custom firmware](../dell-up2718q/custom-firmware.md) page.

All options: [command reference](../reference/index.md).
