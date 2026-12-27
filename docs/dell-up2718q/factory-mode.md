# Factory mode

Dell's service state for the production line and repair. It opens a hidden menu, lets a computer read and write the
[EEPROM](eeprom.md), and starts test pictures. It is not a set of extra features.

> [!WARNING]
> **Leave it alone unless you need a backup.** The factory menu writes your unit's calibration at every key press. There is no
> undo, and [no copy exists elsewhere](eeprom.md). Its first row clears your settings with one press and asks nothing.

| Mark | Meaning |
|---|---|
| Seen | On the one test monitor |
| Emulator | Dell's firmware running in the [emulator](../tools/emulator.md) |
| Code | Read in the firmware, not run |

**On the monitor, factory mode has been switched on and off by a computer, and the EEPROM read. The factory menu was never opened
there**, so everything about it comes from the emulator.

## Getting in and out

| | How | How it is known |
|---|---|---|
| In, from a computer | One message over USB. No password | Seen |
| In, with the buttons | Switch off with the power button, hold buttons 1 and 2 (the top two) and press power | Emulator, in two halves that were not run together |
| Out, from a computer | The matching message | Seen |
| Out, with the power button | One press ends it | Emulator |
| Out, by a Factory Reset | It also resets your settings and, on stock, erases CAL1 and CAL2 | Emulator |
| **Not** out: pulling the mains plug | The mode is stored, and is still on afterwards | Emulator |

How to tell it is on: the fan runs, and stops when you leave (seen); the Others page shows red version lines, there is no start-up logo and the menu does
not close by itself (emulator).

The messages are not spelled out here. Their neighbours, one digit away, write calibration and settings: see
[why care is needed](control.md#why-care-is-needed).

## What entering changes

Switching it on by message changes your settings at once, and leaving does not put them back:

| Setting | After entering | How it is known |
|---|---|---|
| Smart HDR | Off | Seen: of the values read before and after, the only one that differed |
| Input Auto Select | Off | Emulator |
| Uniformity Compensation | Off | Emulator |

**To put them back:** note the three settings, the preset and PIP/PBP before you start. After leaving, turn PIP/PBP off, then set
Auto Select, Smart HDR and Uniformity Compensation, then PIP/PBP again, and switch the mains off and on. In the emulator that
left no stored byte different, from 11 starting states. CAL1, CAL2, Custom Color and a live HDR signal were not tried.

While it is on, changes in the normal menu are not stored (emulator).

A backup once stopped with "not in factory mode" when the computer blanked its picture (seen; the cause is not proven).

## What is in the factory menu

It opens with button 1 while a picture is on screen. Buttons 2 and 3 change the value under the cursor by one, **and each press is
stored** (emulator).

| Row | What it does | Can it be undone? |
|---|---|---|
| **Clear User Area** | Resets your settings and erases CAL1 and CAL2. The cursor starts here, and one press of button 4 does it, with no question. Factory mode is off after the next start | Settings by hand; CAL1 and CAL2 not |
| Reset Timer | Sets the [time on](eeprom.md#time-on) to 0 | No |
| Color Temp. 10000, 9300, 7500, 6500, 5700, 5000 K | Red, green and blue level of each white | Only by typing back values you wrote down |
| CFView, and its brightness | White and brightness of ComfortView | The same |
| Sub-B, DCIP3-B, REC709-B, UC-B | Brightness levels: normal, DCI-P3, REC2020 and REC709, with Uniformity Compensation | The same |
| Max_PWM | Highest backlight level at Brightness 100 | The same. **Do not raise it**: [nothing is known about what the LEDs can take](../chip/backlight.md#limits-and-heat) |
| Burnin | Allows the endless colour cycle, below | Switch it off again |
| EEPROMWP | Seems to drive the EEPROM's write protection | Not known |
| Reset BID | Sets the count of self-tests to 0. The emulator stops there, so the rest is not known | No |
| BID, Time, Serial Number | Information | |
| Exit | Closes the menu | |

* A normal Factory Reset does **not** bring the calibration rows back (emulator).
* Moving the cursor shows other colours and brightness as a preview. In the later and more careful of two studies nothing was
  stored by that.
* Button 5 closes the menu only from the first two rows. Elsewhere use Exit or the power button.
* **The menu shows the serial number.** Do not publish a photo of it.

## Test states

| State | How it starts | How it ends | Needs factory mode |
|---|---|---|---|
| Self-test: grey, red, green, blue, black, white, text | No cable in any input, button 1 held (about 5 seconds, from the code) | Seventh press of button 1, or power | No, it is meant for users |
| Colour cycle ("burn-in"): nine colours, endless | Factory mode, and no cable in any input | Any button, or a signal. Factory mode stays on | Yes |
| Button test | A message | Not settled | Yes |
| White window | A message | Another message, or the mains. **No button ends it** | No |
| Zone test | A message, with no signal | Another message, or the mains. **No button ends it, nor does a returning signal** | No |

All from the emulator. LCD Conditioning and the menu lock are normal functions: see the [menu map](menu-map.md#others).

The colour cycle is easy to start by accident: leave the monitor in factory mode and pull the cables. A cable that is plugged in
but silent leads to standby instead.

## What must not be sent

| Kind of message | Why | How it is known |
|---|---|---|
| Write to the EEPROM | Neither address nor checksum is checked. Can destroy calibration, or [stop the monitor starting](eeprom.md#picture-settings) | Code, emulator |
| Set a factory level | Stored at once, no undo. Some save even without data | Emulator |
| Factory restore | Works **without** factory mode; clears the time on and erases CAL1 and CAL2 | Code |
| Zone test | Drives zones at full level past the firmware's power limit | Emulator |
| Write to a register | Can stop the monitor, or worse | Code |

These have no place in a script or a "try all codes" tool. The Custom menu never uses factory mode; its
[test patterns](custom-firmware.md#test-patterns) end on a key press or after a minute.

## Is there a good reason to use it?

One: reading the [EEPROM for a backup](eeprom.md#backing-it-up) before a first flash, which [Making flashing safe](../recovery.md)
recommends. Enter by message, read, leave, put the settings back, and never open the menu.
