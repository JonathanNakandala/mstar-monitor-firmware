# The flash tool

> [!WARNING]
> **As is, at your own risk.** Writing firmware can leave a monitor dead. Getting it back may need a chip programmer (SPI flash
> programmer) and opening the monitor. It has been seen to work on one Dell UP2718Q; no other monitor was tried.
> [Read this first](../safety.md).

`fwtool` backs up, builds and writes the flash of the **Dell UP2718Q with firmware M2T102**. Every write so far was made on **one** such
monitor. Other monitors and other firmware versions are refused. **Nobody has shown that a monitor that no longer starts can be
brought back** with it.

Most commands only work on files, and it writes to a monitor only when you add `--write` (or `--execute`, for one special test).
The output on this page is from files only.

## What it can do

| Command | What it does | Touches | How sure |
|---|---|---|---|
| `identify` | Asks the monitor which one it is | The monitor: questions only | Simulated |
| `status` | Says what is installed on the monitor, or in an image (`--image`) | The monitor: reads, then it restarts | On images of every stage, and simulated |
| `backup flash` | Reads the whole chip twice into your [private folder](#the-private-folder) | The monitor: reads, then it restarts | The same reads were used on the monitor. The command itself is new: simulated |
| `backup eeprom` | Reads the settings memory, step by step. Needs [factory mode](../dell-up2718q/factory-mode.md) | The monitor: **it changes three settings** | The reads were used on the monitor. The guided command: simulated |
| `backup verify`, `backup info` | Checks or describes a backup | Files | Used on files |
| `build`, `module`, `disarm`, `copy`, `calibration`, `scratch` | Make images | Files | The images were written to the monitor, except `disarm` |
| `round-trip` | Unpacks and packs your dump and checks the result | Files | Used on files |
| `verify-signature` | Checks Dell's signature on an update file | Files | Used on files |
| `record` | Notes the result of a step in your records | Files | Used |
| `flash` | Shows what a write would do. With `--write`: does it | The monitor, only with `--write` | **Used on the monitor**, over USB |
| `resume`, `restore --session` | Finishes an interrupted write, or undoes one | The monitor, only with `--write` | `restore`: used for the test sector. After a cut write: simulated |
| `stock menu-off`, `stock whole-chip` | [Back to stock](#back-to-stock) | Files | The write itself: simulated |
| `wake` | Restarts a healthy monitor that stays dark in programming mode | The monitor: reads, then it restarts | Simulated |
| `hdmi ...` | The same chip over the HDMI cable, from a Linux computer | The monitor | Reading and writing one unused sector: used on a working monitor. Repair of a dead one: **never shown** |
| `restore flash` | Puts a whole backup back | The monitor, only with `--write` | Simulated |
| `restore eeprom` | Writes the settings memory | The monitor, only with `--write` and an override | **Never tried on a monitor** |
| `quick-disarm`, `identity-rewrite` | Two special writes | The monitor, only with `--write` or `--execute` | **Never tried on a monitor** |

*Simulated* means a made-up monitor inside the tests. Every option: [fwtool in the command reference](../reference/fwtool.md).

## The private folder

Backups, write sessions and records of a monitor go to `~/monitor-backups/LABEL/`. `LABEL` is a name you choose (`--unit`), never the
serial number. Another place: `--folder`, or the environment variable `MONITOR_BACKUPS_DIR`.

**Keep it private.** An EEPROM backup holds your monitor's factory calibration and other data of that one monitor. A flash backup holds
Dell's firmware with its closed key code, and anything else that is on your chip. The folder can be read by you only. The tool refuses
one inside a git repository, inside this project, or in a cloud folder it recognises.
Keep a second copy on another disk of yours.

If you already have a record folder from before: `fwtool backup copy-records OLD --unit LABEL` copies it and leaves the old one alone.

## Which monitor is it?

The Dell UP3218K has the same USB hub id. So the tool, and the calibration tools too:

* refuse when more than one such hub is connected;
* ask the monitor two read-only questions before anything that changes it: its firmware number, and its description of itself, which must
  say `model(UP2718Q)`.

The second answer was read in the firmware and in the emulator, **not yet from a real monitor over USB**. If the real one differs,
everything is refused; `fwtool identify` shows both answers. A monitor in programming mode cannot answer. There, `resume` and `restore`
compare the chip with the session's backup first. Two UP2718Q with the same firmware can look alike to that check: keep one label for
each, and connect one at a time.

## What you need

**For the commands on files:** a full 16 MiB read of your own UP2718Q's flash. An update file from Dell is not enough.
It has to be [unchanged M2T102](#what-the-base-is-compared-with).

**For a write**, on top of that:

* the monitor's USB cable. Its USB hub (a Microchip USB5734) passes the commands on to the flash chip. The Python package `hid` and
  the `hidapi` library do the talking ([setup](../setup.md#talking-to-a-monitor-over-usb));
* a complete `backup flash` and `backup eeprom`:

    ```sh
    poetry run python fwtool identify
    poetry run python fwtool backup flash --unit my-monitor      # about 20 minutes, the picture goes
    poetry run python fwtool backup eeprom --unit my-monitor     # about 15 minutes, read what it says first
    ```

* a proven way back: a chip programmer that has read this chip, written to it and restored it ([how](../recovery.md#prove-the-way-back));
* a battery backup (UPS) for the monitor and the computer, and a computer that will not go to sleep.

A backup ends with a restart of the monitor, also after an error or Ctrl-C. One exception: if what was read would not start it, the
tool leaves the monitor as it is and says so, because a restart would then be the worst thing to do.

## Try it on files first

Each step makes a new image from the one before. Here the first one, which [stops a bad stored setting from preventing
start-up](../dell-up2718q/custom-firmware.md#installed-on-the-test-unit):

```sh
poetry run python fwtool build --base dump.bin --patch fwtool/patches/clamp_record_select.json --out out/build
```

```text
Image built      boot_critical_sectors=3 changed_sectors=3 patch_set=clamp_record_select
Written          directory=out/build sectors=['0x33000', '0x63000', '0xc9000']
```

"Boot critical" means that the start-up check covers these sectors: if one of them is wrong, the monitor does not start. Then the
dry run:

```sh
poetry run python fwtool flash --base dump.bin --target out/build/clamp_record_select.bin
```

```text
Dry run, nothing is opened or sent boot_critical=3 protected_floor=0x30000
needs=['two-reads', 'rehearsal', 'test-sector', 'programmer-proven'] sectors=['0x33000', '0x63000', '0xc9000']
```

* `sectors` is everything that would be erased and written. Nothing else may be in the list.
* `needs` are the earlier steps that must be in your records before a write:

| Step | Means |
|---|---|
| `two-reads` | The whole chip was read twice, with the same result |
| `rehearsal` | The whole procedure was run with nothing to write |
| `test-sector` | One unused sector was written and put back |
| `programmer-proven` | A chip programmer has read, written and restored this chip |
| `hdmi-answers` | The chip answered over HDMI at power-on. Only for the no-programmer route |
| `clamp-works`, `loader-works`, `manager-works`, `menu-a-works`, ... | That stage was written and seen working on the monitor |

`fwtool record STEP --help` says what evidence each one takes. In the code and the record file they have short codes: `fwtool/steps.py` lists both.

### What the base is compared with

A patch file names the firmware it was made for (`"firmware": "dell-up2718q/M2T102"`), not somebody's dump. `build` compares your dump with
that firmware before it does anything:

| Place in flash | What is there | Check |
|---|---|---|
| `0x000000`-`0x030000` | Start-up code, descriptor, standby code | Must be Dell's |
| `0x030000`-`0x15e478` | Partition table and application: all that the start-up check covers | Must be Dell's |
| `0x17e480`-`0x2c2258` | Menu texts and pictures | Must be Dell's |
| Closed key and security code, partition `d000` | Four places inside or between those | No checksum of them is kept here. They must fit the firmware checksum that Dell stores at `0x2c2260`, and that one must be Dell's |
| `0x2d0000`-`0x400000`, `0xa10000`-`0xa50000` | Free flash for the loader's module, the second slot, the menu and the calibration | Must hold zeros |
| `0x2c2264`-`0x2d0000` | Text and signature at the end of the firmware | May differ: not read at start-up, never written |
| The rest of the chip | Free flash, with the two test sectors | May differ: kept as it is |

So a dump that already has the loader, a menu or any other change is refused: build from the backup you made **before** the first write.
The refusal names the place, not what is there:

```text
the base is not an unchanged dell-up2718q/M2T102. It differs at 0x030000-0x15e478 (partition table and application)
```

The checksums were made from Dell's own update file, and the one dump that was compared fits them. Nobody has tried a second monitor. Each patch also
checks the bytes it replaces, and a write is still tied to the one image you built from.

`status` says what an image holds:

```sh
poetry run python fwtool status --image out/build/clamp_record_select.bin
```

```text
start-up check   passes: the boot loader would start this application
application      M2T102, stock with the start-up clamp
loader           none
menu manager     none
menu copy a      empty
menu copy b      empty
calibration a    empty
calibration b    empty
menu that runs   the stock menu
fits together    yes
```

Check the image with two other programs as well:

```sh
poetry run mstarfw preflight target.bin --reference base.bin --target usb --family dell-up2718q
emulator-rs/target/release/emu boot target.bin
```

`preflight` compares the two images on its own and ends in `result: GO (offline)` or a refusal. It says so itself: a GO does **not**
authorise a write. Its report, saved as a file (`--format json`), is one of the things the tool asks for before a write.

`--simulate FILE` uses a pretend chip that holds that file, instead of the monitor.

## The order, and why

Only the first two stages can stop the monitor from starting.

```mermaid
flowchart TD
    subgraph R["Can stop the monitor from starting"]
        C["1. Start-up<br/>settings check"] --> L["2. Loader"]
    end
    L --> M["3. Manager"]
    M --> A["4. Menu copy A"]
    A --> B["5. Menu copy B"]
    B --> K["6. Calibration"]
```

| Stage | Sectors | Can it stop the monitor from starting? | Why here |
|---|---|---|---|
| Start-up settings check: patch file `clamp_record_select`, made by the recipe [`startup_check`](../dell-up2718q/patch-recipes.md#fixes) | 3, start-up checked | **Yes** | Removes a known way for a bad setting to stop the monitor, before anything is added |
| Loader | 2, start-up checked | **Yes** | The last change to code the start-up depends on. It loads all the rest, and goes back to stock when that fails |
| Manager | 1 | Not by itself: the loader skips it when damaged | Chooses between the two copies |
| Copy A | up to 16 | As above: a damaged copy is passed over | The fallback |
| Copy B | up to 16 | As above | Runs while copy A stays as the way back |
| Calibration | 64 KB | As above: damaged data is ignored | Of use only once a menu that reads it runs |

* **The dangerous writes are few, small and done once.** After the loader, no later stage touches what the monitor needs to start.
* **Each stage has to be seen working before the next.** The tool finds the stage from the bytes of the two images, not from file
  names, so it cannot be told that an image is something else.
* That a damaged part is skipped was shown in the [emulator](../how/write-faults.md), not on the monitor.

## Where it writes

**Allowed does not mean safe.** Any write can fail, and a damaged address can hit another place than the one meant.

![The 16 MiB flash chip of the Dell UP2718Q, coloured by the flash tool's rules: Dell's program, its fonts and pictures, the menu manager, the menu copies and the calibration only with a proven way back; four unused places allowed after the first steps; boot code, partition 0109, the end of the firmware and most of the unused flash refused](images/write-map-up2718q.svg)

* **Proven way back** is the step `programmer-proven`. Most writes to these places also wait for the stages before them.
* `--no-programmer` drops that proof for the thin bar: [The typed sentence](#the-typed-sentence).
* One special command, `identity-rewrite`, writes the end of the firmware again with the bytes it already holds. It was never tried on a
  monitor.
* What a bad write to each place does: [the map of the chip](../dell-up2718q/custom-firmware.md) and
  [After a bad write](../after-a-bad-write.md).

## What it checks, and refuses

| Refused | Because |
|---|---|
| Images or a chip that are not from a UP2718Q | Addresses and rules are that monitor's |
| Building on a dump that is [not unchanged M2T102](#what-the-base-is-compared-with) | The patches were made for exactly that firmware |
| A chip that does not hold exactly the `--base` image, or two reads that differ | The plan would be for another state of the chip |
| Changes in the boot code, the standby program, signatures or [protected areas](../safety.md) | One wrong byte there cannot be undone from the monitor, and nothing here needs them |
| Sectors that are not on the list for that stage | Something unexpected changed |
| Unused flash where a lost or repeated address byte could hit the boot code | [One damaged byte](../how/write-faults.md#the-dangers) would be enough |
| Start-up checked sectors without `--boot-critical` | So that you know which kind of write it is |
| An image that does not start in the built-in check of the start-up code | The monitor would not start either |
| A dump with blank gaps, as some reading programs leave | The gaps would be written back |
| Calibration made for another monitor, or both calibration copies at once | Wrong colours, or no good copy left |
| A private folder inside a git repository, or a session name already used | A private copy of the chip must not be published by accident, and a used one holds the only backup |
| Missing or damaged records | Without them nothing shows that the earlier steps worked |
| Several monitors, or one that does not say it is a UP2718Q with M2T102 | [Which monitor is it?](#which-monitor-is-it) |
| A backup, `status` or `wake` while a write may be unfinished | They end with a restart, and a half-written monitor may not start |
| A program made for the emulator (an ELF file) | It is not firmware |
| A cable that loses messages | It sends 1,000 harmless messages first |
| A menu build that nobody has reviewed | [Building the menu](../dell-up2718q/build-the-menu.md#the-review) |

A later failure in the records cancels an earlier success.

## During a write

1. The whole chip is read and saved as a backup, and the backup is read back, before the first erase.
2. The monitor's processors are stopped, so that they do not run from flash that is changing.
3. Each sector is erased, checked to be blank, written and read back, with up to three tries. A log on disk says where it is.
4. After every erase and every sector it reads the places that a damaged address could have hit, and puts them back from the backup.
5. Start-up checked sectors come last, one right after the other.
6. The whole chip is read again and compared with the image, byte for byte.

Wear is no concern at this pace: [How often can it be written?](../chip/memory-wear.md)

The monitor is not restarted. When the tool reports success, take its power away as in [Taking the power away](#taking-the-power-away).
[How long it takes](../architecture/transfers.md#measured-speeds-dell-up2718q): areas written one byte at a time need about 2.5 minutes
per sector, or 8 with the long reply wait.

## Taking the power away

Which cables come out, and for how long, depends on why:

| Situation | Do |
|---|---|
| A write finished and was verified, or the monitor stays dark in programming mode | Switch it off, unplug mains, **then every other cable** (video and USB), wait **30 seconds**, plug everything in again |
| Catching the chip over HDMI at power-on (`fwtool hdmi wait`, `recover`) | Unplug **only mains**. The HDMI cable stays in |
| A write failed or was cut off | **Do not take the power away** |

All cables have to come out because a video cable alone can keep the chip powered: programming mode once survived a pulled mains plug while
HDMI stayed in.

A monitor that is only dark because a program stopped while *reading*: `fwtool wake --unit LABEL`. It refuses if a write may be unfinished.

## The typed sentence

There is a second route, `--no-programmer`, which drops the proof with a chip programmer. **It gives up the only dependable way
back**, so a failed write can be the end of the monitor. In its place it asks for more records, among them that the chip answers over
the video cable at power-on, and a sentence typed by hand for each stage:

```text
I am writing stage 1, the record-select clamp, and I accept that my monitor may be left permanently dead
```

The sentence protects nothing. It is there so that nobody gives up the way back by accident, from a script or from habit. If you
hesitate over it, stop there and [get the way back first](../recovery.md).

## When a write stops

> [!WARNING]
> **Do not switch the monitor off, unplug it or reset it.** It still runs from memory, and that is what makes a repair possible.

| Exit code | Means |
|---|---|
| 1 | Refused. The message says what was missing. After an interrupted write, or from `resume` and `restore`: leave the monitor on |
| 2 | The write failed. Leave the monitor on |
| 3 | A stray write was found and repaired from the backup. The new image is not on the chip |

1. Keep the session folder. What the monitor can still do in this state: [After a bad write](../after-a-bad-write.md).
2. Reconnect the USB cable. Try another port or cable if needed.
3. `resume` finishes the write from where it was; `restore` puts the backup back. Both use the same session folder, and both read the
   chip again before they do anything.
4. If USB does not come back, the chip may still answer over HDMI. That was shown on a **working** monitor only
   ([what was tested](../how/write-faults.md#the-second-route)).

## Back to stock

| You want | Command | What it writes |
|---|---|---|
| Dell's menu back. **The normal way** | `fwtool stock menu-off --base NOW.bin --out OFF.bin` | One sector, outside the start-up check |
| One write undone | `fwtool restore --session NAME` | What that write changed |
| Every byte as it was | `fwtool stock whole-chip --base NOW.bin --first BACKUP` | Everything that was ever changed, start-up checked sectors too |

`stock` only makes or checks files, and prints the `fwtool flash` commands that do the write.

* **`menu-off`** fills the manager's sector (`0x374000`) with zeros, as on a stock chip. The loader then finds nothing to start. It is the
  smallest write that does this, and one cut off halfway leaves a monitor that still starts (simulated). The monitor ran in this very
  state between two stages, with the loader and no manager. The start-up clamp, the loader and the copies stay on the chip unused;
  `restore` of the same session switches the menu on again.
* **`whole-chip`** goes through sectors that the start-up check covers, so a failed write can leave the monitor dead. It was only ever run on
  a simulated chip, cut off at the first, middle and last sector, over USB and HDMI. It is accepted only for the backup that your
  records hold as the first one.

## The settings memory

`backup eeprom` needs **factory mode**, and switching that on turns off Smart HDR, Uniformity Compensation and Auto Select. The command says so
before it starts, and ends with a list of what to put back by hand. It leaves out about 17 KB of 128 KB and says which parts.

> **`restore eeprom` was never tried on a monitor.** It can lose the factory calibration, which exists nowhere else, and it might leave
> the monitor unable to start. If only settings are wrong, set them in the menu.

By default it only checks the files. A real run needs `--write`, `--i-accept-untested-eeprom-restore`, sentences typed at a terminal and a complete
backup of the same monitor, and it takes a fresh backup first. It writes Contrast unless you name other areas, reads each piece back
and stops at the first difference.

## If the monitor does not start

What still runs depends on what was damaged: [After a bad write](../after-a-bad-write.md).

* USB will probably not answer: the monitor's own firmware switches its USB hub on.
* HDMI may answer in the first moments after power-on. Nobody has shown that on a monitor with broken firmware.
* What is left is a chip programmer: open the monitor and write `backup.bin` from the session folder
  ([steps](../recovery.md#if-the-monitor-no-longer-starts)). It may not work either.

## The tool refuses my monitor

It does that on purpose, already in the dry run and before anything is opened. With an update file for the KTC M27P20P:

```text
Stopped error_type=Refused reason='monitor check: the base image is 1989724 bytes, the chip of dell-up2718q is 16777216'

Writing has only been tested on the Dell UP2718Q. These images or this chip are not known to be from one, so fwtool stops here.
You can take it further yourself. A wrong write can leave the monitor dead, so first be confident:
  1. Pass all the tests, then write your own for your monitor: its chip, its flash map, what must never be written.
  2. Start your changed image in the emulator, and try there what you changed.
  3. Have more than one way back, each tried on this monitor: for example the HDMI cable and the USB cable.
     Read the whole chip over both and compare. Both can fail after a bad write; a chip programmer may then be
     the only way back.
Then change the code to go on. WRITABLE in fwtool/identity.py and in mstarfw/image/flashplan.py lists the monitors that may be
written. Yours also needs a profile and a layout policy (mstarfw/src/mstarfw/data/profiles and data/layout_policy: its chip
and what may be written). The addresses in layout.py and the stages in ladder.py are the Dell's: check each one.
Keep the backup, the read-back and the other checks: they are what helps when something goes wrong.
```

This is not a "never". Nobody has tried your monitor, so the tool knows nothing about it, and you would be the first. What the points
mean in practice:

| Point | What makes you confident |
|---|---|
| The chip | You have read its marking or ID, and know its size, sector size and voltage. Two full reads are identical |
| The flash map | You can say what every area holds, which ones the start-up depends on, and which must never be written |
| The image | It unpacks and packs to the same bytes, your change starts in the emulator, and [your own tests](add-monitor.md) cover it |
| The way in | How commands reach the flash is known for your monitor. The Dell's route goes through its own USB hub; yours may have another hub, another address or none |
| The way back | Two routes, each tried while the monitor still works. A chip programmer is the one that does not need the monitor's help |

Then these are the places that know the Dell:

| File | Holds |
|---|---|
| `fwtool/identity.py`, `mstarfw/src/mstarfw/image/flashplan.py` | `WRITABLE`: the monitors that may be written at all. No data file can add one |
| `mstarfw/src/mstarfw/data/profiles/` | Which monitors exist, their chip, and what may be done with each (`levels_allowed`) |
| `mstarfw/src/mstarfw/data/layout_policy/` | Which areas may be written |
| `fwtool/layout.py` | Addresses, the size and ID of the chip, and `POLICY_FILE`: which layout policy is used |
| `fwtool/model.py` | How the monitor says which one it is: its firmware number and model name |
| `fwtool/usb_bridge.py`, `fwtool/isp.py` | The way in: the USB hub's ID, and the address of the chip's programming mode |
| `fwtool/dell_dump.py`, `fwtool/dellbase.py`, `fwtool/stock.py` | What a dump of this monitor looks like, and which parts of it are never shown |
| `fwtool/ladder.py` | The stages and their order, and the list of reviewed menu builds (`LINTED_BODIES`) |

The rest is general: reading, erasing and writing with a check of every step, the journal, the backup and going on after a stop. It was
only ever run with the Dell's values, and there is no option to choose another monitor.

The files in the table are a description of a monitor, not a switch. Copying the Dell's values so that the refusal goes away would point its addresses at
your chip. Begin with a harmless unused sector, as [the order above](#the-order-and-why) does, and leave the other checks as they are.

**A monitor that [checks a signature](../signatures.md) when it starts** (the [HP U28](../monitors/hp-u28.md) here; read in its code, never seen on a
real HP) gets another answer: changed firmware would probably not start,
however well it was tested, and there is no way round that. Reading, patching a copy and the emulator still work.

**A menu you built yourself** is refused on the no-programmer route until you add its digest: see
[Building the menu](../dell-up2718q/build-the-menu.md#the-review).
