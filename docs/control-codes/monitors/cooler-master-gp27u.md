# Control codes: Cooler Master GP27U

<!-- Generated from docs/control-codes/data/cooler-master-gp27u.toml by scripts/gen_control_codes.py: do not edit by hand. -->

DDC/CI control codes (VCP codes) of the [Cooler Master GP27U](../../monitors/cooler-master-gp27u.md) monitor, firmware 1.45. It advertises 23 codes and answers 43, so 20 are not in its own list.

What the columns mean, and which reads are safe: [Control codes](../index.md).

## Do not send

| What | Why | How it is known |
| --- | --- | --- |
| Messages that start with `CC`, above all sub-commands `A7`, `F2` to `F7`, `FA` and `FB` | They write any register, erase and program the flash, or restart the monitor. The same numbers mean other things on a Dell | Code |

This is not a complete list of harmful messages.

## Standard codes

| Code | Name | Advertised | Read | Set | Values | Good to know |
| --- | --- | --- | --- | --- | --- | --- |
| `02` | New control value (something changed) | Yes | Yes, emulator | ? |   |   |
| `04` | Factory reset | Yes | Yes, emulator | ? |   | Care. Loses all settings |
| `05` | Reset brightness and contrast | Yes | Yes, emulator | ? |   | Care. Loses the brightness and contrast settings |
| `06` | Reset picture position and size |   | Yes, emulator | ? |   |   |
| `08` | Reset colour | Yes | Yes, emulator | ? |   | Care. Loses the colour settings |
| `0B` | Colour temperature step |   | Yes, emulator | ? |   |   |
| `0C` | Colour temperature request |   | Yes, emulator | ? |   |   |
| `0E` | Analogue clock |   | Yes, emulator | ? |   |   |
| `10` | Brightness | Yes | Yes, emulator | Yes, emulator |   | Reads back one lower than it was set (emulator) |
| `12` | Contrast | Yes | Yes, emulator | ? |   |   |
| `14` | Colour preset | Yes | Yes, emulator | ? |   |   |
| `16` | Red gain | Yes | Yes, emulator | ? |   |   |
| `18` | Green gain | Yes | Yes, emulator | ? |   |   |
| `1A` | Blue gain | Yes | Yes, emulator | ? |   |   |
| `1E` | Automatic setup (analogue) |   | Yes, emulator | ? |   |   |
| `20` | Horizontal position |   | Yes, emulator | ? |   |   |
| `30` | Vertical position |   | Yes, emulator | ? |   |   |
| `3E` | Analogue clock phase |   | Yes, emulator | ? |   |   |
| `52` | Which control changed | Yes | Yes, emulator | ? |   |   |
| `60` | Input | Yes | Yes, emulator | ? |   |   |
| `68` | Not known |   | Yes, emulator | ? |   |   |
| `6C` | Red black level |   | Yes, emulator | ? |   |   |
| `6E` | Green black level |   | Yes, emulator | ? |   |   |
| `70` | Blue black level |   | Yes, emulator | ? |   |   |
| `A8` | Not known |   | Yes, emulator | ? |   |   |
| `AC` | Horizontal frequency | Yes | Yes, emulator | ? |   |   |
| `AE` | Vertical frequency | Yes | Yes, emulator | ? |   |   |
| `B2` | Sub-pixel layout | Yes | Yes, emulator | ? |   |   |
| `B4` | Source timing mode |   | Yes, emulator | ? |   |   |
| `B6` | Panel type | Yes | Yes, emulator | ? |   |   |
| `C0` | Hours used |   | Yes, emulator | ? |   |   |
| `C6` | Application enable key | Yes | Yes, emulator | ? |   |   |
| `C8` | Scaler type | Yes | Yes, emulator | ? |   |   |
| `C9` | Firmware version | Yes | Yes, emulator | ? |   |   |
| `CA` | Menu and button lock |   | Yes, emulator | ? |   |   |
| `CC` | Menu language |   | Yes, emulator | ? |   |   |
| `D6` | Power mode | Yes | Yes, emulator | ? |   | Care. The monitor may stop answering |
| `DC` | Picture mode | Yes | Yes, emulator | ? |   |   |
| `DF` | MCCS version | Yes | Yes, emulator | ? |   |   |

## The maker's own codes

`E0` and above are free for each maker: the same number can mean something else elsewhere.

| Code | Name | Advertised | Read | Set | Values | Good to know |
| --- | --- | --- | --- | --- | --- | --- |
| `E3` | Not known |   | Yes, emulator | ? |   |   |
| `FA` | Not known |   | Yes, emulator | ? |   |   |
| `FD` | Not known | Yes | Yes, emulator | ? |   |   |
| `FF` | Not known |   | Yes, emulator | ? |   |   |

## Notes

* Its list of supported codes is badly formed (the maker's word is joined to the next tag), so strict programs may not read it.
* It answers the same codes as the KTC M27P20P. Which codes it accepts for setting was not listed, except brightness.

## Its own list

The codes in the monitor's capability reply. A value in brackets is one it says it accepts.

```text
cmds(01 02 03 07 0C E3 F3)
vcp(02 04 05 08 10 12 14(05 08 0B 0C) 16 18 1A 52 60(11 12 0F 10) AC AE B2 B6 C6 C8 C9 D6(01 04 05) DC(00 02 03 05) DF FD)
```

## Where this comes from

* Advertised: the list in the firmware file (`mstarfw matrix --only vcp`).
* Read, emulator: all 256 codes asked, with DisplayPort connected.
* No message was sent to a real monitor of this model by this project.
