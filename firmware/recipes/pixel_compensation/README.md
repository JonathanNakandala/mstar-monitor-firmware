# Pixel compensation

| | |
|---|---|
| What it changes | Switches on a stage of the chip that Dell left off: pixels over a dimmed zone are made brighter, to make up for the missing light |
| Why | Dell's program holds all the tables for it, but never loads them |
| How it was checked | Emulator only: the register writes. **What it does to the picture was not seen** |
| In the installed menu C4 | Yes, off by default: Fixes and options > Pixel comp |

Code `EB` over DDC/CI in this build: 0 off, 1 on. Off after every start. Get says 1 only while both switches of the hardware are on.

## What is known

| Piece | In Dell's program |
|---|---|
| Two enable bits, registers `2E:8C` bit 6 and `2E:6E` bit 1 | Off |
| Two gain tables, 256 values each | There, for a gamma of 2.2; never loaded |
| Table of how light spreads: 128 x 72 points, 25 weights each | There, never loaded. Whether it was measured on this panel is unknown |

On `1` the patch checks that the dimming settings are as expected, calls Dell's own three loaders, then sets the two bits. Dell's
code would also move two table addresses by 1 KB. The patch does not. That the hardware needs no more room is a guess.

## Unknown

* The picture in HDR and at the screen edges in SDR. Calibrate with it in the state that you will use.
* In very bright scenes the power limit lowers the light after the compensation was worked out, so it would be too weak there.

## Try it

    poetry run python -I compiler/patchkit/patch.py firmware/recipes/pixel_compensation/patch.toml
    poetry run python -I firmware/recipes/pixel_compensation/verify.py
    poetry run python -I firmware/recipes/gate.py firmware/recipes/pixel_compensation/patch.toml

More: [switched off by Dell](../../../docs/chip/backlight.md#switched-off-by-dell). It hooks the same call as `ddc_new_codes`, `hdr_tone` and
`hdr_modes`: combine with `-DPARSER=`.
