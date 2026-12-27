# Building the menu

How the Custom menu of the Dell UP2718Q is built from source, tested in the emulator and put on the monitor.

> **As is, at your own risk.** Writing firmware can leave a monitor dead. Getting it back may need a chip programmer (SPI flash
> programmer) and opening the monitor. It has been seen to work on one Dell UP2718Q; no other monitor was tried.
> [Read this first](../safety.md).

How the [Custom menu](custom-firmware.md) gets from its source to a running monitor. Steps 1 to 4 use files only and cannot harm
anything. This describes version C4, the one that runs on the test unit.

```mermaid
flowchart TD
    B["1. Build"] --> E{{"2. Passes in<br/>the emulator?"}}
    E -- "no" --> B
    E -- "yes" --> I["3. Make the image"]
    I --> P{{"4. Preflight and<br/>dry run good?"}}
    P -- "no" --> B
    P -- "yes" --> R["Review"]
    R --> W["5. Write the<br/>spare copy"]
    W --> C{{"6. Right on<br/>the monitor?"}}
    C -- "no" --> G["7. Go back"]
```

You need the [compiler](../tools/compiler.md), the [emulator](../tools/emulator.md) and a full read of your own UP2718Q's flash
([how to make one](../firmware-files.md#making-a-full-dump-dell-up2718q-only)). Dell's update file is not enough here. The full read must be
there under this name: `firmware-library/UP2718Q-full-1.bin`. The build programs look for no other.

Run every command from the folder of the repository. Images and other results go below `out/`, which git leaves out. They hold your dump: keep them to yourself.

## 1. Build

```sh
(cd emulator-rs && cargo build --release --locked -p emu-cli --bin emu \
  --example menu_walk --example function_trace --example deflate_opt)
poetry run python -I compiler/patchkit/patch.py --setup       # once
poetry run python firmware/loader/build_loader.py --check     # the loader: only compares
poetry run python firmware/loader/build_manager.py            # the manager
poetry run python firmware/menu/build_custom.py               # copy A: the menu
poetry run python firmware/menu/build_custom.py --live        # copy B: the menu with live calibration
```

The files of the menu go to `firmware/menu`, the manager to `firmware/loader/out/manager/manager-ab.module`.

| Build | Files | Size | Shown in Others > Firmware |
|---|---|---|---|
| Plain | `menu.bin`, `menu.json` | 25,213 bytes | `M2T102 C1` |
| Live calibration | `menu_live.bin`, `menu_live.json` | 49,973 of 58,608 bytes | `M2T102 C4` |

The build ends with the *slot check* of the finished code: only allowed instructions, only allowed addresses, no writes to the backlight
drive. A build that fails it is not saved. The end of the output for the second one:

```text
custom-menu: passes the slot check
menu_live.bin, menu_live.json: 49973 of 58608 bytes
digest 3ddd7aab2a0e4a929003df7a40f72dca2c6ce49c2901573b0fd94f5e81a7112c
```

**The same source gives the same bytes.** Before you change anything, build once and compare the digest:

| Build | Digest |
|---|---|
| C1, plain | `a9a28ed6e9ee73eef3fff516b7f3f8523b343682ff99ff058e66073d1b97bc6c` |
| C4, live calibration | `3ddd7aab2a0e4a929003df7a40f72dca2c6ce49c2901573b0fd94f5e81a7112c` |

The digest covers the code and its start address, so it is not what `shasum` gives for the file. If they differ, your compiler or source is not the same as here. Find out why first. The loader
and the manager have to be "the same as `fwtool/patches/safe_loader.json`" and "the manager that fwtool knows".

If you change the menu, also raise `CUSTOM_VERSION` in `menu.h`. That number is how you tell on the monitor which build runs.

`--backlight` builds SDR dimming and finer backlight steps. They run in the emulator only: the slot check refuses that build, and so does
the flash tool.

## 2. Test in the emulator

The menu's tests start the whole firmware in the emulator, press buttons and look at what the menu does. They need your dump and take a
while, so they are skipped unless asked for. First make what they start: an application with the [fixes](stock-faults.md) in flash, and
small faulty programs to put in the menu's place.

```sh
poetry run python fwtool build --base firmware-library/UP2718Q-full-1.bin \
  --patch fwtool/patches/fixes.json --out out/menu-test     # makes fixes.bin
poetry run python firmware/loader/build_test_modules.py
```

Then:

```sh
cd emulator-rs
export MENU_IMAGES="$PWD/../out/menu-test"
cargo test --profile ci --locked -p emu-cli \
  --test custom_menu --test custom_menu_faults -- --include-ignored
MENU_BUILD=menu_live cargo test --profile ci --locked -p emu-cli \
  --test custom_menu --test custom_menu_faults --test custom_menu_live -- --include-ignored
```

There are more files named `custom_menu_*`: run those for the part you changed, and write one for what you added. `MENU_BUILD` names the
build they run on. `custom_menu_live_installed` is for an image with a [stored calibration](stored-calibration.md): it passes without
testing anything unless `CAL_BASE` and `CAL_IMAGE` name the image without and with it. The loader's
own tests are in `firmware/loader/README.md`. Then use it yourself: open every page, change inputs, go to standby and back.

The emulator shows what the code does, **not** what the picture or the light would do ([its limits](../tools/emulator-coverage.md)).

## 3. Make the image

A menu needs the start-up settings check, the loader and the manager under it, and each is a
[stage of its own](../tools/flash-tool.md#the-order-and-why) when it is written. The first two commands make the image that has all three:

```sh
poetry run python fwtool build --base firmware-library/UP2718Q-full-1.bin \
  --patch fwtool/patches/clamp_record_select.json --patch fwtool/patches/safe_loader.json --out out/build
poetry run python fwtool module --base out/build/clamp_record_select+safe-loader.bin \
  --module firmware/loader/out/manager/manager-ab.module --out out/build/manager.bin
```

`firmware-library/UP2718Q-full-1.bin` is a dump of your own monitor with unchanged M2T102, from before anything was written to it. `build` checks that and
[names the place that differs](../tools/flash-tool.md#what-the-base-is-compared-with).

Then the two copies. `--base` is what your chip holds now, `--copy` the place, `--sequence` a number higher than that of the other copy:
**the higher one runs**.

```sh
poetry run python fwtool copy --base out/build/manager.bin --copy a --sequence 1 \
  --body firmware/menu/menu.bin --info firmware/menu/menu.json --out out/build/copy-a.bin
poetry run python fwtool copy --base out/build/copy-a.bin --copy b --sequence 2 \
  --body firmware/menu/menu_live.bin --info firmware/menu/menu_live.json --out out/build/copy-b.bin
```

The end of the output for the last one, without the times and the list of sectors:

```text
custom-menu: passes the slot check
Image written; `fwtool flash` writes it body_digest=3ddd7aab2a0e4a929003df7a40f72dca2c6ce49c2901573b0fd94f5e81a7112c
```

That is the same slot check as in the build, made again on what is really in the file. It cannot be switched off.

Made with the sequence numbers of the test unit (1 and 4), the image is byte for byte the one written to that unit, except for its
stored calibration.

Always write to the **spare** copy, the one that is not running. The one that works stays as the way back.

## 4. Preflight and dry run

```sh
poetry run mstarfw preflight out/build/copy-b.bin --reference out/build/copy-a.bin --target usb --family dell-up2718q
poetry run python fwtool flash --base out/build/copy-a.bin --target out/build/copy-b.bin
poetry run python fwtool status --image out/build/copy-b.bin
emulator-rs/target/release/emu boot out/build/copy-b.bin
```

For C4, `preflight` lists 12 sectors, all in "menu manager code copy B", and ends with `result: GO (offline)`. The dry run lists the same
sectors and `boot_critical=0`: nothing that the start-up depends on is touched. `status` has to say
`menu that runs   copy b (M2T102 C4)` and `fits together    yes`. `emu boot` has to reach the line that begins with `app      entry`;
the tests of step 2 go further.

If either list has a sector outside the copy you chose, stop.

## The review

The no-programmer route of the flash tool writes only menu builds it knows. It knows them by their digest, in the list `LINTED_BODIES` in
`fwtool/ladder.py`. **Your own build is not on it**, even if you changed one character, and is refused:

```text
This menu build is not on the list of reviewed ones, so the no-programmer route does not write it.
If you built it yourself, first be confident in it:
  1. Pass all the tests, and write your own for what you changed.
  2. Start the full image in the emulator: open every menu page, change inputs, go to standby and back.
  3. Have more than one way back, each tried on this monitor: for example the HDMI cable and the USB cable.
     ...
Then add its digest to LINTED_BODIES in fwtool/ladder.py to go on. Any change to the menu gives a new digest:
```

For your own build you are the reviewer. A digest on the list stands for this:

* the automatic check passed on **these exact bytes**;
* the tests passed on them too, including the ones for your change;
* somebody read the change line by line and can say what it does when a value is wrong, when the monitor sleeps, and when it is
  switched off halfway.

The last point is the one no tool does for you. The automatic check finds forbidden instructions and addresses. It does not find a
wrong idea. Menu code runs on the main processor beside Dell's program and can write the same registers.

If you change the code after that, start again: the digest no longer fits, and that is what it is for.

## 5. Write the spare copy

This is the first step that touches the monitor. [What you need](../tools/flash-tool.md#what-you-need), what happens
[during a write](../tools/flash-tool.md#during-a-write) and [when it stops](../tools/flash-tool.md#when-a-write-stops) are on the flash
tool's page. Read them before you begin, not when you need them.

## 6. Check on the monitor

After the tool has compared the whole chip: switch off, unplug mains and then every other cable, wait 30 seconds, plug in again
([why every cable](../tools/flash-tool.md#taking-the-power-away)).

1. For about 30 seconds the monitor is stock. That is normal.
2. Then look at **Others > Firmware**. `M2T102 C4` means the new copy runs. Plain `M2T102` means no custom code runs.
3. **Custom > Status** says which copy runs.
4. Open each page, change the input, let it sleep and wake it.
5. Leave it on for more than a minute. Only after 60 seconds does the loader count the start as good.

Record the result with `fwtool record menu-b-works` (or `menu-a-works`). The next stage asks for it. `fwtool status --image FILE` says which
menu an image holds.

## 7. Go back

From the smallest step to the largest:

| You want | Do |
|---|---|
| Features off, now | Custom > Back to stock |
| One stock start | Press Exit within the first 30 seconds after power-on |
| The older copy, after the newer one fails | Nothing: a damaged copy is passed over, and one that keeps failing is set aside (emulator) |
| The older copy for good | Write it again with a higher sequence number |
| The custom menu gone, for good | `fwtool stock menu-off`: [one small write](../tools/flash-tool.md#back-to-stock) (simulated) |
| The chip as it was before the write | `fwtool restore --session NAME` with that write's session |

`restore` is a flash write like any other, with the same risks. If the monitor does not start at all:
[Making flashing safe](../recovery.md#if-the-monitor-no-longer-starts).
