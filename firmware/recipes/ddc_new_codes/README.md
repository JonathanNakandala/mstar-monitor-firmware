# Response Time and Smart HDR from the computer

| | |
|---|---|
| What it changes | Three new control codes, below |
| Why | Stock can read these settings over DDC/CI but not fully set them |
| How it was checked | Emulator only. Each Set leaves the same settings, stored bytes and registers as the same choice made in the menu |
| In the installed menu C4 | No |

| Code | Setting | Set | Get: highest value, value |
|---|---|---|---|
| `EC` | Display > Response Time | 0 Normal, 1 Fast | 1, the setting |
| `ED` | Display > Smart HDR | 0 off, 1 Normal, 2 Vivid. Refused with two pictures on screen, where the menu greys the row | 2, the setting |
| `EE` | Which patches run | Ignored | 1, one bit for each |

Uniformity Compensation needs nothing new: stock has code `E4` for it.

A Set with another value, or with fewer than two value bytes, does nothing. Dell's parser runs first for every message, so
replies, saving and closing an open menu stay as they are. The codes are not in the monitor's capability text.

`EE` looks at the running program: a bit says that this place is not stock. Bit 0 is this patch, 1 and 2 the two parts of
[ddc_checks](../ddc_checks/README.md), 3 the fade speed, 4 uniformity in HDR, 5 the custom menu. A new patch needs a line in
`patch_mask`.

## Try it

    poetry run python -I compiler/patchkit/patch.py firmware/recipes/ddc_new_codes/patch.toml
    poetry run python -I firmware/recipes/compare.py firmware/recipes/ddc_new_codes/recipe.json
    poetry run python firmware/recipes/ddc_new_codes/emulator_checks.py behaviour
    poetry run python firmware/recipes/ddc_new_codes/emulator_checks.py menu

It uses the same free space as `ddc_checks`. For both in one build, put both in one `patch.toml`.
