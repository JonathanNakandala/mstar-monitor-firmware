# EEPROM map

The UP2718Q keeps its settings and its factory calibration in a small memory of its own, the [EEPROM](../glossary.md),
separate from the flash that holds the firmware. Addresses are for this monitor with firmware
M2T102 only.

> [!WARNING]
> **Do not write to it.** The factory calibration of your unit exists nowhere else. Reading back the memory of one monitor
> worked, but **writing a backup back has never been tried on a monitor**, only in the emulator. The message that writes it
> checks neither the address nor a checksum, so one wrong byte lands wherever it points.

Only places and meanings are given, never what one monitor holds. **How it is known** uses *Seen* (on the monitor), *Emulator*,
*Code* (read in the firmware) and *Inferred*.

## Overview

| | |
|---|---|
| Size | 128 KB (131,072 bytes), in 128-byte pages |
| Connection | Two wires of its own (I2C), driven by the main processor. The upper 64 KB answer on a second device address |
| In use | About 115,400 bytes, two thirds of them CAL1 and CAL2 |
| No use seen | About 13,000 bytes |
| Not examined | About 2,600 bytes |

All from the code. A computer reaches it only through the firmware, and only in [factory mode](factory-mode.md).

![Map of the 128 KB settings memory: the whole of it to scale with three parts enlarged, and a list of 26 areas by address. Factory and calibration data fill most of it, mainly factory uniformity data, CAL1 and CAL2; settings are under 1 %; about 10 % has no use seen and about 2 % is protected or identity areas, not examined](images/eeprom-map.svg)

Factory colour and calibration data exist only here: **do not write to this memory**. The dotted areas are bytes that the
table below does not list.

## Regions

