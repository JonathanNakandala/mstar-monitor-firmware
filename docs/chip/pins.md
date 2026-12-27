# Pins, buses and outside parts

The chip also runs the monitor's small electrical jobs: switching supplies, reading buttons, driving a fan and talking to
other chips. This is what is known about them on the Dell UP2718Q's board. No schematic was used. A part or pin's
role comes from what the firmware does with it, so most roles are **inferred**.

Bit by bit: [registers of pins, fans, buttons and lights](register-reference/pins.md).

> [!WARNING]
> **Do not write these pins.** A wrong level can switch off cooling, the screen's supply or the USB route to the monitor.

## Kinds of connection

| Kind | What it is | Used on the Dell for |
|---|---|---|
| [GPIO](../glossary.md) | A pin that software sets high or low, or reads | Supplies, hub control, light, fan switch, buttons |
| [PWM](../glossary.md) | A pin that switches fast, so the on-time sets a level | Fan speed, standby light |
| [ADC](../glossary.md) | Turns a voltage into a number | Some front buttons |
| [I2C](../glossary.md) | A slow two-wire bus | Settings memory, EDID memories, tilt sensor, control messages |
| [SPI](../glossary.md) | A serial bus | Flash chip, LED drivers |

## Supplies, fan and light

| Job | How | How it is known |
|---|---|---|
| LCD panel supply | A pin, switched with fixed delays at power on and off | Code |
| Another supply, for parts not needed in standby | A pin driven low by the 8051 in standby | Code; which rail is inferred |
| Fan on and off | One pin | Inferred |
| Fan speed | A PWM output at about 23 kHz: 75 %, or 100 % in HDR | Code; frequency inferred |
| Fan starts in factory mode, and by itself on a hot day | | Seen |
| Power light | One pin; in standby the 8051 fades it with PWM | Code, emulator |

The program reads **no temperature**. The fan is asked for by an input pin whose source is not known, or by factory mode
(code). No separate "backlight enable" pin was found: the program darkens the screen by sending zero levels to the LED
drivers (code).

## Buttons

The 8051 reads all six. The power key and one other are on plain input pins. Four are on two ADC inputs, two to each, told
apart by voltage (code). It puts the result in a shared byte that the main processor reads. No touch controller or key chip
is involved.

## I2C: who drives which bus

| Bus | Driven by | How it is known |
|---|---|---|
| Settings memory (EEPROM) | The main processor, bit by bit on two pins | Code |
| EDID memories next to the HDMI connectors | The main processor | Inferred |
| Control messages on the video cables | Four hardware engines in the chip | Code |
| [Tilt sensor](#tilt-sensor) and a few other devices | The 8051, bit by bit | Code, inferred |
| Panel side channel | The panel link's own AUX channel, not I2C pins | Code |

Which of the four control-message engines belongs to which connector has not been worked out.

## Tilt sensor

A small acceleration sensor tells the monitor which way it is turned. All it does is turn the **menu**, with Auto Rotation on.

| | | How it is known |
|---|---|---|
| Address | `0x29` on a two-wire bus of the 8051 | Code |
| What it gives | The pull of gravity along three axes | Code; meaning inferred |
| Read by | The 8051, about twice a second | Code; rate inferred |
| Passed on as | One byte for the main program: one of four positions. If none fits, for example lying flat, it reports a fixed one of them | Code, emulator |
| Part | Fits an ST LIS3DE or a relative | Inferred; not seen on the board |

The 8051's routine was run against a pretend sensor in the emulator and gave the expected position each time. Which position is
the normal upright one was not worked out. Sensors of this kind often measure temperature too, but the firmware never asks for it.

## The flash chip

The chip has its own SPI flash controller. It can show the flash as memory, or send commands one at a time. Both processors
read from the same chip. How the hardware shares it between them is not known. See the [memory map](memory.md#flash).

## Parts outside the chip

| Part | What it is | How it is known |
|---|---|---|
| Flash | Macronix, 16 MB. Probably an MX25L12835F: [how often it can be written](memory-wear.md) | ID seen; part inferred |
| USB hub | Microchip USB5734. It also lets a computer reach the chip's I2C | Seen, code |
| LED drivers | 24 chips of 16 outputs, part not identified | Emulator |
| Settings memory | A small EEPROM for settings and calibration | Code |
| DRAM | Part number not known | |

The hub is a separate chip with its own built-in program. The scaler controls it with a few pins: power, reset and which
computer port is used. While the monitor is on the main processor drives them. In standby the 8051 takes over (code).

No light sensor or thermometer was found in what the firmware drives (inferred). The Dell has a line-out connector (seen),
and one pin goes on and off with the sound, so a part outside the chip may sit in between (inferred). The chip's own audio
blocks are on [Picture hardware](picture-hardware.md#sound).
