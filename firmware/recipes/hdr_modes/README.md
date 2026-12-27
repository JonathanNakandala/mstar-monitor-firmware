# Two more HDR modes

| | |
|---|---|
| What it changes | Display > Smart HDR gets two rows, Calibrated and Reference: Smart HDR Normal with colour data and settings of their own |
| Why | Stock has no HDR mode that follows the standard. The user's settings and Dell's modes stay as they are |
| How it was checked | This recipe: emulator only. The modes that grew out of it **were calibrated and measured on the monitor** |
| In the installed menu C4 | Yes, reworked: Reference, Reference zoned and Pleasing, with a newer data format and a menu of their own ([HDR modes](../../../docs/dell-up2718q/hdr-modes.md)). The menu does not use the two rows of this recipe |

| | Calibrated | Reference |
|---|---|---|
| Colour matrix and final curve | From the data block, else the factory's | The same, its own |
| Contrast | From the block, else 75. The stored one is not used and not changed | The same |
| Tone | Optional roll-off (BT.2390) to the block's peak | The same |
| Backlight | Local dimming, with a choice of how much small highlights count | Uniform: every zone gets the same |

Code `E7` over DDC/CI: 0 stock, 1 Calibrated, 2 Reference. After every start it is stock. `EF` works as in
[hdr_tone](../hdr_tone/README.md), which is included.

## The data block

4 KB in flash at `0xa30000`, read each time a mode is chosen, and ignored if it is blank or damaged. `block.py` makes one from:

    {"calibrated": {"contrast": 75, "blend": 0}, "reference": {"tone_peak": 380}}

This recipe alone was never on a monitor.

## Try it

    poetry run python -I compiler/patchkit/patch.py firmware/recipes/hdr_modes/patch.toml
    poetry run python firmware/recipes/hdr_modes/verify.py
    poetry run python -I firmware/recipes/gate.py firmware/recipes/hdr_modes/patch.toml

The last command (the gate) ends with exit code 1. One of its walks presses Down three times in the Smart HDR list: stock is
back at Vivid then, but with two more rows the walk ends at Off, so a different mode is chosen and the later pictures and registers
differ. One of them is a register with board pins, which the guard for lasting memory reports. This difference is not declared as
expected, so the gate keeps showing it.

Do not combine it with `hdr_tone` or `hlg_decode` (both are inside), with `dimming` (same call), or with the custom menu.