| Address | Bytes | What it is | Who writes it, and when | Check or second copy | How it is known |
|---|---|---|---|---|---|
| `0x00000` to `0x00A17` | 2,584 | **Not examined** (protected and identity areas) | | | |
| `0x00A18` to `0x00BFF` | 488 | No use seen | | | Code |
| `0x00C00` | 1 | [First-start mark](#the-first-start-mark) | The firmware, as the last step of its first start | A fixed value | Code, emulator |
| `0x00C01` to `0x00C04` | 4 | [Time on](#time-on) | The firmware, while running | None | Code, emulator |
| `0x00C05` to `0x00C3A` | 54 | Factory levels: white balance, brightness steps, maximum backlight | Factory; the [factory menu](factory-mode.md#what-is-in-the-factory-menu) | None; some are brought into range at start | Code, emulator |
| `0x00C3B` to `0x00CEA` | 176 | [Settings](#settings-one-by-one) | You, 1 to 3 seconds after the last change; resets | None; some are brought into range | Code, emulator |
| `0x00CEB` to `0x00D99` | 175 | Service data of the unit: identity, date of manufacture, state of factory steps | Factory | Sums of the blocks sent to a source | Code. **Contents not read** |
| `0x00D9A` to `0x00DB1` | 24 | No use seen | | | Code |
| `0x00DB2` to `0x015B1` | 2,048 | Eight [EDIDs](../glossary.md) of 256 bytes, what the monitor tells a DisplayPort source: for each of the two inputs one with Smart HDR, one without, one for DisplayPort 1.1, one for PBP | Factory | A checksum per 128 bytes. A bad one is replaced by the firmware's own copy | Code, emulator |
| `0x015B2` to `0x017EA` | 569 | No use seen | | | Code |
| `0x017EB` to `0x01AEA` | 768 | A copy of a built-in EDID and leftovers. Nothing reads it | First start | None | Code |
| `0x01AEB` to `0x01CEA` | 512 | No use seen | | | Code |
| `0x01CEB` to `0x01F1A` | 560 | [Picture settings](#picture-settings): 16 records of 35 bytes | You, resets | None | Code, emulator |
| `0x01F1B` to `0x01F2A` | 16 | Contrast, 4 bytes for each input | You, resets | None | Code, emulator |
| `0x01F2B` to `0x01F5A` | 48 | No use seen | | | Code |
| `0x01F5B` to `0x08706` | 26,540 | Factory uniformity data | Factory. The firmware has code that writes it; what sets that off is not known | Check bytes | Code; the inner layout is unknown |
| `0x08707` to `0x09690` | 3,978 | Factory colour: 4 sets of output curves, 6 colour matrices | The same | Two check bytes for each record | Code |
| `0x09691` to `0x09791` | 257 | Probably a copy of an output curve | The same | One check byte | Inferred |
| `0x09792` to `0x1357D` | 40,428 | CAL1 | Dell's calibration program; a factory reset erases it | Flags for the parts that are set | Code, emulator |
| `0x1357E` to `0x1D369` | 40,428 | CAL2 | The same | The same | Code, emulator |
| `0x1D36A` to `0x1D377` | 14 | When CAL1 and CAL2 were made | The same | | Code |
| `0x1D378` to `0x1FEFF` | 11,144 | No use seen | | | Code |
| `0x1FF00` to `0x1FF05` | 6 | Failed starts counted by this project's loader | [Custom firmware](custom-firmware.md#how-it-is-built) | | Emulator |
| `0x1FF10` to `0x1FF17` | 8 | A menu copy this project's manager has set aside | The same | | Emulator |

**There is no second copy of anything here.** CAL1 and CAL2 are two separate calibrations, not a pair of backups. "No use seen" is
not a promise that a byte is free.

## The first-start mark

At every start the firmware looks at `0x00C00`. If the byte is not the value it expects, it takes the monitor for a new one: it
fills the factory levels and all settings with the defaults in the firmware, empties CAL1 and CAL2, and sets the mark
last (code). **Your unit's own white balance and brightness levels would be gone.** So never change this byte.

## Time on

| | |
|---|---|
| Where | `0x00C01` to `0x00C04` |
| Format | Seconds, 32 bits, lowest byte first |
| Written | By the firmware, every 20 minutes while the monitor is on (code). [How often such a memory can be written](../chip/memory-wear.md) |
| Read | Code `C0` gives hours, but only 16 bits, so it starts again at 0 after 65,536 hours (emulator). With this project's firmware: [Status > Hours used](menu-map.md#status-signal-and-fixes), seen on the monitor |
| Set to 0 by | "Reset Timer" in the factory menu, and Dell's factory restore message. A normal Factory Reset leaves it alone (code) |

## Settings, one by one

Brightness and similar values are kept for each input, always in the order DP, mDP, HDMI 1, HDMI 2. All are from the code, and
most were also changed and read back in the emulator.

### On and off flags

Several switches share one byte. Bit 0 is the lowest.

| Address | Bit | Meaning when set |
|---|---|---|
| `0x00C3B` | 0 | Monitor switched on. If clear, it stays in standby after mains returns |
| | 1, 2 | [Factory mode](factory-mode.md) |
| | 3 | Menu locked |
| | 4 | Probably the power button lock (inferred) |
| | 5 | DDC/CI on. If clear, the monitor ignores control messages |
| | 6 | LCD Conditioning running |
| `0x00C3C` | 0 | Response Time: Fast |
| | 4 | Smart HDR is Vivid; clear: Normal |
| | 6 | Power light on while in use |
| | 7 | Smart HDR on |
| `0x00C3D` | 1, 2, 3 | Uniformity Compensation wanted in Standard, Custom Color, Color Temp. |
| | 7 | Monitor Sleep enabled |
| `0x00C3E` | 5 | Input Auto Select on |
| `0x00C3F` | 1 | Acknowledge SDK access |
| | 2 | Not a setting: used while a brightness change fades. The stored value has no visible effect (emulator) |
| | 3 | USB on during standby |
| | 6 | Uniformity Compensation active now |
| `0x00C40` | 2 | Auto Rotation on |
| `0x00C41` | 6 | Backlight switched off by the computer |

Bits not listed are unknown or only used while running. Because the firmware changes these bytes by itself, a copy of
them is only a snapshot.

### Values

| Address | Meaning | Values |
|---|---|---|
| `0x00C44` | Input chosen | 0 automatic, 1 DP, 2 mDP, 3 HDMI 1, 4 HDMI 2 |
| `0x00C45` to `0x00C54` | Aspect Ratio, for 4 windows of 4 inputs | 0 wide, 1 Auto Resize, 2 4:3, 3 1:1 |
| `0x00C56` | Two windows | 0 off, 1 PIP, 2 PBP |
| `0x00C58`, `0x00C59` | Input in the main and the second window | 0 DP, 1 mDP, 2 HDMI 1, 3 HDMI 2 |
| `0x00C5D` | Window size | 0 PIP Small, 1 PIP Large, 2 PBP |
| `0x00C75` | Menu language | 0 to 7, in [menu order](menu-map.md#menu) |
| `0x00C76` | Menu transparency | 0 to 5 |
| `0x00C7B` | Menu timer | 5 to 60 seconds |
| `0x00C89` to `0x00C8C` | **Brightness**, four inputs | 0 to 100 |
| `0x00C99` to `0x00C9C` | Brightness in DCI-P3 | 0 to 100 |
| `0x00CE4` to `0x00CE7` | Brightness in ComfortView | 0 to 100 |
| `0x00CA1` to `0x00CA4` | Color Temp. | 0 to 5: 5000, 5700, 6500, 7500, 9300, 10000 K |
| `0x00CA5` to `0x00CA7` | Shortcut keys 1 to 3 | 0 to 6 |
| `0x00CA8` to `0x00CAD` | The preset, then the input, each shortcut shows | |
| `0x00CB9` to `0x00CC8` | Color Space, 4 bytes for each input | 0 to 6, in menu order |
| `0x00CD5` | PIP Location | 0 top left, 1 top right, 2 bottom right, 3 bottom left |
| `0x00CE8` | DisplayPort version (inferred) | 1.1, or 1.2 and later |
| `0x00CE9`, `0x00CEA` | Input of USB 1 and USB 2 | 0 DP, 1 mDP, 2 HDMI 1, 3 HDMI 2 |

About a third of this area has no known meaning.

### Picture settings

There is a record of 35 bytes for each input and window. It starts at `0x01CEB` + input x 140 + window x 35, both counted from 0.
The main window is 0.

| Offset | Meaning |
|---|---|
| `+0` | Input Color Format: 0 RGB, 1 YPbPr |
| `+1` | Which tone curve is used |
| `+3` to `+5` | Saturation slider of Movie and Game |
| `+6` to `+8` | Hue slider of Movie and Game |
| `+9` | **Preset**: 0 to 6, in menu order |
| `+10` to `+13` | Sharpness, for different kinds of signal and preset |
| `+14` to `+16` | Custom Color gain: red, green, blue |
| `+17` to `+19` | Custom Color offset |
| `+20` to `+25` | Hue of red, green, blue, cyan, magenta, yellow |
| `+26` to `+31` | Saturation of the same six |

> [!WARNING]
> **Bad values here can stop the monitor starting.** With `+0`, `+1` or `+9` out of range the stock firmware hung at start in the
> emulator. The custom firmware has a [start-up check](stock-faults.md) for it.

Contrast is separate: `0x01F1B` + input x 4, with ComfortView's value 3 bytes later.

## What HDMI sources are told

The descriptions for HDMI are not in this memory but in small ones of their own, probably one at each connector. The firmware writes them
**once**, at a start when a mark in the service data is not set and **no cable is in either HDMI socket** (code; that the two pins it
checks mean "cable" is inferred). There are three for each input: Smart HDR on, off, and PBP. It does not read them back. The emulator ran
this with the "no cable" answer forced; it was never watched on a monitor.

## If the power fails during a save

Such a chip rewrites a whole page at a time, so a power cut may damage more than the byte that was being saved. In the emulator the
power was cut at every write of several of Dell's saves, and the bytes, or the whole 256-byte block around them, were left old, blank or random:

| Save | Cuts tried | Monitor did not start normally afterwards |
|---|---|---|
| First start | 630 | 2 |
| Ordinary start | 14 | 2 |
| Brightness, contrast, preset, Color Temp., input | 140 | 12 |
| Factory reset | 182 | 9 |

* Two of these were looked into, both in the page at `0x00C00`; the others probably have the same causes (inferred). In one the "switched
  on" bit was cleared, so the monitor waited in standby, where the power button should help (inferred). In the other a damaged byte sent
  the program to a register the emulator does not have; what the chip would do is not known.
* **These are not odds for a real monitor.** All but 1 of the 25 need the whole page to be spoiled, which is the worst case, and the fitted
  chip is not identified. The firmware had this project's [start-up check](stock-faults.md) in it, which stock lacks.
* Simple habit: after changing a setting wait a few seconds before switching off the mains.

## What a reset touches

| | Settings | Time on | Factory levels and calibration | CAL1, CAL2 |
|---|---|---|---|---|
| Factory Reset (menu, or code `04`) | Defaults | Kept | Kept | **Erased**; kept by this project's [fix](stock-faults.md) unless in factory mode |
| Reset Display and the other small resets | Their part | Kept | Kept | Kept |
| Clear User Area in the [factory menu](factory-mode.md) | Defaults | Not checked | Kept | **Erased**, also with this project's fix |
| First-start mark lost | Defaults | Set to 0 | **Replaced by defaults** | **Erased** |

Code and emulator. For the uniformity and colour tables "kept" means that no reset was found that writes them; that search
could not follow every path.

## Backing it up

Reading 17 regions over USB took [about 14 minutes](../architecture/transfers.md) on the test monitor, each read twice and
compared (seen). It needs [factory mode](factory-mode.md), so it changes some settings on the way in. The areas that were not
examined and the service data are left out, so it is not a full copy.

Some of the factory levels have no known meaning, and a wrong value there is not corrected at start (code). Only your own unit's backup is a safe
source for them.

Going back is **not proven**: a trial that only compared a backup with the monitor found no difference, and writing it back has
only run in the emulator. A backup is also useless for another monitor: calibration belongs to one panel. Do not share it.
