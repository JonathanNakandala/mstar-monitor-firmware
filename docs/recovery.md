# Making flashing safe

How to make writing monitor firmware safe to undo, with an external flash programmer, before anything is written.

> **As is, at your own risk.** Writing firmware can leave a monitor dead. Getting it back may need a chip programmer (SPI flash
> programmer) and opening the monitor. Writing has been seen to work on one Dell UP2718Q with firmware M2T102; no other monitor was tried.
> **Bringing back a monitor that does not start was never shown.** [Read this first](safety.md).

A monitor is safe to flash when you can put the old firmware back **even if it no longer starts**. The dependable way is an
external programmer: a small USB device that writes the flash chip directly, without help from the monitor.

This project's own test unit was flashed **without** one. That was a risk, not a method to copy: one failed write to the
wrong place could have left the monitor dead for good. Nobody here has yet done the steps below on a real monitor. They
are the suggested way, not a tried one. What can go wrong in a write, and how the tools guard against it, is under [Faults during a
write](how/write-faults.md).

## Why the USB cable is not enough

Firmware can be written over USB or the video cable ([ISP](glossary.md)). That works while the monitor runs. Whether it
still works when the monitor cannot start has not been shown, and finding out means breaking one on purpose.

## What you need

| Item | What to look for |
|---|---|
| Programmer | For **SPI NOR flash**, with **3.3 V on both the supply and the data lines**, and supported by [flashrom](https://www.flashrom.org/) |
| Connection | A test clip that fits the chip's package, or a socket and the skill to unsolder the chip |
| Computer | flashrom, and two copies of your backup on different disks |
| Tools | What it takes to open the monitor without breaking its clips |
| Power | A battery backup (UPS) for the monitor and the computer during every write |

**Programmers that fit:** a board based on the FTDI FT232H or FT2232H set to 3.3 V, or a Raspberry Pi using its own SPI
pins. The cheap CH341A programmers are common, but many put **5 V on the data lines** even when set to 3.3 V. Use one only
if you have measured 3.3 V on its data pins or it has been modified.

**Read the chip's marking first.** The test monitor's chip gives the ID of a Macronix 16 MiB part (seen), probably an MX25L12835F (inferred): 2.7 to
3.6 V, sold with 8 or 16 legs or without legs (WSON), and a clip fits only the kinds with legs. Which one your board has can be seen only by opening it.
Other monitors may use a 1.8 V chip, which 3.3 V can destroy.

## Before opening the monitor

> [!WARNING]
> **A monitor's power supply can hold a dangerous charge after it is unplugged.** Leave it unplugged for a while, do not
> touch the power board, and stop if you are not sure what you are looking at.

1. Read the whole flash twice: `fwtool backup flash` does that over USB and compares both reads ([flash tool](tools/flash-tool.md#what-you-need)).
2. Back up the settings memory ([EEPROM](dell-up2718q/eeprom.md)) too. It holds your unit's own calibration, and the flash programmer does not
   cover it. `fwtool backup eeprom` reads it. Writing it back was never tried on a monitor.
3. Try the new image in the [emulator](tools/emulator.md).

## Prove the way back

Do this while the monitor still works. A programmer you have not tested is not a way back.

1. Unplug the monitor from the mains and disconnect every cable. Connect the programmer.
2. Read the chip twice. Both reads must equal each other and the USB backup. If they do not, stop.
3. Write one unused block, read it back, then restore it and read again.
4. Disconnect the programmer and check that the monitor starts normally.

If the chip is not found, or reads differ: the clip may be the wrong way round or badly seated, or the rest of the board may
be drawing the programmer's power or using the same wires. Shorter wires and a lower speed can help. If not, the chip has to
be unsoldered for reading and writing.

## Then flash, smallest risk first

Go on only when the step before worked, and keep the programmer within reach.

| Step | What is written | If it goes wrong |
|---|---|---|
| 1 | An unused block, then put it back | Nothing reads it |
| 2 | New code in unused space | Not run until something points to it |
| 3 | A small change to the application | The monitor may not start: use the programmer |

On the UP2718Q these places are as below. Its addresses hold for no other monitor. Step 1 goes into the unused flash, step 2
too, and step 3 changes what the red part holds. The order that the [flash tool](tools/flash-tool.md#the-order-and-why) takes
without a programmer is different: it was chosen to do the dangerous writes first and only once.

![Flash chip of the Dell UP2718Q with the risk of writing each part: boot code and protected areas never written, Dell's program needed for start-up, pictures and texts outside the start-up check, the rest unused](dell-up2718q/images/flash-map-up2718q.svg)

The start-up code checks a checksum before it starts the application, and on some monitors a [signature](signatures.md) too.
Leave the boot code and the [protected areas](safety.md) alone. Do not cut the power during a write.

If a write stops while the monitor is still on, do not switch it off: [When a write stops](tools/flash-tool.md#when-a-write-stops).

## Which way back, and how sure it is

Begin with whether the monitor is still on. The table below says how sure each way is.

```mermaid
flowchart TD
    A{{"Did a write<br/>stop half way?"}} -- "yes" --> B["Leave it on<br/>fwtool restore"]
    A -- "no" --> C{{"Does it start?"}}
    C -- "yes" --> D{{"Only the custom<br/>menu is wrong?"}}
    D -- "yes" --> E["Exit in the first 30 s,<br/>then menu-off"]
    D -- "no" --> F["fwtool stock<br/>whole-chip"]
    C -- "no" --> G["Chip programmer<br/>and your backup"]
```

| Way | Needs a monitor that starts? | How sure |
|---|---|---|
| Exit in the first 30 seconds after power-on (one stock start) | Yes | Used on the monitor |
| Custom > Back to stock | Yes | In the emulator |
| `fwtool stock menu-off`: [switch the custom menu off](tools/flash-tool.md#back-to-stock) | Yes | Simulated. The state it leaves was seen on the monitor |
| `fwtool restore` with a write's session | It must still be on | Used on the monitor for a test sector. After a cut write: simulated |
| `fwtool stock whole-chip` | Yes | Simulated |
| `fwtool hdmi recover`, from a Linux computer | Perhaps not | On a **working** monitor it put one unused sector back. On one that does not start: **never tried** |
| A chip programmer | No | Not tried here |

When to pull which cable: [Taking the power away](tools/flash-tool.md#taking-the-power-away).

## If the monitor no longer starts

[After a bad write](after-a-bad-write.md) says what probably still runs in each case (from the code and the emulator, not from a broken monitor).

1. Unplug it, connect the programmer and read the chip. Keep that file: it shows what went wrong.
2. Write your backup and read it back to check.
3. Disconnect the programmer and start the monitor.

If it still does not start with the exact old contents, the fault is not in the flash.
