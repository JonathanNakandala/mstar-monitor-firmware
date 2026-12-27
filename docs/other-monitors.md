# Monitors side by side

What the firmware of several monitors says about the same subject. **None of it was tried on those monitors.** Everything about one
monitor is on [its own page](monitors/index.md). The marks are *code* (read in the firmware) and *emulator*, as
[on the chip pages](chip/index.md#how-it-is-known).

Want to work on one of these, or on a monitor that is not here? [Start with your monitor](start-with-your-monitor.md).
What is still open about them: [Open questions](open-questions/other-monitors.md).

## FreeSync ranges

A firmware states its range in the [EDID](glossary.md) it gives the computer. The range is what the maker's description
says, not a measurement of the panel, and a firmware holds several descriptions, so which one your unit serves depends on
its settings (code).

| Monitor | FreeSync range in its EDIDs |
|---|---|
| Dell UP2718Q, UP3218K | None offered |
| LG 28MQ780 | None offered (its stated refresh range is 59 to 61 Hz) |
| LG 27GP950 | 48 to 120, 144 or 160 Hz, or 60 to 120 or 144 Hz, depending on the description |
| HP U28 4K HDR | 40 to 60 Hz |
| Samsung Odyssey G5 | 60 to 165 Hz on DisplayPort, 60 to 100 Hz on HDMI |
| KTC M27P20P | 48 to 160 Hz; some HDMI descriptions offer none |
| Cooler Master GP27U | 48 to 160 Hz; some HDMI descriptions offer none |
| Dough Spectrum One, ES07D02 builds | 48 to 240 Hz; some descriptions offer none |
| Dough Spectrum One, ES07D03 and ES07DC9 builds | 48 to 144 Hz; some descriptions offer none |

For the last four rows, the FreeSync range is from AMD's block in the descriptions. HDMI's own variable rate fields
repeat it, except on the ES07D02 builds, where they say 48 to 280 Hz (code).

How the Dell handles a source that claims FreeSync anyway is under [Latency and refresh](chip/latency.md#freesync).

## What the KTC, Cooler Master and Dough descriptions claim

All of this is what the monitor would tell a computer, read from the firmware files (code). It is not a measurement.
Which socket or setting serves which description is not known, and a stored description may never be served (inferred).

| Name in the description | Highest timing | HDR (peak / average, cd/m2) | Colour |
|---|---|---|---|
| `M27P20P` | 3840x2160 at 160 Hz | PQ, 1015 / 658 on DisplayPort, 1015 / 630 on HDMI | 10 bit, BT.2020; HDMI also offers 12 bit |
| `GP27-FUS` | 3840x2160 at 160 Hz | PQ, 1207 / 854 on DisplayPort, 1207 / 818 on HDMI | 10 bit, BT.2020; HDMI also offers 12 bit |
| `ES07D02` | 2560x1440 at 280 Hz | PQ, 718 / 718 | 10 bit, BT.2020 and xvYCC |
| `ES07D03` | 3840x2160 at 144 Hz | PQ, 718 / 718 | 10 bit (12 in some), BT.2020 and xvYCC |

* The HDR figures are claims in the description, and higher than a panel may reach. Nothing here measured them.
* The `M27P20P` and `GP27-FUS` HDMI descriptions claim HDMI 2.1 rates (code).
* Some Dough descriptions leave out HDR and FreeSync. Those that stop at 76 Hz look like the ones for two pictures side
  by side (inferred).
* The same firmware files also hold other products' descriptions (from Philips and Acer monitors, for example).

### Partition 010f

These descriptions sit in one section of each firmware, numbered `010f`. It is the program for a separate input chip in
front of the scaler (inferred from how the main program sends it to the chip, code). The tools read this section on the
files the project has listed. They refuse to change or flash it. The input chip has copy protection code of its own, so a
few dense blocks inside the section are never read.

## Compared on other pages

| Subject | Page |
|---|---|
| Chip, panel, backlight, menus, updates, buttons and sound | [Monitors compared](monitors/compared.md) |
| Everything a monitor tells the computer | [EDIDs](monitors/edids.md) |
| Overdrive tables | [Overdrive](chip/overdrive.md#which-monitors-share-it) |
| Picture in picture, and up to four windows | [Several inputs at once](chip/windows.md#monitors-compared) |
| Menus: drawn pictures or character cells | [How monitors make their menus](osd/approaches.md#which-monitor-uses-which-and-how-that-is-known) |
| Pictures and start-up logos | [Pictures](osd/pictures.md) |
| Control codes each monitor accepts | [Control codes](control-codes/index.md) |
| Signatures, and who checks them | [Signature checking](signatures.md#monitor-by-monitor) |
| Backlight zones | [Backlight and dimming](chip/backlight.md#other-monitors) |

## LG: a second microcontroller

Two LG monitors have a second small chip on the board that talks to the scaler with messages of its own: see
[LG](monitors/lg.md#chip-and-parts).

## Control messages

Shared faults and odd behaviour on five monitors are under
[Control from a computer](dell-up2718q/control.md#other-monitors).
