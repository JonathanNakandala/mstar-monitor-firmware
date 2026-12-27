# Control codes: Samsung Odyssey G5 (LC34G55T)

<!-- Generated from docs/control-codes/data/samsung-odyssey-g5.toml by scripts/gen_control_codes.py: do not edit by hand. -->

DDC/CI control codes (VCP codes) of the [Samsung Odyssey G5 (LC34G55T)](../../monitors/samsung-odyssey-g5.md) monitor, firmware 1012.1. It advertises 24 codes.

What the columns mean, and which reads are safe: [Control codes](../index.md).

## Standard codes

| Code | Name | Advertised | Read | Set | Values | Good to know |
| --- | --- | --- | --- | --- | --- | --- |
| `02` | New control value (something changed) | Yes | ? | ? |   |   |
| `04` | Factory reset | Yes | ? | ? |   | Care. Loses all settings |
| `05` | Reset brightness and contrast | Yes | ? | ? |   | Care. Loses the brightness and contrast settings |
| `08` | Reset colour | Yes | ? | ? |   | Care. Loses the colour settings |
| `10` | Brightness | Yes | Yes, emulator | ? |   |   |
| `12` | Contrast | Yes | ? | ? |   |   |
| `14` | Colour preset | Yes | ? | ? |   |   |
| `16` | Red gain | Yes | ? | ? |   |   |
| `18` | Green gain | Yes | ? | ? |   |   |
| `1A` | Blue gain | Yes | ? | ? |   |   |
| `52` | Which control changed | Yes | ? | ? |   |   |
| `60` | Input | Yes | Yes, emulator | ? |   |   |
| `AA` | Screen orientation | Yes | ? | ? |   |   |
| `AC` | Horizontal frequency | Yes | ? | ? |   |   |
| `AE` | Vertical frequency | Yes | ? | ? |   |   |
| `B2` | Sub-pixel layout | Yes | ? | ? |   |   |
| `B6` | Panel type | Yes | ? | ? |   |   |
| `C6` | Application enable key | Yes | ? | ? |   |   |
| `C8` | Scaler type | Yes | ? | ? |   |   |
| `C9` | Firmware version | Yes | ? | ? |   |   |
| `D6` | Power mode | Yes | ? | ? |   | Care. The monitor may stop answering |
| `DC` | Picture mode | Yes | ? | ? |   |   |
| `DF` | MCCS version | Yes | ? | ? |   |   |

## The maker's own codes

`E0` and above are free for each maker: the same number can mean something else elsewhere.

| Code | Name | Advertised | Read | Set | Values | Good to know |
| --- | --- | --- | --- | --- | --- | --- |
| `FD` | Not known | Yes | ? | ? |   |   |

## Notes

* Its list of supported codes is badly formed (the maker's word is joined to the next tag), so strict programs may not read it.
* Its list of inputs names values that do nothing when set, and asked for the input, it names the one the question came from (emulator).
* Brightness and the input are answered in the emulator. The other codes were not asked.

## Its own list

The codes in the monitor's capability reply. A value in brackets is one it says it accepts.

```text
cmds(01 02 03 07 0C E3 F3)
vcp(02 04 05 08 10 12 14(05 08 0B 0C) 16 18 1A 52 60(12 0F 10) AA(01 02 03 FF) AC AE B2 B6 C6 C8 C9 D6(01 04 05) DC(00 02 03 05) DF FD)
```

## Where this comes from

* Advertised: the list in the firmware file (`mstarfw matrix --only vcp`).
* The older 1005.3 file advertises the same list.
* No message was sent to a real monitor of this model by this project.
