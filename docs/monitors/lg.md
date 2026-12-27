# LG 28MQ780, 27GP950 and 27GL850

The firmware of the LG 28MQ780, 27GP950 and 27GL850 monitors, which have MStar MST9U4 and MST9U5 scaler chips: what is inside, and how
far each runs in the emulator.

The three were studied to very different depth. The 28MQ780 is known best. For the 27GL850 there is the first 2 MiB of its flash:
the whole program, but not its settings and calibration.

## Chip and parts

| | 28MQ780 | 27GP950 | 27GL850 |
|---|---|---|---|
| Kind | 28 inch, 2560x2880 | 27 inch, 4K, 144 to 160 Hz | 27 inch, 1440p, 144 Hz |
| Scaler | MST9U4 (code) | MST9U4 (code) | MST9U5 (code) |
| Second small processor | NXP LPC11U68 (inferred) | NXP, same role (inferred) | Not known |
| USB | USB-C controller Realtek RTS5450 (inferred) | Not known | Hub RTS5411 (from other people's notes, inferred) |
| Other | A part named `NT50510A` (code) | A decoder chip for compressed video, named `MSB3300` in the package (inferred) | Flash GD25Q128C (from other people's notes, inferred) |

**The second processor** talks to the scaler with [control messages](../dell-up2718q/control.md) of its own and asks for things such as the version,
the model name and the brightness (code). It also reads a temperature sensor, on the 28MQ780 a light sensor too, and handles lighting commands from
USB itself (code; the sensor types are inferred). If it finds that the fan has failed it tells the scaler, which then switches off (code). No route was found that passes a computer's messages through it to the scaler.

## Firmware

| Monitor | Version | Size | SHA-256 |
|---|---|---|---|
| 28MQ780 | 3.03 | 2,623,092 bytes | `966b3b38e7a1d14f0e2df06d78922fa5a7c5aff67d1ed7fbbd1245b12d60a645` |
| 27GP950 | 4.04 | 7,547,460 bytes | `762a42af86a8957602fe205571a007ab00da5dbbb295d65569bdd0a87dcc0943` |
| 27GL850 | 3.3 (from other people's notes) | First 2 MiB of the flash. The program ends at `0x1e36b3` | - |

**The 27GL850 file holds the whole main program.** The [27GL850 project](https://github.com/theli-ua/27GL850) found this. It was checked here: the lengths
in its headers fit, both of its checksums are right, and only `FF` follows (code). The settings and the calibration lie later in the flash, from `0x3d0000`
according to that project, and are not in the file.

No [signature](../signatures.md) was found in the 28MQ780 and 27GP950 images (code). The packages also hold programs for the other chips. An
update from a USB stick looks possible on the
28MQ780 (inferred).

## In the emulator

| Part | 28MQ780 | 27GP950 | 27GL850 |
|---|---|---|---|
| Start | Works | Works, with a work-around for one step | Works |
| Main loop | Works | Works | Not reached, see below |
| Buttons | Remote-style keys are understood | No | No |
| Menu | Does not open by a button | No | No |
| Second processor's messages | Answered (recorded earlier) | Answered (recorded earlier) | No |

Not working yet, and not looked into:

* **28MQ780: asking for the brightness as a computer does** (`emu ddc --get-vcp 0x10`) gives an empty reply.
* **28MQ780: a DisplayPort 4K source** stops at a register the emulator does not know.
* 27GP950: why the work-around is needed.

**27GL850: where it stops, and why it stays there.** The start gets through the set-up of the flash chip and the hardware. Then the firmware hands
the keys of its copy protection to the secure processor, through memory that the emulator does not have (`0x9000181e`). This project does not work on
copy protection, so nothing was made up to get past it. Single functions can still be [called by themselves](../other-work/lg-27gl850.md): that is how
the ignored messages were seen.

## Local dimming

| Monitor | Zones in the settings (code) |
|---|---|
| 28MQ780 | 24 (6 by 4) |
| 27GP950 | 64 (32 by 2) |
| 27GL850 | 24 |

Whether the products really dim them is not known.

## Menus and languages

28MQ780: probably [drawn pictures](../osd/approaches.md#drawn-pictures), like the Dell. 346 pictures and 20 fonts were found, but no tables
of text (code). The other two were not looked at.

## What the firmware tool does

28MQ780: `identify`, `check`, `extract` and pictures work. The 27GP950 image unpacks and packs to the same bytes, but has no profile in
`mstarfw` yet. Byte patches are refused on all three.

## Other people's work

An owner of a 27GL850-B made it listen to a computer on every input: [what they did, and the fault in the emulator](../other-work/lg-27gl850.md).
For the 28MQ780 there is [a control program for the Mac](../other-work/index.md#at-a-glance).

## Not known

* What sets the flag that lets the 28MQ780's menu open.
* Whether each update passes through the second processor.
* Most about the 27GL850. Its program is there to be read; its settings and calibration are not.

## Best next step

On the 28MQ780, find out why the brightness question gets no answer. The second processor's questions are answered, so there is a working case to
compare with.
