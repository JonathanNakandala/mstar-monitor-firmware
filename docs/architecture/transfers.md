# Transfers and speeds

How fast data moves into, inside and out of an MStar monitor: flash, memory, video link and USB, measured or calculated for the Dell UP2718Q.

> **As is, at your own risk.** Writing firmware can leave a monitor dead. Getting it back may need a chip programmer (SPI flash
> programmer) and opening the monitor. It has been seen to work on one Dell UP2718Q; no other monitor was tried.
> [Read this first](../safety.md).

How data gets into and out of these monitors, and how fast it went on the Dell UP2718Q. This is an explanation, not a
way to flash anything, and leaves out what that would take: read [Making flashing safe](../recovery.md) and
[Safety](../safety.md) first.

Words for how a thing is known are those of [The chip](../chip/index.md#how-it-is-known): seen, emulator, code, inferred. For
speeds, **measured** means timed on the test monitor and **calculated** means worked out from code or other figures.

## The layers

```mermaid
flowchart TD
    PC["Computer"]
    PC -- "USB cable" --> HUB["Hub chip in the monitor:<br/>bridges USB to I2C"]
    PC -- "HDMI cable,<br/>DDC wires (I2C)" --> SOC
    PC -- "DisplayPort cable,<br/>AUX channel" --> SOC
    HUB -- "I2C" --> SOC["Scaler chip"]
    SOC -- "DDC/CI: messages<br/>the firmware answers" --> FW["Running firmware"]
    SOC -- "ISP: a path to the<br/>flash controller" --> FLASH[("SPI flash")]
    FW --- FLASH
    FW -- "its own I2C wires" --> EEPROM[("EEPROM")]
```

Two different things travel over the same wires:

* **[DDC/CI](../glossary.md)** messages are read and answered by the running firmware. They change settings and, with the
  [custom firmware](../dell-up2718q/custom-firmware.md), carry calibration data.
* **[ISP](../glossary.md)** (in-system programming) is a second [I2C](../glossary.md) address that the chip itself answers.
  It gives a computer the flash chip behind it: read, erase, write. The firmware's processors are stopped for a write.

## The routes

| Route | For | Bus speed | Size of one piece | What limits it | Used by |
|---|---|---|---|---|---|
| DDC/CI over the video cable | Settings, information, factory functions | 100 kHz I2C (standard) | A few bytes to a few tens of bytes | The firmware needs time to prepare a reply: tools wait 40 to 50 ms (code) | Every monitor looked at; ordinary DDC tools; Dell Display Manager (code) |
| DDC/CI over USB | The same, without a video driver | 100 kHz on the I2C side (code, Dell) | 64-byte USB reports, up to 60 bytes of data each | Reply wait, one report at a time | Dell UP2718Q: Dell's updater and monitor library (code); this project's tools |
| ISP over USB | Read and write the flash | 400 kHz on the I2C side (code) | 64-byte reports; up to 256 bytes per write command | One command and a reply wait for every small step | Dell's Mac updater (code); `fwtool` (seen) |
| ISP over HDMI | The same, without the USB hub | DDC wires | Up to 4,096 bytes per read; 256 per write | The slow bus | This project's recovery tool (reading seen, one sector written seen); some other MStar monitors, by their own tools (code) |
| ISP over DisplayPort AUX | - | - | A Mac sends I2C over AUX in 16-byte pieces (code) | Whether the monitor answers ISP there is **not known**, and doubtful (inferred) | Nobody |
| USB stick in the monitor | Update without a computer | - | - | - | [Other brands](#other-monitors) |

The USB bridge can run its I2C side at 30, 100, 200 or 400 kHz (code). At 400 kHz, about half of the 32-byte DDC/CI
replies had a byte repeated (measured); DDC/CI is specified for 100 kHz, which this project's tools use for messages
(that the speed is the cause is inferred). Flash reads at 400 kHz were clean: two whole-chip reads were identical
(measured).

### The flash chip behind ISP

The Dell has a 16 MiB SPI NOR flash. SPI is the chip's own serial bus, between the scaler and the flash. It can only be
erased in blocks (4 KiB [sectors](../glossary.md) or 64 KiB blocks) and is written up to a 256-byte page at a time.
Bits can only be cleared by writing, so a change means erase, then write, then read back.

Dell's updater erases 64 KiB blocks and writes 256 bytes per command (code). `fwtool` works sector by sector.

### The EEPROM

Settings and per-unit calibration are in a separate small memory on its own two I2C wires, driven by the firmware bit by
bit (code). Its clock rate is not known. A computer reaches it only through the firmware, with DDC/CI messages, some of
which change things: see [Control from a computer](../dell-up2718q/control.md).

## Sending calibration data while the monitor runs

[Live calibration](../dell-up2718q/live-calibration.md) sends its data as DDC/CI messages with up to 24 bytes of data
each. The monitor holds the pieces aside, checks a checksum at the end, and only then uses them. Only the pieces that
changed are sent, so a correction is small.

| What | Size | Time | How known |
|---|---|---|---|
| A correction to the matrix and curves | 36 to 50 messages | 3.0 to 4.4 s, so about 80 to 90 ms a message | calculated from the logged times of real runs |
| A whole [3D table](../dell-up2718q/colour-table.md) | 29,664 bytes, 1,239 messages | 94 to 102 s | seen, three runs |
| A 3D table as small offsets from "no change" | 14,832 bytes; 578 messages sent | 47 s | seen, one run |

That is about 80 ms a message in every case.

## Measured speeds (Dell UP2718Q)

One monitor, one computer and cable per row. The write times include the [safety reads](#where-the-time-goes) the flasher
does; they are not the chip's own speed.

| Operation | Route | Time |
|---|---|---|
| Read all 16 MiB, once | USB | 9.4 min, about 29 KB/s |
| Read all 16 MiB | HDMI | 70.1 min, 3.9 KiB/s |
| 1,000 test exchanges of the link | USB / HDMI | 45 s / 76 s |
| One sector written in whole pages | USB | 18 to 22 s |
| One sector written one byte per command, long reply wait | USB | 7 min 42 s and 8 min 17 s |
| The same, short reply wait | USB | 2 min 34 s to 2 min 48 s |
| The same | HDMI | 2 min 38 s |
| Back up the settings memory (EEPROM), 17 regions, read with a check | DDC/CI over USB | about 14 min |
| Back up one stored calibration (CAL1 or CAL2) | DDC/CI over USB | 7.5 min, from file times |

**Not measured:** an erase on its own, a page write on its own, a single control message there and back, and any write
of a whole chip over either route. How long Dell's updater takes is only
[estimated](../dell-up2718q/dell-software.md#the-firmware-updater).

## Where the time goes

**Waiting, mostly.** Before and after every reply read over USB, `fwtool` listens for stray or surplus reports: 25 ms in
all (code). That protects against taking a late reply for the answer to the next question.

Writing one byte per command is the worst case. Each byte needs a status check, a "writing allowed" step, the byte, and
another status check:

| One byte over USB | |
|---|---|
| Time per byte | 113 ms (calculated from two timed sectors) |
| of which fixed waits, three reply reads | 75 ms (code) |
| of which 21 USB reports at about 1.8 ms | 38 ms (calculated) |
| 4,096 bytes | about 7.7 min |

With a shorter wait for the one-byte status reads a sector takes about 2.5 minutes (measured). The commands sent to the
chip are the same. Some places are written byte by byte on purpose, because a damaged long command would do more harm
there ([why](../how/write-faults.md#the-dangers)).

**HDMI wins on small commands and loses on bulk reads.** It has no fixed wait, but every byte takes about 0.24 ms in either
direction (calculated from the measurements; a 100 kHz bus alone would need 0.09 ms, and why it is slower is not known):

| | One byte written | 4 KiB read |
|---|---|---|
| USB | 113 ms | 0.17 s |
| HDMI | 18 ms | 1.0 s |

Both are calculated. A read of the whole chip is why HDMI takes 70 minutes against about 10.

**Safety reads.** After an erase and after each written sector, the flasher reads back the places a damaged address could
have hit. That is 8 to 10 s over USB and 46 to 60 s over HDMI for each such check (calculated), and is most of the time
for a sector written in whole pages.

## Other monitors

Nothing here was tried on a real monitor other than the Dell UP2718Q. No update from a USB stick was found in the Dell's
menus or firmware text.

| Monitor | What its files show | How known |
|---|---|---|
| Cooler Master GP27U, LG 28MQ780 | Update from a USB stick | inferred |
| KTC M27P20P, Dough Spectrum One | Update files of the "USB update" kind | inferred |
| Dough Spectrum One | Update packages also ship a Windows ISP programming tool, and separate updaters for a USB chip | the packages' file lists |
| HP U28 4K HDR | HP's updater reaches the scaler through a USB hub chip's I2C side, and checks a signature | code, inferred |
| Cooler Master GP27U, KTC M27P20P | Factory DDC/CI messages that erase or program flash | code |

Several of these firmwares also contain the DDC/CI code the Dell has: see [other
monitors](../dell-up2718q/control.md#other-monitors). Whether any of them offers a USB-to-I2C bridge like the Dell's is
not known.
