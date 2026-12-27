# HP U28 4K HDR

The HP U28 4K HDR is a 28-inch monitor with an MStar MST9U4 scaler chip. Its firmware can be read, but **its start-up code checks a
signature** (code), so changed firmware would probably not start, and custom firmware may not be possible. Do not write a changed file to it. It is of interest for reading only. [What a signature check means](../signatures.md).

## Chip and parts

| Part | What is known |
|---|---|
| Scaler | MStar MST9U4 (code) |
| Panel | BOE `M280DCA`, connected by eDP (code) |
| USB hub | Genesys GL3523 (inferred from its own firmware in the package) |
| Flash chip, LED drivers | Not known |

## Firmware

| Version | Size | SHA-256 |
|---|---|---|
| 1.0.4.0 | 1,970,238 bytes | `4034a08de61c867128336d9d40497ec06ef801cafbe84f0a531ce53e7bf84303` |

* The signature is RSA with 2048 bits. If neither copy of the firmware passes, the start-up code stops without a message (code). Not seen on a real
  monitor.
* Parts lie `0x10000` higher than on the other monitors here (code).
* The update program holds a separate image for the hub, and seems to reach the scaler through the hub (inferred).
* An [open proposal for fwupd](https://github.com/fwupd/fwupd/pull/11513), the Linux update program, names this monitor and updates it through
  the hub. It was not tried here.
* The code can keep a second copy of the image (code). How it is used on a real unit is not known.

## In the emulator

| Part | State |
|---|---|
| Start and main loop | Works, with the signature check skipped |
| Buttons, menu, messages | Not wired up |
| Video source | Not tried |

The skipped check is a switch **in the emulator's memory only**, so that the code can be read further. It does nothing to the file or to a
monitor.

## Local dimming

8 zones in the settings (code). Whether the product really dims them is not known.

## Menus and languages

94 tables of text were found, but `mstarfw` shows them poorly (code). The list of supported control codes has 47 entries (code).

## What the firmware tool does

`identify`, `check`, `extract` and `compare` work, and packing again gives the same file. `verify` states what the signature covers. The
[flash tool](../tools/flash-tool.md#the-tool-refuses-my-monitor) refuses it for good: a file with one byte changed is no longer HP's.

## Not known

* How the second copy of the image is used.
* What the 8 zones are.

## Best next step

Wire up the buttons in the emulator, so that the menus can be read. For changing firmware, choose another monitor.
