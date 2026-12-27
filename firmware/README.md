# Firmware for the Dell UP2718Q

> **As is, at your own risk.** Writing firmware can leave a monitor dead. Getting it back may need a chip programmer (SPI flash
> programmer) and opening the monitor. It has been seen to work on one Dell UP2718Q; no other monitor was tried.
> [Read this first](../docs/safety.md).

The source of the code that runs on the monitor. Nothing built is kept here: every script needs a full dump of **your own** monitor
([where to put it](../docs/firmware-files.md)) and the [compiler](../docs/tools/compiler.md).

| Folder | What it is |
|---|---|
| [`loader/`](loader/README.md) | The start-up loader and the manager: they decide whether and which added code runs. Also the check that every build must pass |
| `menu/` | The Custom menu |
| `livecal/` | Live and stored calibration, the monitor's side and the file formats |
| [`recipes/`](recipes/README.md) | One fix or change each. The menu uses many of them; each can also be built and tested alone |
| [`devload/`](devload/README.md) | Developer mode: small functions sent over the cable and interpreted. For the emulator |

## Build

```sh
(cd emulator-rs && cargo build --release --locked -p emu-cli --bin emu \
  --example menu_walk --example function_trace --example deflate_opt)
poetry run python -I compiler/patchkit/patch.py --setup       # once
poetry run python firmware/loader/build_loader.py --check     # the loader: only compares
poetry run python firmware/loader/build_manager.py            # the manager
poetry run python firmware/menu/build_custom.py --live        # the menu with live calibration
```

These work on files only. How the result gets to a monitor, and what to check before that:
[Building the menu](../docs/dell-up2718q/build-the-menu.md).

The assembler, the linker and the compiler are this project's own. Nothing needs the chip maker's tools or library: routines of Dell's
program are called by their addresses in your dump, and are not included here.

## Is it what ran on a monitor?

The loader, the manager and two builds of the menu are byte for byte what was written to one UP2718Q. The tests hold them to that:

| Part | Size | How to see it |
|---|---|---|
| Loader | 1,121 bytes in 39 pieces | `build_loader.py --check`: the same as `fwtool/patches/safe_loader.json` |
| Manager | 1,490 bytes | `build_manager.py`: "the manager that fwtool knows" |
| Menu C1, plain | 25,213 bytes | `build_custom.py` prints a digest that starts with `a9a28ed6` |
| Menu C4, live calibration | 49,973 bytes | `build_custom.py --live` prints a digest that starts with `3ddd7aab` |

The other variants of `build_custom.py` ran in the emulator only.

`menu/look_default.h` holds the correction of greys in the menu's Pleasing mode. It was fitted on one unit, so on another it is only
close.

## Tests

```sh
poetry run pytest firmware                                    # files only; skipped without the dump and the tools
```

The tests that start the whole firmware are in `emulator-rs`: [the loader's](loader/README.md#tests) and
[the menu's](../docs/dell-up2718q/build-the-menu.md#2-test-in-the-emulator).
