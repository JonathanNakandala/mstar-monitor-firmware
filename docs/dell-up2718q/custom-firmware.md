# Custom firmware

Custom firmware for the Dell UP2718Q: what the added menu and patches do, and how they are built.

> [!WARNING]
> **As is, at your own risk.** Writing firmware can leave a monitor dead. Getting it back may need a chip programmer (SPI flash
> programmer) and opening the monitor. It has been seen to work on one Dell UP2718Q; no other monitor was tried.
> [Read this first](../safety.md).

Every feature and its state in one list: [What it can do](capabilities.md).

This describes the single test unit. **This is experimental work on one monitor, not something to install.** It was
written without a hardware programmer, so a failed write could have destroyed the monitor ([what would make it
safe](../recovery.md)).

## How it is built

The stock application is changed as little as possible. Small additions in flash load the rest into memory after start-up.

```mermaid
flowchart TD
    BOOT["Stock boot and<br/>application"] --> K{{"Exit pressed in<br/>the first 30 s?"}}
    K -- "yes" --> ST["Stays stock<br/>until the next start"]
    K -- "no" --> T{{"Tries left?"}}
    T -- "no" --> ST
    T -- "yes: use one" --> M["Manager checks<br/>both copies"]
    M --> N["Runs the newer<br/>good copy"]
    N --> H{{"Still well<br/>after 60 s?"}}
    H -- "yes" --> OK["Tries are<br/>filled up again"]
    H -- "no" --> R["Next start:<br/>safe mode"]
```

The loader and the manager are two small programs in flash that stock never uses. The first decides **whether** to load anything,
the second decides **which** copy.

| Protection | How it works |
|---|---|
| Three tries | A counter in the settings memory. The loader takes one try before it loads anything. With none left the monitor stays stock until another manager is written |
| Report of health | Only code that has run for 60 seconds and says it is well gets the tries back |
| Checksum | A copy with a wrong CRC-32 is passed over for the other |
| Safe mode | If the last start never reported well, the manager tries the other copy. If that one is good, the first is **set aside** until it is written again |
| Nothing written to flash | The loader and the manager only read it. A power cut can cost a try, not the monitor |

* These protections were tested in the emulator with many kinds of damage, not by failing on purpose on the monitor.
* A copy that hangs still costs one dead start: unplug the monitor, and the next start knows.
* Pulling the plug in the first minute looks like a failed start.
* For the first 30 seconds or so after power-on the monitor behaves as stock.
* Pressing **Exit** at any time in those 30 seconds keeps it stock until the next start.
* Others > Firmware shows the running version: `M2T102` is stock, `M2T102 C4` is the custom copy.

How to get from the source to such a monitor: [Building the menu](build-the-menu.md).

## Where it is in the flash

The addresses are for the UP2718Q and for no other monitor.

![The 16 MiB flash chip of the Dell UP2718Q, stock and with the custom firmware: Dell's program, pictures and protected areas in the first 2.8 MiB; the loader inside the start of Dell's program; the menu manager, two menu copies and two calibration copies in unused flash](images/flash-map-up2718q.svg)

A stock chip holds one copy of Dell's program and no spare, so keep a backup of your own
([making flashing safe](../recovery.md)). The loader and the check fix are the only changes where a fault can stop the monitor
from starting.

## Installed on the test unit

| Part | What it does |
|---|---|
| Start-up settings check | Stops one kind of bad stored setting from preventing start-up |
| Fail-safe loader and manager | Load the menu, with the protections above |
| Copy A (older): Custom menu | [HDR modes](hdr-modes.md), backlight options, test patterns, status and [signal](../chip/inputs.md#the-signal-screen) screens, [fixes](stock-faults.md) |
| Copy B (newer, so it runs): live calibration build | The same, plus [3D table tests](colour-table.md), [live calibration](live-calibration.md), receiving a 3D table from the computer, a higher brightness limit for local dimming, a list to pick the HDR mode from, and the hours used on the Status screen |

Features start switched off (the fixes start on), except the HDR mode that the [stored calibration](stored-calibration.md#starting-in-a-mode)
names; on the test unit that is Reference. Nothing chosen in the menu is saved. Each change is listed under
[Patch recipes](patch-recipes.md).

## Test patterns

Under Custom > Test patterns, drawn by the chip's own pattern generator, so no computer is needed. They have run in the
emulator only.

| Pattern | What it shows |
|---|---|
| White screen | The whole screen white |
| White window | A white rectangle on black |
| Colour cycle | Red, green, blue, cyan, magenta, yellow, white, black, two seconds each |
| Self-test | The monitor's own self-test |

A key press ends one of the first three, and each also ends by itself after a minute. Nothing is stored.

## Seen on the monitor

The menu appears and reports its version, HDR Reference mode and live calibration work ([results](calibration.md)), and
a test 3D table takes effect. 3D tables sent from the computer work in both Reference modes
([results](colour-table.md#a-computed-table-measured)). Reference zoned and Pleasing with its three looks have been
measured, uniform dimming too, and the Fast response has been seen. Most other menu features have only been run in the
emulator.

The HDR calibration is [stored in flash](stored-calibration.md) as well; all three modes worked after a power cycle.
The present version, C4, starts in Reference. Its list of HDR modes and the hours used have been seen, and changing to
Reference zoned and back works.

**Once, the picture and menu were shifted sideways** (seen on the one unit). It was noticed some hours after a
short mains cut with the custom firmware running. Leaving the monitor without mains for 26 seconds cured it. That the cut
caused it is likely but not proven, and nothing shows whether the custom firmware played a part.

## Not on the monitor

* SDR local dimming and finer backlight steps: emulator only.
