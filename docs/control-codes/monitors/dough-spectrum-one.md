# Control codes: Dough Spectrum One

<!-- Generated from docs/control-codes/data/dough-spectrum-one.toml by scripts/gen_control_codes.py: do not edit by hand. -->

DDC/CI control codes (VCP codes) of the [Dough Spectrum One](../../monitors/dough-spectrum-one.md) monitor, firmware ES07D03 108. It advertises 33 codes and answers 54, so 21 are not in its own list.

What the columns mean, and which reads are safe: [Control codes](../index.md).

## Do not send

| What | Why | How it is known |
| --- | --- | --- |
| Messages that start with `CC`, above all sub-commands `A7`, `F2` to `F7`, `FA` and `FB` | They write any register, erase and program the flash, or restart the monitor. The same numbers mean other things on a Dell | Code |
| `D6` (power mode), to switch the monitor to standby | In ES07D03 Beta 03 the buttons do nothing afterwards. An owner reports that this stays after a power cut ([their patches](../../other-work/dough-es07d03.md)); that part was not tried here | Emulator |

This is not a complete list of harmful messages.

## Standard codes

| Code | Name | Advertised | Read | Set | Values | Good to know |
| --- | --- | --- | --- | --- | --- | --- |
| `02` | Not known | Yes | Yes, emulator | ? |   |   |
| `04` | Not known | Yes | Yes, emulator | ? |   | Care. Loses all settings |
| `05` | Not known | Yes | Yes, emulator | ? |   | Care. Loses the brightness and contrast settings |
| `06` | Not known |   | Yes, emulator | ? |   |   |
| `08` | Not known | Yes | Yes, emulator | ? |   | Care. Loses the colour settings |
| `0B` | Not known |   | Yes, emulator | ? |   |   |
| `0C` | Not known |   | Yes, emulator | ? |   |   |
| `0E` | Not known |   | Yes, emulator | ? |   |   |
| `10` | Not known | Yes | Yes, emulator | Yes, emulator |   |   |
| `12` | Not known | Yes | Yes, emulator | Yes, emulator |   |   |
| `14` | Not known | Yes | Yes, emulator | Yes, emulator |   |   |
| `16` | Not known | Yes | Yes, emulator | Yes, emulator |   |   |
| `18` | Not known | Yes | Yes, emulator | Yes, emulator |   |   |
| `1A` | Not known | Yes | Yes, emulator | Yes, emulator |   |   |
| `1E` | Not known |   | Yes, emulator | ? |   |   |
| `20` | Not known |   | Yes, emulator | ? |   |   |
| `30` | Not known |   | Yes, emulator | ? |   |   |
| `3E` | Not known |   | Yes, emulator | ? |   |   |
| `52` | Not known | Yes | Yes, emulator | ? |   |   |
| `60` | Not known | Yes | Yes, emulator | ? |   |   |
| `62` | Not known | Yes | Yes, emulator | Yes, emulator |   |   |
| `68` | Not known |   | Yes, emulator | ? |   |   |
| `6C` | Not known |   | Yes, emulator | ? |   |   |
| `6E` | Not known |   | Yes, emulator | ? |   |   |
| `70` | Not known |   | Yes, emulator | ? |   |   |
| `A8` | Not known |   | Yes, emulator | ? |   |   |
| `AA` | Not known | Yes | Yes, emulator | ? |   |   |
| `AC` | Not known | Yes | Yes, emulator | ? |   |   |
| `AE` | Not known | Yes | Yes, emulator | ? |   |   |
| `B2` | Not known | Yes | Yes, emulator | ? |   |   |
| `B4` | Not known |   | Yes, emulator | ? |   |   |
| `B6` | Not known | Yes | Yes, emulator | ? |   |   |
| `C0` | Not known |   | Yes, emulator | ? |   |   |
| `C6` | Not known | Yes | Yes, emulator | ? |   |   |
| `C8` | Not known | Yes | Yes, emulator | ? |   |   |
| `C9` | Not known | Yes | Yes, emulator | ? |   |   |
| `CA` | Not known |   | Yes, emulator | ? |   |   |
| `D6` | Not known | Yes | Yes, emulator | Yes, emulator |   | **Do not send**. It can lock the menu for good, see above |
| `DC` | Not known | Yes | Yes, emulator | Yes, emulator |   |   |
| `DF` | Not known | Yes | Yes, emulator | ? |   |   |

## The maker's own codes

`E0` and above are free for each maker: the same number can mean something else elsewhere.

| Code | Name | Advertised | Read | Set | Values | Good to know |
| --- | --- | --- | --- | --- | --- | --- |
| `E0` | Not known | Yes | Yes, emulator | ? |   |   |
| `E1` | Not known | Yes | Yes, emulator | ? |   |   |
| `E2` | Not known | Yes | Yes, emulator | ? |   |   |
| `E3` | Not known |   | Yes, emulator | ? |   |   |
| `E4` | Not known | Yes | Yes, emulator | ? |   |   |
| `E5` | Not known | Yes | Yes, emulator | ? |   |   |
| `E6` | Not known |   | Yes, emulator | ? |   |   |
| `E7` | Not known | Yes | Yes, emulator | ? |   |   |
| `E8` | Not known | Yes | Yes, emulator | ? |   |   |
| `E9` | Not known | Yes | Yes, emulator | ? |   |   |
| `ED` | Not known |   | Yes, emulator | ? |   |   |
| `FA` | Not known |   | Yes, emulator | ? |   |   |
| `FD` | Not known | Yes | Yes, emulator | ? |   |   |
| `FF` | Not known |   | Yes, emulator | ? |   |   |

## Notes

* Its list of supported codes is badly formed (the maker's word is joined to the next tag), so strict programs may not read it.
* Set was tried with ES07D03 Beta 02 and Beta 03: the codes marked so take a value and give it back. The four inputs of `60` were not taken, as no source was connected. For all the others it was not tried.
* All 13 firmware versions read here answer for brightness, contrast, input and the list of codes. Only version 108 was asked for every code.

## Its own list

The codes in the monitor's capability reply. A value in brackets is one it says it accepts.

```text
cmds(01 02 03 07 0C E3 F3)
vcp(02 04 05 08 10 12 14(05 08 0B 0C) 16 18 1A 52 60(11 12 0F 10) 62 AA(01 02) AC AE B2 B6 C6 C8 C9 D6(01 04 05) DC(00 02 03 05) DF FD E0 E1 E2 E4 E5 E7 E8 E9)
```

## Where this comes from

* Advertised: the list in the firmware file (`mstarfw matrix --only vcp`).
* Read, emulator: all 256 codes asked, with empty settings.
* Where the program handles messages: [dough_es07d03_firmware](https://github.com/niklas389/dough_es07d03_firmware) published two addresses for ES07D03 Beta 03. The others were read in each version's own code here.
* No message was sent to a real monitor of this model by this project.
