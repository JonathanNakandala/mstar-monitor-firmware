# Registers: Pins, fans, buttons and lights

Part of the [register reference](../register-reference.md), from the Dell UP2718Q's firmware. The reference explains the columns and how sure each word is.

> [!WARNING]
> **Knowing a register does not make it safe to write.** Some writes can damage hardware (the panel's power and clock,
> the LEDs, the fan), erase the flash chip or stop the monitor until mains power is removed. Never write a register on a
> real monitor because it is listed here. Reading a wrong address can also
> [hang the monitor](../registers.md#registers-that-are-dangerous-to-read).

What the pins are for on the board: [Pins, buses and outside parts](../pins.md).

## Pins

Bank `0x0004`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780, HP U28.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x041A` | `0xA0000834` |   | RW | Choose what the pins of the LED driver serial link are used for. | Inferred | picture |
| `0x041B` | `0xA0000835` | 0-1,4 | RW | Bit 4 gives pins to the LED driver link. Bits 0 and 1 choose which flash chip select is wired out. A wrong value can cut off the backlight link or the boot flash. | Code | **hardware**, **hang** |
| `0x041C` | `0xA0000838` | 0 | RW | Also chooses the use of pins for the LED driver serial link. | Inferred | picture |
| `0x0420` | `0xA0000840` | 2-7 | RW | Output levels of a group of pins. Bit 7 switches the fan (1 is on). Bits 2 to 6 drive the lines of the settings memory (EEPROM) and choose an EDID bank. The standby processor uses bits 4 and 5 for the settings memory. | Code | **hardware**, **data** |
| `0x0422` | `0xA0000844` |   | RW | Output enables for 0x420: 0 makes the pin an output. The standby processor sets bit 7 when it goes to standby or off, which lets go of the fan pin. | Code | **hardware**, **data** |
| `0x0424` | `0xA0000848` | 0-7 | R | Input levels of the same pins, such as the data line of the settings memory. The standby processor also reads bits 0 and 1 to see which computer is connected to the USB hub. | Code | none known |
| `0x042C` | `0xA0000858` | 0,2-5 | RW | Bit 0 drives the power light. Bit 3 is driven by factory control messages. The standby processor uses bits 1, 2, 4, 5 and 7 for the USB hub: bit 7 resets it, bits 2 and 5 power it, bits 1 and 4 choose the computer. Bit 0 might instead protect the settings memory from writes; this is not settled. | Inferred | none known |
| `0x042E` | `0xA000085C` | 0,3 | RW | Output enables for 0x42C. | Inferred | ? |
| `0x0434` | `0xA0000868` | 0-3,6,7 | RW | Power rails. Bit 6 switches the supply of the LCD panel and its timing board. Bit 7 switches the supply of the chip outside the standby area (the standby processor turns it off in standby). Bits 0 and 1 are settings memory and EDID lines. A wrong sequence can damage the power-up order. | Code | **hardware** |
| `0x0436` | `0xA000086C` | 0-4,6,7 | RW | Output enables for 0x434: 0 makes the pin an output. | Code | **hardware** |
| `0x043A` | `0xA0000874` | 2-3 | W | Standby processor: clock (bit 2) and data (bit 3) of the two-wire bus to the tilt sensor, only ever written 0. | Emulator | none known |
| `0x043B` | `0xA0000875` | 2-3 | W | Standby processor: releases (1) or pulls low (0) the two lines of the tilt sensor bus. | Emulator | none known |
| `0x043C` | `0xA0000878` | 4 | R | Bit 4 is an input that asks for the fan when low. What drives it is not known; a temperature switch is the likely source. The standby processor uses bits 2 and 3 as the data lines of the tilt sensor. | Inferred | none known |
| `0x0442` | `0xA0000884` | 2-3 | R | Standby processor: button inputs. Bit 2 is the power key (low means pressed), bit 3 another key. | Inferred | none known |
| `0x044A` | `0xA0000894` | 0,7 | RW | Bit 0 is set when sound is routed and cleared when not (an amplifier or output enable). | Inferred | none known |
| `0x0480`–`0x0481` | `0xA0000900`–`0xA0000901` | 0 | RW | Two pins that drive the small memory holding the HDMI EDID (bit-banged: software toggles the pins one step at a time). | Inferred | **data** |
| `0x0482` | `0xA0000904` | 0 | R | Input of that pair of pins. | Inferred | none known |
| `0x0484`–`0x0485` | `0xA0000908`–`0xA0000909` | 0 | RW | A second pair of pins for an HDMI EDID memory. | Inferred | **data** |
| `0x0486` | `0xA000090C` | 0 | R | Input of the second pair. | Inferred | none known |

## PWM channels 0 to 9

Bank `0x0005`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x0580`–`0x0581` | `0xA0000B00`–`0xA0000B01` | 0-2,7-13 | RW | Switch the outputs of PWM channels 0 to 9 on and off. Bits 0, 1, 2 and 7 of the first byte are channels 0 to 3; bits 0 to 5 of the second are channels 4 to 9. Clearing channel 8 stops the fan. | Emulator | **hardware** |
| `0x0582`–`0x0583` | `0xA0000B04`–`0xA0000B05` | 0-15 | RW | Period of PWM channel 0. Set to four times the input frame rate once a signal is found; probably a timing signal for the LED drivers. | Inferred | **hardware**, picture |
| `0x0584`–`0x058F`<br>`0x0594`–`0x05AD`<br>`0x05AF`–`0x05B7` | `0xA0000B08`–`0xA0000B1D`<br>`0xA0000B28`–`0xA0000B59`<br>`0xA0000B5D`–`0xA0000B6D` |   | RW | PWM channels 1 to 9, handled like channel 0 and the fan channel 8. | Inferred | **hardware** |
| `0x0590` | `0xA0000B20` | 0-7 | W | Duty (on time) of PWM channel 0. | Emulator | **hardware** |
| `0x0591` | `0xA0000B21` | 0-7 | W | Standby processor: brightness of the standby light, faded from a table by a timer. | Inferred | **hardware** |
| `0x0592`–`0x0593` | `0xA0000B24`–`0xA0000B25` | 0-15 | W | Period of PWM channel 8, which drives the fan at about 23 kHz. | Inferred | **hardware** |
| `0x05AE` | `0xA0000B5C` | 0-7 | W | Duty of PWM channel 8, the fan speed. The firmware uses only 75 % and 100 % (HDR with Smart HDR on). A lower value means less cooling. | Emulator | **hardware** |

## Voltage inputs (ADC)

Bank `0x003A`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x3A20`–`0x3A23` | `0xA0007440`–`0xA0007445` | 0-9 | R | Standby processor: the two voltage inputs that read the front buttons. Not a temperature. | Inferred | none known |
| `0x3A34`–`0x3A37` | `0xA0007468`–`0xA000746D` | 0-9 | R | Voltages that show whether two video inputs have a cable (5 V), read by both processors. Not a temperature. | Inferred | none known |
| `0x3A62` | `0xA00074C4` | 0-3 | RW | Standby processor: which pins are used as buttons and wake signals in standby. | Inferred | ? |
| `0x3A67` | `0xA00074CD` | 2-4 | RW | Set before each voltage reading (starts it). | Inferred | ? |

## PWM channels 10 to 15

Banks `0x103C`, `0x103D`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x103CC8`–`0x103CCD`<br>`0x103CCE`–`0x103CD3`<br>`0x103CD4`–`0x103CD9`<br>`0x103CDA`–`0x103CDF`<br>`0x103CE0`–`0x103CE5`<br>`0x103CE6`–`0x103CEB` | `0xA0207990`–`0xA0207999`<br>`0xA020799C`–`0xA02079A5`<br>`0xA02079A8`–`0xA02079B1`<br>`0xA02079B4`–`0xA02079BD`<br>`0xA02079C0`–`0xA02079C9`<br>`0xA02079CC`–`0xA02079D5` |   | RW | PWM channels 10 to 15, six bytes each from 0x103CC8: period from a 12 MHz clock, duty, and a control byte. | Inferred | **hardware** |
| `0x103D00`–`0x103D6A` | `0xA0207A00`–`0xA0207AD4` |   | RW | Continuation of the PWM 10 to 15 registers into the next bank. | Inferred | **hardware** |

## Looked at, not understood

The firmware's use of these was looked at, and what they do is still not known. Each line says only what was found, such as when the firmware touches them.

### Pins: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x0406` | `0xA000080C` |   | W | Standby processor: pad settings cleared when going to standby or off. | ? |
| `0x0407` | `0xA000080D` | 5-6 | RW | Pad (pin connection) setting, changed when sound is set up. | ? |
| `0x0416`–`0x0417` | `0xA000082C`–`0xA000082D` | 4-7,9,12-15 | RW | Pad settings changed when sound is set up; the second one also when the firmware recovers an HDMI receiver. | ? |
| `0x0426`–`0x0428` | `0xA000084C`–`0xA0000850` | 0,6 | RW | Pins set low and made outputs at start-up. | ? |
| `0x0438` | `0xA0000870` |   | R | Pins read while the firmware works out the colour format of a DisplayPort signal. | none known |
| `0x0440` | `0xA0000880` | 4 | W | Standby processor: output level of the button input pins; bit 4 is high in standby. | ? |
| `0x0441` | `0xA0000881` | 0-3 | RW | Pins set at start-up; the standby processor rewrites them by a wake-source setting. Not shown to switch a supply. | ? |
| `0x044C` | `0xA0000898` | 0,7 | RW | Pins set low at start-up and sound set-up, never changed again. | ? |
| `0x044D` | `0xA0000899` | 1 | RW | A pin set high at start-up and never changed. | ? |
| `0x044F` | `0xA000089D` | 1 | R | Input that decides how sound is routed, probably the headphone jack sensor. | none known |
| `0x0460` | `0xA00008C0` | 0-3 | RW | One bit for each DisplayPort input, set while that input is set up. | ? |
| `0x046A` | `0xA00008D4` | 6,7 | RW | Pad setting made when sound is set up. | ? |
| `0x0471` | `0xA00008E1` | 6 | RW | Pad setting made when sound is set up. | ? |

### Voltage inputs (ADC): not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x3A68`–`0x3A69` | `0xA00074D0`–`0xA00074D1` | 0-15 | RW | Standby processor: a setting written around standby and power-up. | ? |
