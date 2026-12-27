# Control codes: Dell UP2718Q

<!-- Generated from docs/control-codes/data/dell-up2718q.toml by scripts/gen_control_codes.py: do not edit by hand. -->

DDC/CI control codes (VCP codes) of the [Dell UP2718Q](../../dell-up2718q/index.md) monitor, firmware M2T102 (stock). It advertises 36 codes and answers 55, so 19 are not in its own list. The guide to using these, and why care is needed, is [Control from a computer](../../dell-up2718q/control.md).

What the columns mean, and which reads are safe: [Control codes](../index.md).

## Do not send

| What | Why | How it is known |
| --- | --- | --- |
| Code `0C` with a value above 2 | Stray memory becomes the colour gains and is saved: wrong colours, also after a power cycle. Choosing a preset in the menu repairs it | Emulator |
| Factory message `CC`, sub-command `D0` | Can drive the backlight zones past the limit that stock keeps to | Code |
| All other `CC` messages | Among them: brightness without a range check, writing any register of the chip, and commands that save even without data | Emulator |
| Factory messages `C0`, `C6` and `C8` | They write settings memory, factory levels and the monitor's description of itself (EDID) | Code |
| Calibration messages (first byte `F0` or `F1`, not the code `F0` above) | Pairs that differ by one digit: one writes, one reads. Some that look like reads save or change tables | Code |

This is not a complete list of harmful messages.

## Standard codes

