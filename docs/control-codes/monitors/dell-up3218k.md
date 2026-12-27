# Control codes: Dell UP3218K

<!-- Generated from docs/control-codes/data/dell-up3218k.toml by scripts/gen_control_codes.py: do not edit by hand. -->

DDC/CI control codes (VCP codes) of the [Dell UP3218K](../../monitors/dell-up3218k.md) monitor, firmware M2T204. It advertises 31 codes and answers 55, so 24 are not in its own list.

What the columns mean, and which reads are safe: [Control codes](../index.md).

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
| `10` | Brightness | Yes | Yes, emulator | ? |   |   |
| `12` | Contrast | Yes | Yes, emulator | ? |   |   |
| `14` | Colour preset | Yes | Yes, emulator | ? |   |   |
| `16` | Red gain | Yes | Yes, emulator | ? |   |   |
| `17` | Not known |   | Yes, emulator | ? |   |   |
| `18` | Green gain | Yes | Yes, emulator | ? |   |   |
| `1A` | Blue gain | Yes | Yes, emulator | ? |   |   |
| `1B` | Not known |   | Yes, emulator | ? |   |   |
| `1D` | Not known |   | Yes, emulator | ? |   |   |
| `1E` | Automatic setup (analogue) |   | Yes, emulator | ? |   |   |
| `20` | Horizontal position |   | Yes, emulator | ? |   |   |
| `30` | Vertical position |   | Yes, emulator | ? |   |   |
| `3E` | Analogue clock phase |   | Yes, emulator | ? |   |   |
| `52` | Which control changed | Yes | Yes, emulator | ? |   |   |
| `5F` | Not known |   | Yes, emulator | ? |   |   |
| `60` | Input | Yes | Yes, emulator | ? |   |   |
| `62` | Volume |   | Yes, emulator | ? |   |   |
| `6C` | Red black level |   | Yes, emulator | ? |   |   |
| `6E` | Green black level |   | Yes, emulator | ? |   |   |
| `70` | Blue black level |   | Yes, emulator | ? |   |   |
| `A8` | Not known |   | Yes, emulator | ? |   |   |
| `AA` | Screen orientation | Yes | Yes, emulator | ? |   |   |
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
| `D6` | Power mode | Yes | Yes, emulator | ? |   | Care. The monitor may stop answering |
| `DC` | Picture mode | Yes | Yes, emulator | ? |   |   |
| `DF` | MCCS version | Yes | Yes, emulator | ? |   |   |

## The maker's own codes

`E0` and above are free for each maker: the same number can mean something else elsewhere.

| Code | Name | Advertised | Read | Set | Values | Good to know |
| --- | --- | --- | --- | --- | --- | --- |
| `E0` | Not known | Yes | Yes, emulator | ? |   |   |
| `E1` | Not known | Yes | Yes, emulator | ? |   |   |
| `E2` | Not known | Yes | Yes, emulator | ? |   |   |
| `E3` | Not known |   | Yes, emulator | ? |   |   |
| `E4` | Not known | Yes | Yes, emulator | ? |   |   |
| `EB` | Not known |   | Yes, emulator | ? |   |   |
| `F0` | Not known | Yes | Yes, emulator | ? |   |   |
| `F1` | Not known | Yes | Yes, emulator | ? |   |   |
| `F2` | Not known | Yes | Yes, emulator | ? |   |   |
| `FA` | Not known |   | Yes, emulator | ? |   |   |
| `FD` | Not known | Yes | Yes, emulator | ? |   |   |
| `FF` | Not known |   | Yes, emulator | ? |   |   |

## Notes

* Many codes look like the UP2718Q's, but their meaning was not checked here. Do not take the UP2718Q page as a guide.
* How it handles a set was not identified.

## Its own list

The codes in the monitor's capability reply. A value in brackets is one it says it accepts.

```text
cmds(01 02 03 07 0C E3 F3)
vcp(02 04 05 08 10 12 14(01 04 05 06 08 09 0B 0C) 16 18 1A 52 60(0F 13) AA(01 02 03 04) AC AE B2 B6 C6 C8 C9 D6(01 04 05) DC(00 03 05) DF E0 E1 E2(00 02 04 07 0B 0C 0D 0F 10 11 13 14 1A 1B 1D 0A 15) E4 F0(00 02 05 06 09 0A 0C) F1 F2 FD)
```

## Where this comes from

* Advertised: the list in the firmware file (`mstarfw matrix --only vcp`).
* The older M2T102 file advertises the same list.
* Read, emulator: all 256 codes asked, with DisplayPort connected. The place where messages arrive was matched from the UP2718Q (inferred).
* No message was sent to a real monitor of this model by this project.
