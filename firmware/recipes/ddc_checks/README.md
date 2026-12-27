# Refuse bad control messages

| | |
|---|---|
| What it changes | Messages over DDC/CI that are too short, or that ask for a value out of range, are ignored. Three hidden sub-commands of a "read" command that changed things now change nothing |
| Why | Stock does not look at the length. It fills the gap with bytes of the message before, so a short message can set the brightness to 0 |
| How it was checked | Emulator only. Every accepted message must behave as stock |
| In the installed menu C4 | Yes: Fixes and options > Fix DDC input |

`ddc_checks.c` puts one function in front of the message parser (`0x2781d2`) and one in front of the handler of `F0` and `F1`
(`0x20c0be`).

## What changes

The length is the one that the message states. Its checksum is not tested, as in stock.

| Message | Stock | Patched |
|---|---|---|
| Set (`03`) with fewer than 4 bytes | Uses old bytes: brightness goes to 0 or 100 | Nothing is set or saved |
| Get (`01`) without a code | Answers for the code of the message before | Null message |
| Capabilities (`F3`) with fewer than 3 bytes | A piece of the text from an old place | Null message |
| `C0`, `C6`, `C8`, `CC`, `F0`, `F1` with too few bytes | Acts on old bytes. `CC 37` sets the brightness to one of them | Null message |
| Length 0 | Acted on | Null message |
| Set of brightness, contrast or a gain (`10 12 16 18 1A`) above 100, or a black level (`6C 6E 70`) above 255 | Low byte only, the highest, the lowest or 0, depending on the code | Ignored |
| Set of the colour temperature request (`0C`) above 2 | Sets gains and offsets from memory that nobody wrote | Ignored |
| `CC D0 01 xx` above `64` | A fixed backlight drive up to 2.5 times the normal limit | As `CC D0 01 64` |
| `F1 02`, `F1 04`, `F1 08` | Write calibration, reset the picture settings, switch picture stages off | Nothing; same reply |

A Set out of range is ignored and not limited: `0x8000` limited would be full brightness, which nobody asked for. `CC D0` is
limited, so that a service tool still gets the highest normal level.

## Limits

* Only commands whose code was read have a smallest length. The others of `F0`, `F1` and `CC` need just their sub-command byte.
* `CC D0 01 64` is stock: 48 zones at full drive, added after the power limit.
* A second message that arrives between the check and its use is not checked. **This guards against mistakes, not against an
  attacker**, who can write registers over the same cable with a stock command.

## Try it

    poetry run python -I compiler/patchkit/patch.py firmware/recipes/ddc_checks/patch.toml
    poetry run python -I firmware/recipes/gate.py firmware/recipes/ddc_checks/patch.toml

`check.py` compares single calls, with all 256 levels of `CC D0 01`. `wellformed.jsonl` must be equal everywhere; the other
sessions hold the differences above. `*.stock.jsonl` is the same session without the refused messages: the gate compares what
is stored with that. A Set only works with a source connected, so the sessions plug one in first.