| Code | Name | Advertised | Read | Set | Values | Good to know |
| --- | --- | --- | --- | --- | --- | --- |
| `02` | New control value (something changed) | Yes | Yes, emulator | Nothing happens |   |   |
| `04` | Factory reset | Yes | Yes, emulator | Yes, emulator | Any value but 0 | Care. Loses all settings and erases the CAL1 and CAL2 calibrations |
| `05` | Reset brightness and contrast | Yes | Yes, emulator | Yes, emulator |   | Care. Brightness and contrast go back to 75 |
| `06` | Reset picture position and size |   | Yes, emulator | Nothing happens |   |   |
| `08` | Reset colour | Yes | Yes, emulator | Yes, emulator |   | Care. Colour settings are lost |
| `0B` | Colour temperature step |   | Yes, emulator | ? |   |   |
| `0C` | Colour temperature request |   | Yes, emulator | Yes, emulator |   | **Do not send**. Above 2, wrong colours are saved: [Do not send](#do-not-send) |
| `0E` | Analogue clock |   | Yes, emulator | Nothing happens |   |   |
| `10` | Brightness | Yes | Yes, seen | Yes, seen | 0 to 100 | 101 to 255 count as 100. From 256 on only the low byte counts: 256 sets 0, 300 sets 44. No effect on the picture in HDR |
| `12` | Contrast | Yes | Yes, seen | Yes, seen | 25 to 100 | Below 25 counts as 25, 101 to 255 are ignored. From 256 on only the low byte counts: 256 sets 25, 300 sets 44. Still acts in HDR |
| `14` | Colour preset | Yes | Yes, seen | Yes, seen | [See below](#values-of-14) | Other values are ignored |
| `16` | Red gain | Yes | Yes, seen | Yes, seen | 0 to 100 | Switches the preset to Custom Color. Low values read back as 30 |
| `18` | Green gain | Yes | Yes, seen | Yes, emulator | 0 to 100 | As `16` |
| `1A` | Blue gain | Yes | Yes, seen | Yes, emulator | 0 to 100 | As `16` |
| `1E` | Automatic setup (analogue) |   | Yes, emulator | Nothing happens |   |   |
| `20` | Horizontal position |   | Yes, emulator | Nothing happens |   |   |
| `30` | Vertical position |   | Yes, emulator | Nothing happens |   |   |
| `3E` | Analogue clock phase |   | Yes, emulator | Nothing happens |   |   |
| `52` | Which control changed | Yes | Yes, emulator | ? |   |   |
| `60` | Input | Yes | Yes, seen | Yes, emulator | [See below](#values-of-60) | Care. On an input without a signal the monitor goes to standby, where it may not answer. Use the low byte of the answer: the high byte is always `0F` |
| `62` | Volume |   | Yes, emulator | Nothing happens |   |   |
| `6C` | Red black level |   | Yes, seen | Yes, emulator | 0 to 100, 50 is neutral |   |
| `6E` | Green black level |   | Yes, seen | Yes, emulator | 0 to 100, 50 is neutral |   |
| `70` | Blue black level |   | Yes, seen | Yes, emulator | 0 to 100, 50 is neutral |   |
| `A8` | Not known |   | Yes, emulator | ? |   |   |
| `AA` | Screen orientation | Yes | Yes, emulator | ? |   |   |
| `AC` | Horizontal frequency | Yes | Yes, emulator | ? |   |   |
| `AE` | Vertical frequency | Yes | Yes, emulator | ? |   |   |
| `B2` | Sub-pixel layout | Yes | Yes, emulator | ? |   |   |
| `B4` | Source timing mode |   | Yes, emulator | ? |   |   |
| `B6` | Panel type | Yes | Yes, emulator | ? |   |   |
| `C0` | Hours used |   | Yes, seen | ? |   | 16 bits, so it starts again at 0 after 65,535 hours |
| `C6` | Application enable key | Yes | Yes, emulator | ? |   |   |
| `C8` | Scaler type | Yes | Yes, emulator | ? |   |   |
| `C9` | Firmware version | Yes | Yes, seen | ? |   |   |
| `CA` | Menu and button lock |   | Yes, emulator | Yes, emulator | [See below](#values-of-ca) | Care. Locks or unlocks the menu |
| `D6` | Power mode | Yes | Yes, emulator | Yes, emulator | [See below](#values-of-d6) | Care. The monitor may stop answering: plan to wake it with the button. Acts only from the input that is on screen |
| `DC` | Picture mode | Yes | Yes, seen | Yes, seen | [See below](#values-of-dc) | Reads 0 in every other preset |
| `DF` | MCCS version | Yes | Yes, emulator | ? |   |   |

## The maker's own codes

`E0` and above are free for each maker: the same number can mean something else elsewhere.

| Code | Name | Advertised | Read | Set | Values | Good to know |
| --- | --- | --- | --- | --- | --- | --- |
| `E0` | A backlight condition, not settled | Yes | Yes, seen | Yes, emulator |   | Care. Only 1 acts, and only from the input on screen. What it is for is not known |
| `E1` | A power mode | Yes | Yes, emulator | Yes, emulator |   | Care. Acts only from the input on screen. What it is for is not known |
| `E2` | Preset in use, all presets | Yes | Yes, seen | No | [See below](#values-of-e2) | Read only: no code for a set was found |
| `E3` | Not known |   | Yes, emulator | ? |   |   |
| `E4` | Uniformity compensation | Yes | Yes, seen | Yes, emulator | [See below](#values-of-e4) |   |
| `E5` | Swap the two pictures (PIP, PBP) | Yes | Yes, emulator | Yes, emulator |   | Care. Acts even when there is only one picture, and saves only part of the change |
| `E7` | Which USB port follows which input | Yes | Yes, emulator | Yes, emulator | Low byte for one USB port, high byte for the other: input numbers as in `60` | USB devices are connected again. In the plain custom menu this code is [used for something else](../../dell-up2718q/control.md#with-the-custom-firmware) |
| `E8` | Input of the second picture | Yes | Yes, emulator | No |   | Read only: no code for a set was found |
| `E9` | PIP and PBP | Yes | Yes, seen | Yes, emulator | [See below](#values-of-e9) |   |
| `EA` | Smart HDR | Yes | Yes, seen | Yes, seen | [See below](#values-of-ea) | Care. All inputs are disconnected and connected again, and DisplayPort is set to version 1.2 |
| `F0` | Preset by colour space | Yes | Yes, seen | Yes, seen | [See below](#values-of-f0) | Reads only 02, 05, 06 or 0C, and 0 in any other preset. `E2` tells them all apart |
| `F1` | Not known | Yes | Yes, emulator | ? |   |   |
| `F2` | Not known; `40` while Smart HDR is on | Yes | Yes, emulator | ? |   |   |
| `F4` | Save settings |   | No | Yes, emulator | Any value but 0 | Not needed: every set is saved |
| `FA` | Not known |   | Yes, emulator | ? |   |   |
| `FD` | Not known | Yes | Yes, emulator | ? |   |   |
| `FF` | Not known |   | Yes, emulator | ? |   |   |

## Values

### Values of 14

| Value | Colour preset |
| --- | --- |
| `01` | sRGB |
| `04` | 5000 K |
| `05` | 6500 K |
| `06` | 7500 K |
| `08` | 9300 K |
| `09` | 10000 K |
| `0B` | 5700 K |
| `0C` | Custom Color |

### Values of 60

| Value | Input |
| --- | --- |
| `0F` | DisplayPort |
| `10` | mini DisplayPort |
| `11` | HDMI 1 |
| `12` | HDMI 2 |

### Values of CA

| Value | Menu and button lock |
| --- | --- |
| `01` | Locked |
| `02` | Not locked |

### Values of D6

| Value | Power mode |
| --- | --- |
| `01` | On |
| `04` | Standby |
| `05` | Off |

### Values of DC

| Value | Picture mode |
| --- | --- |
| `00` | Standard |
| `03` | Movie |
| `05` | Game |

### Values of E2

| Value | Preset in use, all presets |
| --- | --- |
| `00` | Standard |
| `02` | Movie |
| `04` | Game |
| `07` | Adobe RGB |
| `0A` | CAL1 |
| `0B` | sRGB |
| `0C` | 5000 K |
| `0D` | 5700 K |
| `0F` | 6500 K |
| `10` | 7500 K |
| `11` | 9300 K |
| `13` | 10000 K |
| `14` | Custom Color |
| `15` | CAL2 |
| `1A` | REC709 |
| `1B` | DCI-P3 |
| `1C` | REC2020 |
| `1D` | ComfortView |

### Values of E4

| Value | Uniformity compensation |
| --- | --- |
| `00` | Off |
| `01` | On |

### Values of E9

| Value | PIP and PBP |
| --- | --- |
| `00` | Off |
| `21` | PIP, small |
| `22` | PIP, large |
| `24` | PBP |

### Values of EA

| Value | Smart HDR |
| --- | --- |
| `FE00` | Off |
| `FE01` | On |

### Values of F0

| Value | Preset by colour space |
| --- | --- |
| `02` | Adobe RGB |
| `05` | CAL1 |
| `06` | CAL2 |
| `09` | REC709 |
| `0A` | DCI-P3 |
| `0B` | REC2020 |
| `0C` | ComfortView |

## Notes

* **Every "set" is followed by a save** of the settings, 1 to 3 seconds later, even for a code that does nothing.
* **Reading again and again puts that save off** (code only). Stop reading for a few seconds before you switch the monitor off.
* **A code the monitor does not know** is answered with result 1 and a maximum of 65535. That is not a value.
* **Setting brightness-related codes in HDR:** contrast, a gain or the preset sent while HDR is showing dims HDR to about 73 % until Smart HDR is turned off and on (seen).

## Its own list

The codes in the monitor's capability reply. A value in brackets is one it says it accepts.

```text
cmds(01 02 03 07 0C E3 F3)
vcp(02 04 05 08 10 12 14(01 04 05 06 08 09 0B 0C) 16 18 1A 52 60(11 12 0F 10) AA(01 02) AC AE B2 B6 C6 C8 C9 D6(01 04 05) DC(00 03 05) DF E0 E1 E2(00 02 04 07 0B 0C 0D 0F 10 11 13 14 1A 1B 1C 1D 0A 15) E4 E5 E7 E8 E9(00 21 22 24) EA F0(00 02 05 06 09 0A 0B 0C) F1 F2 FD)
```

## Where this comes from

* Read, emulator: all 256 codes asked in one run with default settings and no source.
* Set, emulator: single messages, then a look at what changed in memory, registers and settings.
* Monitor: only the codes marked so, on one unit.
