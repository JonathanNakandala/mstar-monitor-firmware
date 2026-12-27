# How often can it be written?

A monitor has two memories that keep their contents without power, and both wear out when they are written. **You are unlikely to reach
the limit of either by hand.** A script that changes a setting every minute could.

| Memory | Holds | Rated for | Written by |
|---|---|---|---|
| [Flash](memory.md#flash) | The firmware, and this project's additions | Typically 100,000 erases of the same place | A firmware update or the flash tool |
| [EEPROM](../dell-up2718q/eeprom.md), the settings memory | Settings, time on, calibration | **Not known for the Dell.** A comparable part: 1,000,000 writes | The monitor itself, in daily use |

The words for how something is known are explained [here](index.md#how-it-is-known). Everything is about the Dell UP2718Q unless it says otherwise.

## The flash chip

The Dell's chip answers with the ID of a Macronix 128 Mbit (16 MiB) part (seen). That it is exactly the **MX25L12835F** is inferred from
that ID and the data sheet. Nobody has read the marking on the chip.

The data sheet of the MX25L12835F (Macronix P/N PM1795, revision 1.7, 11 August 2025) says:

| | Typical | Maximum |
|---|---|---|
| Erase and program cycles | 100,000 | |
| Erasing one sector (4 KB) | 30 ms | 120 ms |
| Programming one page (up to 256 bytes) | 0.5 ms | 1.5 ms |

* It also states that data is kept for 20 years at 55 °C.
* **"Typical" is not a promise.** It is not a guaranteed minimum for each chip.
* It counts for **each place** that is erased, not for the chip as a whole. Writing one sector does not wear out the others.
* The [flash tool](../tools/flash-tool.md#during-a-write) erases a sector once for each write, or up to three times if it has to try again.

**An example.** Writing the same sector ten times a day: 100,000 / 10 / 365 = about 27 years.

So wear is not what makes flashing dangerous. **An interrupted or wrong write is**: [Faults during a write](../how/write-faults.md).

Dell's program was not found to write the flash while the monitor is used (code). In the emulator, starting, saving settings, a factory reset and
switching off wrote none.

## The settings memory

This is a separate, smaller chip. **Its part number is not known**, so neither is its limit.

As a comparison only: Microchip's AT24CM01 has the same size, 128 KB. Its [data
sheet](https://ww1.microchip.com/downloads/aemDocuments/documents/MPD/ProductDocuments/DataSheets/AT24CM01-1-Mbit-I2C-Serial-EEPROM-Data-Sheet-DS20006170.pdf)
gives at least 1,000,000 writes at 25 °C and 3.3 V, counted for each group of four bytes. That says nothing certain about the Dell's chip.

### What is written, and when

| What | When | How it is known |
|---|---|---|
| A setting changed from a computer | Once, after [1 to 3 seconds without another message](../dell-up2718q/control.md#what-happens-to-a-message). Dragging a slider without a pause is one save, not hundreds | Code |
| The same value sent again | That save compares first and writes only the bytes that differ, so nothing is written for it. Some other parts of the program write without comparing; which settings that concerns was not sorted out | Code |
| A setting changed in Dell's menu | Saved too. How many writes one held button makes is not known | Code |
| [Time on](../dell-up2718q/eeprom.md#time-on) | Every 20 minutes while the monitor is on, without you | Code |
| Switching off with the button | A mark that says so | Code |
| An ordinary start | One write | Emulator |
| CAL1 or CAL2 | When a calibration program saves, and at a [factory reset](../dell-up2718q/eeprom.md#what-a-reset-touches) | Code, emulator |

What standby alone writes was not listed separately.

### What this project's firmware adds

| Part | Writes to the settings memory | How it is known |
|---|---|---|
| [Loader](../dell-up2718q/custom-firmware.md#how-it-is-built) | Two for each good start: one try is taken, and given back after 60 seconds. Waking from standby [is a start too](../dell-up2718q/stored-calibration.md#starting-in-a-mode) | Code, emulator |
| Custom menu | Its choices: none, they are not saved. If an HDR mode needs another Smart HDR setting, Dell's program saves that one | Code |
| [Live calibration](../dell-up2718q/live-calibration.md) | None. It works in memory only | Code |
| [Stored calibration](../dell-up2718q/stored-calibration.md) | None. It is a flash write, made once each time you store one | Code |

## When it can matter: scripts

A program that sets a **different** brightness once a minute, day and night, makes 60 x 24 x 365 = 525,600 saves a year.

> years = rated writes / (saves in a day x 365)

With 1,000,000 as the rated number, which is **an assumption for the Dell**:

| Saves of the same setting | In a day | Years to 1,000,000 |
|---|---|---|
| Every minute, day and night | 1,440 | 1.9 |
| Every 10 minutes, day and night | 144 | 19 |
| Every hour, day and night | 24 | 114 |
| Ten times a day | 10 | 274 |
| *Time on, with the monitor never off* | 72 | 38 |

For your own numbers, here for every 5 minutes:

```sh
python3 -c "print(1_000_000 / (288 * 365))"
```

```text
9.512937595129376
```

Other monitors may save differently. Whether they wait, or compare, was not looked at.

## What to do

* **Try things in memory first.** [Live calibration](../dell-up2718q/live-calibration.md) changes the running monitor and stores nothing.
  [Developer mode](../dell-up2718q/developer-mode.md) is meant for the same, but was never tried on a monitor.
* **Do not let a script set values in a loop.** Set one when something has really changed, and in larger steps: five levels a day, not a
  slow fade.
* **Set a value only when it is different.** Let the script remember what it set last. Reading it back each time has two traps: on the Dell each
  question [puts off the save](../dell-up2718q/control.md#what-a-computer-can-read-and-set), and some monitors
  [answer one lower than was set](../tools/ddc-check.md#other-monitors) (emulator).
* **Test a script in the [emulator](../tools/emulator.md)**, where nothing wears out.
* Wait a few seconds after a change before you cut the mains: [why](../dell-up2718q/eeprom.md#if-the-power-fails-during-a-save).
