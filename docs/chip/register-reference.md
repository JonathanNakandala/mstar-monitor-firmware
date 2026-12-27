# Register reference

Look up a [register](../glossary.md) seen in a listing or a trace: what it does, which bits matter, and how sure that is. It covers the Dell UP2718Q's main processor, with some notes from its standby processor. How addresses work: [Registers](registers.md).

> [!WARNING]
> **Knowing a register does not make it safe to write.** Some writes can damage hardware (the panel's power and clock,
> the LEDs, the fan), erase the flash chip or stop the monitor until mains power is removed. Never write a register on a
> real monitor because it is listed here. Reading a wrong address can also
> [hang the monitor](registers.md#registers-that-are-dangerous-to-read).

## Looking up an address

1. Take the address, such as `0xA0205E94`, and subtract `0xA0000000`. If the result is odd, add 1. Halve it: here `0x102F4A`, the register number.
2. The top part is the bank (`0x102F`), the last two digits the byte offset (`4A`). Find the bank in [the table below](#where-to-look).
3. Banks `0x102F` and `0x102B` show one page at a time, a sub-bank. The address alone does not say which: look for the last write to offset 0 before the access. Sub-banks `80` and above, and bank `0x102B`, are [copies for the second window](registers.md#sub-banks): a register there means what the same offset means in bank `0x102F`, sub-bank minus `80`.

A listing made by a tool may show the register number (`0x102F4A`) in place of the address: firmware code passes that number to its read and write functions. In a traced write of two or four bytes, each byte is a register of its own here.

Meanings of each instruction that touches these: [Instruction reference](instruction-reference.md).

## The columns

| Column | Meaning |
|---|---|
| Register | Register number, or sub-bank and offset for the scaler. A run of registers, or the same thing in several places, shares one line |
| Address | The main processor's address |
| Bits | The bits the meaning is about, counted from bit 0 of the first register of a run. Empty: not split into bits |
| R/W | Whether the firmware reads (R) or writes (W) it. Not what the hardware allows |
| A wrong write can harm | **hardware** (panel, LEDs, fan, supplies, clocks), **data** (flash, settings memory, memory in use), **hang**, picture, none known, or ? for unknown. A guide, not a safety rating |

## How sure

| Word | Meaning | Lines |
| --- | --- | --- |
| Seen | Measured on the monitor. No line here yet: no register was read or written by hand on a monitor. Some blocks were [changed on the monitor through their data](registers.md#how-much-is-understood) | 0 |
| Code | The way the Dell's firmware uses the register shows what it is | 25 |
| Emulator | The firmware was seen doing it in this project's emulator. Not a test of the chip | 42 |
| Inferred | Fits what the firmware does, without proof. Many of these, above all for the video scaler and the 2D engine, were first found in driver code for a different MStar chip and then matched to this firmware | 364 |
| Inferred (driver code) | Driver code for a different MStar chip uses the same place; this firmware shows little more than that it writes or reads it | 18 |
| Not understood | Looked at; meaning unknown | 124 |

## Where to look

One register is one byte. The counts are of registers that have a line of their own or in a run; for the scaler, each sub-bank's registers count apart. Some lines cover a whole group of registers with one meaning. Unused copies belong to ports the monitor does not have.

| Page | Banks | With a meaning | Looked at, not understood | Unused copies |
| --- | --- | --- | --- | --- |
| [Pins, fans, buttons and lights](register-reference/pins.md) | `0004`, `0005`, `003A`, `103C`, `103D` | 230 | 18 | 0 |
| [Start-up, flash, timers, clocks and memory](register-reference/system.md) | `0003`, `0008`, `0009`, `000D`, `000E`, `0010`, `002B`, `002C`, `1009`, `100F`, `1018`, `1019`, `101E`, `101F`, `1220`, `1221`, `1222`, `1223`, `1225`, `1226`, `1228`, `122A`, `122B`, `122D` | 169 | 299 | 0 |
| [Inputs: DisplayPort, HDMI, control messages and capture](register-reference/inputs.md) | `0011`, `0012`, `0013`, `0014`, `0017`, `0018`, `0019`, `001A`, `001B`, `001C`, `0028`, `002F`, `0031`, `0035`, `003E`, `003F`, `1021`, `1025`, `1302`, `1303`, `1305`, `1306`, `130B`, `130D`, `130E`, `1310`, `1312`, `1603`, `1604`, `1608`, `160D`, `160E`, `1610`, `1612`, `1613`, `1615`, `1617`, `161C`, `161E`, `161F`, `1628`, `1629`, `1630`, `1704`, `1705`, `1706`, `1708`, `1710`, `1713`, `1732`, `1733`, `1734`, `1736`, `1739`, `173B` | 395 | 113 | 3,840 |
| [Video scaler and picture processing](register-reference/scaler.md) | `102B`, `102F`, `1318`, `131A`, `137A` | 768 | 21 | 0 |
| [Backlight: local dimming and the LED link](register-reference/backlight.md) | `0033`, `1010`, `1011`, `102F` | 150 | 37 | 0 |
| [Menu drawing and graphics layers](register-reference/drawing.md) | `1028`, `1029`, `1202`, `1203`, `1204`, `1205`, `1207`, `1208`, `1209`, `120A`, `120B`, `120C`, `120D`, `120F` | 517 | 38 | 0 |
| [Panel output and sound](register-reference/output.md) | `1106`, `1115`, `1116`, `1117`, `111A`, `111C`, `111E`, `1120`, `1122`, `112A`, `112B`, `112C`, `112D`, `112E`, `1130`, `1140`, `1403` | 353 | 166 | 1,847 |
| **All** |   | **2,582** | **692** | **5,687** |

## What is not listed

* **Registers known only by their block.** A [count of the registers the firmware could touch](registers.md#how-much-is-understood) found about 7,700 of these, mostly in the video scaler. For the scaler, [a table says what each sub-bank is for](register-reference/scaler.md#the-scalers-sub-banks). That count and the ones above do not add up to one total: they were made differently.
* **Protected, not described:** copy protection, the secure processor and keys. Banks `0x1033`, `0x103A`, `0x1702`, `0x170D`, `0x1712`, `0x1715`, `0x1718`, `0x171A`, `0x171B`, `0x171D`, `0x1730`, `0x1738`, `0x173A`, `0x173F`, and the registers `0x100544`, `0x10054C` and `0x100E80`.
* **The processor's own registers** are not hardware registers in this sense and are not here.
* **Other monitors.** A bank that another monitor's firmware uses need not mean the same there, register by register.

The data is one file, `scripts/register_meanings.tsv`; the pages are written from it by `scripts/gen_register_reference.py`.
