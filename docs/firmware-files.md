# Where to put firmware files

Put them in **`firmware-library/`**, at the top of the repository. Any file name will do for the commands: they recognise a
firmware by its contents. The patch kit, the recipes, building the menu, the tests and `doctor` look for [a fixed name](#how-each-tool-finds-a-file).

```text
firmware-library/
  up2718q.dat          an update file you downloaded
  UP2718Q-full-1.bin   a full dump of your own Dell UP2718Q
  mstar/...            copies sorted by the library command (optional)
```

[How to get a file](firmwares.md#getting-a-firmware-file). Unpack the maker's package first: the tools want the firmware image from
inside it.

## How each tool finds a file

| Tool | Looks for |
|---|---|
| `mstarfw` commands | Only the file you name on the command line |
| `emu` commands (`boot`, `keys`, `ddc`, ...) | Only the file you name. The board is recognised from the contents |
| Live emulator window | The file you name. Its list of other firmwares shows those in `firmware-library/` and `firmware-library/mstar/` |
| `mstarfw library` | `lookup FILE`: the file you name. `scan`: everything in `firmware-library/`. Others: the files you added with `scan` or `add` |
| `mstarfw doctor` | Firmware directly in `firmware-library/`: it suggests the first command for one. For the tests, it also counts five known files: the Dell dump named below and the sorted `mstar/` folders of four monitors. Not having them is fine |
| [Patch kit](examples/first-function.md#put-a-function-into-the-firmware) and [recipes](dell-up2718q/patch-recipes.md#trying-a-recipe) (emulator only) | `firmware-library/UP2718Q-full-1.bin`, a full dump of a Dell UP2718Q, or else `firmware-library/up2718q.dat`, Dell's update file |
| [Building the menu](dell-up2718q/build-the-menu.md), the loader and the manager | `firmware-library/UP2718Q-full-1.bin` only |
| Tests | A Dell UP2718Q dump named exactly `firmware-library/UP2718Q-full-1.bin`. Tests that need a file you do not have are skipped |

### The list in the window

* Only files ending in **`.bin`** appear. Rename a `.dat` or `.upg` image; packages (`.zip`, `.exe`, `.pkg`) never appear.
* It looks directly in `firmware-library/`, in the folders in `firmware-library/extracted/`, and in
  `firmware-library/mstar/CHIP/MONITOR/`. Other folders inside it are not searched. `--library FOLDER` adds one, two levels deep.
* Start the program from inside the repository, or it finds no folder to list.
* A file that cannot run is greyed, with the reason.
* **Dell UP2718Q:** Dell's update file works here as well as a full dump.

## Update file or full dump?

This is about the Dell UP2718Q. Its update file, version M2T102, holds the same program, texts and pictures as the chip of a monitor with that
version. It needs no monitor, and it is the one to start with.

| You want to | Update file | Full dump of your monitor |
|---|---|---|
| Look into the firmware, run it in the emulator | Enough. Two things want the full dump: a [video source](tools/emulator.md) other than the ready-made ones, and the [backlight simulator](tools/backlight-simulator.md) | Works too |
| [The examples](examples/index.md), the patch kit, the recipes | Enough: the same results | Works too |
| Make an image for the flash: [the menu](dell-up2718q/build-the-menu.md), the loader, anything with `fwtool build` | **Not enough** | Needed, and it has to be from **your own** monitor |
| Have a [way back](recovery.md) | **Not enough** | Needed |

## Making a full dump (Dell UP2718Q only)

> [!WARNING]
> **As is, at your own risk.** This only reads, but it stops the monitor while it does. The same reads were used on one monitor; the command
> itself was tried on a simulated monitor only. Read [the flash tool's page](tools/flash-tool.md#what-you-need) first.

You need the monitor's USB cable, the [USB library](setup.md#talking-to-a-monitor-over-usb) and a UP2718Q with firmware M2T102. The tool
refuses others. Connect only one.

```sh
poetry run python fwtool identify                          # is it the right monitor? Asks two questions
poetry run python fwtool backup flash --unit my-monitor    # about 20 minutes
```

`my-monitor` is a name you choose, not the serial number.

* **The monitor goes into programming mode.** The picture goes, so use a second screen or wait. The whole chip is read twice, and the two
  reads must be the same. No command that erases or writes is sent.
* **Leave the power and the USB cable alone until it is done.** At the end the monitor restarts, also after an error or Ctrl-C.
* **If it stays dark**, leave the USB cable in and run `poetry run python fwtool wake --unit my-monitor`.
* **If the tool says that the flash would not start the monitor again**, it does not restart it. Leave everything connected and read
  [Making flashing safe](recovery.md).
* It refuses while an earlier write to this monitor may be unfinished, because the restart could then be the end of it.

The dump is `read-1.bin` in `~/monitor-backups/my-monitor/flash/`, in a folder named after the time. `read-2.bin` is the same again. Give it the
name that the tools look for with a link, so that there is no second copy to look after:

```sh
ln -s ~/monitor-backups/my-monitor/flash/TIME/read-1.bin firmware-library/UP2718Q-full-1.bin
```

**Keep it private.** It holds Dell's firmware with its closed key code, and everything else that is on your chip, such as calibration you stored
there. It does not hold the settings memory, which is [another backup](tools/flash-tool.md#the-settings-memory).

## The library commands

Optional. They keep a catalogue of firmware by hash, so that you can tell what a file is and whether it is known.

```sh
poetry run mstarfw library lookup firmware-library/my-file.bin     # known? exit code 1 if not
poetry run mstarfw library add firmware-library/my-file.bin --source "the maker's update package" --write
poetry run mstarfw library organise            # what would be copied where
poetry run mstarfw library organise --write    # copy it
```

* `add` records the hash, size and what it could read from the file. It does not copy the file. Without `--write` it only shows
  what it would do.
* `organise` copies files to a fixed place and checks each copy. The original stays, so you can delete it afterwards:

  ```text
  mstar/mst9u4/dell-up3218k/dell-up3218k_M2T102_update-image_5b6a81d04eb8.bin
  CHIP MAKER/CHIP/MONITOR/MONITOR_VERSION_KIND_START OF SHA-256.bin
  ```

* It sorts only monitors listed in `firmware-library/monitors_manual.json`.

## Git ignores them

Everything in `firmware-library/` is ignored except its own list: `README.md`, `FIRMWARE_SOURCES.md`, `catalog.json`, `monitors_manual.json` and
`sources.json`.

**The commands with `--write` change `catalog.json`.** It then holds the names and checksums of your files, so do not commit it.
`git checkout firmware-library/catalog.json` brings the original back. Before you publish a fork, check that nothing slipped through:

```sh
git status --ignored --short firmware-library
git ls-files firmware-library
```

The first should list your files with `!!`. The second must not list any firmware.

**Never share a dump of your own monitor.** A flash dump holds the maker's firmware, including its closed key code, and any calibration you stored there
yourself. An EEPROM backup holds your unit's own data, such as its factory calibration and serial number.
That is how the Dell UP2718Q splits them; on another monitor the flash may hold the unit's own data too.
[What not to share](safety.md#what-not-to-share).
