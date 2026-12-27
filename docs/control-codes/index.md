# Control codes

A computer can ask a monitor for its settings and change them over the video cable. The messages are called
[DDC/CI](../glossary.md), and each setting has a number, the **VCP code**: `10` is brightness, `60` the input. The numbers come
from a standard, MCCS. All codes and values here are hexadecimal unless a range says otherwise.

```mermaid
flowchart LR
    PC["Computer<br/>(ddcutil and others)"] -- "read code 10" --> MON["Monitor's program"]
    MON -- "75 of 100" --> PC
    PC -- "set code 10 to 50" --> MON
    MON --> S["Changes the picture<br/>and may save it"]
```

## One message, byte by byte

![The question for the brightness in 6 bytes, 6E 51 82 01 10 AC, and an answer of 75 of 100 in 11 bytes, 6E 88 02 00 10 00 00 64 00 4B 8B, with the meaning of each byte and how both checksums are formed](images/brightness-message.svg)

An invented example: the bytes are calculated, not recorded. You never write them by hand, because the usual programs do it. To
send this question to firmware in the emulator: `examples/ask-brightness/`.

## Monitors

<!-- begin generated: monitors -->

| Monitor | Firmware | Advertised | Answered in the emulator | Read on a monitor | Set on a monitor |
| --- | --- | --- | --- | --- | --- |
| [Dell UP2718Q](monitors/dell-up2718q.md) | M2T102 (stock) | 36 | 55 | 19 | 7 |
| [Cooler Master GP27U](monitors/cooler-master-gp27u.md) | 1.45 | 23 | 43 | 0 | 0 |
| [Dell UP3218K](monitors/dell-up3218k.md) | M2T204 | 31 | 55 | 0 | 0 |
| [Dough Spectrum One](monitors/dough-spectrum-one.md) | ES07D03 108 | 33 | 54 | 0 | 0 |
| [KTC M27P20P](monitors/ktc-m27p20p.md) | M2720 2.0.3A | 23 | 43 | 0 | 0 |
| [LG 28MQ780](monitors/lg-28mq780.md) | 3.03 | 23 | Not all asked | 0 | 0 |
| [Samsung Odyssey G5 (LC34G55T)](monitors/samsung-odyssey-g5.md) | 1012.1 | 24 | Not all asked | 0 | 0 |

<!-- end generated: monitors -->

### All codes at once

![Grid of 67 control codes on 7 monitors. 23 codes are in every monitor's own list, among them brightness, contrast, the gains, input and power mode. Another 15 standard codes are in no list but gave a value on all five monitors that were fully asked. The maker's codes from E0 up differ most: the Dell UP2718Q, Dell UP3218K and Dough share some, and single codes exist on one monitor only. LG 28MQ780 and Samsung are mostly marked as not checked](images/control-grid.svg)

* **The question marks are not a "no".** All 256 codes were asked on five monitors, in the emulator. On the LG none was asked and on the
  Samsung only two.
* **A code missing from the grid** gave no value on those five, and is in no list.
* **A value is not a meaning.** A program can answer a code and do nothing with it. What is known about each code is on the
  monitor's page.

Yours is not here? [Adding a monitor](adding-a-monitor.md) shows how to get its list, also without sending anything.

## Reading the tables

| Column | Meaning |
|---|---|
| Advertised | The code is in the list the monitor gives of itself. This proves nothing: a listed code may do nothing, and an unlisted one may work |
| Read | A request for the value gets a real answer |
| Set | A change does something |
| Seen | Tried on a real monitor |
| Emulator | The monitor's own program was run in the [emulator](../tools/emulator.md) |
| Code | Only read in the program |
| Nothing happens | It was tried in the emulator without an effect of its own. The monitor may still save its settings |
| ? | Not checked |
| Care | Loses settings, or can leave the monitor not answering |

## Codes that mean the same on most monitors

These are the ones programs rely on. The *values* can still differ: read the current value before you set one.

<!-- begin generated: same -->

| Code | What it is | Advertised by the monitors here |
| --- | --- | --- |
| `10` | Brightness | 7 of 7 |
| `12` | Contrast | 7 of 7 |
| `14` | Colour preset | 7 of 7 |
| `16` | Red gain | 7 of 7 |
| `18` | Green gain | 7 of 7 |
| `1A` | Blue gain | 7 of 7 |
| `60` | Input | 7 of 7 |
| `62` | Volume | 1 of 7 |
| `D6` | Power mode | 7 of 7 |

<!-- end generated: same -->

* **Brightness and contrast** are nearly always 0 to 100. The answer includes the maximum.
* **Inputs** (`60`): the standard gives `0F` and `10` to DisplayPort and `11` and `12` to HDMI. Some monitors list values that do
  nothing.
* **Colour presets** (`14`) have standard numbers, but what "6500 K" looks like is up to the monitor.
* **`E0` to `FF`** belong to the maker. Never carry their meaning over from one monitor to another.

## Reading is safer than setting, not harmless

| Do | Why |
|---|---|
| Begin with reading `10` | Every monitor tried here answers it, or answers nothing |
| Write down a value before you change it | There is no undo |
| Use a normal program, and one at a time | It builds the message and its checksum correctly. The programs here do [not check it](../dell-up2718q/control.md#why-care-is-needed) |
| Set only codes whose effect you can look up | Factory resets are ordinary codes: `04` needs no confirmation |
| **Never** try all codes, or all values, to see what happens | Some save, some switch the monitor off, and one on the Dell leaves [wrong colours after a restart](monitors/dell-up2718q.md#do-not-send) |
| **Never** send a maker's factory messages | They are separate from the codes. Some of them write to the chip or erase flash, and a "read" can be a write |

The pages name harmful messages so that you can avoid them. They do not give them in a form you could paste.

Faults found in how these firmwares handle messages, and the tool that looks for them: [Control message check](../tools/ddc-check.md#faults-found).
